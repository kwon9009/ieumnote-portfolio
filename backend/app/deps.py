"""라우터가 함께 쓰는 의존성."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from .core.security import decode_access_token, decode_take_token
from .database import get_db
from .models import (
    Assessment,
    AssessmentRun,
    AuditLog,
    Case,
    ClassSession,
    Counselor,
    Memo,
    RiskAlert,
    RunCode,
    SessionNote,
    Student,
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_counselor(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> Counselor:
    """토큰을 확인해 로그인한 상담사를 돌려준다."""
    not_logged_in = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="로그인이 필요합니다.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    counselor_id = decode_access_token(token)
    if counselor_id is None:
        raise not_logged_in

    counselor = db.get(Counselor, counselor_id)
    if counselor is None:
        raise not_logged_in

    return counselor


def mine_or_unassigned_of(counselor_id: int):
    """그 상담사의 학생이거나 아직 담당이 없는 학생."""
    return or_(Student.counselor_id == counselor_id, Student.counselor_id.is_(None))


def mine_or_unassigned(counselor: Counselor):
    """로그인한 상담사가 볼 수 있는 학생."""
    return mine_or_unassigned_of(counselor.id)


def claim_student(db: Session, student: Student, counselor: Counselor) -> None:
    """담당 없는 학생에게 접수, 검사 시작, 일정 추가를 처음 하는 상담사가 담당이 된다."""
    if student.counselor_id == counselor.id:
        return
    claimed = (
        db.query(Student)
        .filter(Student.id == student.id, Student.counselor_id.is_(None))
        .update({"counselor_id": counselor.id}, synchronize_session=False)
    )
    db.expire(student, ["counselor_id"])
    if not claimed:  # 그사이 다른 상담사가 담당이 됐다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    db.add(AuditLog(counselor_id=counselor.id, action="claim_student", target_type="student", target_id=student.id))


def get_my_student(
    student_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> Student:
    """내 학생이거나 담당 없는 학생. 없는 학생과 남의 학생은 똑같이 404로 답한다."""
    student = db.query(Student).filter(Student.id == student_id).filter(mine_or_unassigned(counselor)).first()
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    return student


def get_my_case(
    case_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> Case:
    """내 학생의 케이스."""
    case = (
        db.query(Case)
        .join(Case.student)
        .filter(Case.id == case_id)
        .filter(Student.counselor_id == counselor.id)
        .first()
    )
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담을 찾을 수 없습니다.")
    return case


def get_my_note(
    note_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionNote:
    note = (
        db.query(SessionNote)
        .join(SessionNote.student)
        .filter(SessionNote.id == note_id)
        .filter(Student.counselor_id == counselor.id)
        .first()
    )
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담일지를 찾을 수 없습니다.")
    return note


def get_my_run(
    run_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> AssessmentRun:
    """내 학생의 검사."""
    run = (
        db.query(AssessmentRun)
        .join(AssessmentRun.student)
        .filter(AssessmentRun.id == run_id)
        .filter(Student.counselor_id == counselor.id)
        .first()
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="검사 기록을 찾을 수 없습니다.")
    return run


def get_my_memo(
    memo_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> Memo:
    """내 메모."""
    memo = db.query(Memo).filter(Memo.id == memo_id, Memo.counselor_id == counselor.id).first()
    if memo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="메모를 찾을 수 없습니다.")
    return memo


def get_my_alert(
    alert_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> RiskAlert:
    """내 학생의 위기 알림."""
    alert = (
        db.query(RiskAlert)
        .join(RiskAlert.student)
        .filter(RiskAlert.id == alert_id)
        .filter(Student.counselor_id == counselor.id)
        .first()
    )
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="알림을 찾을 수 없습니다.")
    return alert


CASE_CLOSED = "종결한 상담입니다. 새 상담일지를 쓰면 새 상담이 시작됩니다."
NOTE_DISCARDED = "삭제한 일지입니다. 복원한 뒤 수정할 수 있습니다."


def get_my_open_case(case: Annotated[Case, Depends(get_my_case)]) -> Case:
    """종결하지 않은 내 케이스. 종결했으면 409."""
    if case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    return case


def get_my_open_note(note: Annotated[SessionNote, Depends(get_my_note)]) -> SessionNote:
    """고칠 수 있는 내 상담일지. 케이스가 종결됐거나 삭제한 일지면 409."""
    if note.case is not None and note.case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    if note.discarded_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOTE_DISCARDED)
    return note


def get_open_run(run: Annotated[AssessmentRun, Depends(get_my_run)]) -> AssessmentRun:
    """아직 제출하지 않은 내 검사. 제출했으면 409."""
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    return run


TAKE_SESSION_CLOSED = "검사 시간이 끝났어요. 지금까지 답한 것은 저장되어 있어요. 다 못 했으면 선생님께 말해 주세요."


def get_take_run(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> AssessmentRun:
    """학생 기기의 토큰으로 실시 중인 검사를 찾는다."""
    claims = decode_take_token(token)
    code = db.query(RunCode).filter(RunCode.run_id == claims[0]).first() if claims is not None else None
    if code is None or code.key != claims[1]:  # 코드를 다시 만들면 key가 바뀌어 이전 토큰은 여기서 막힌다
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="코드의 시간이 지났어요. 선생님께 새 코드를 받아 주세요.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    run = code.run
    if run.session_id is not None:
        session = db.get(ClassSession, run.session_id)
        if session is not None and session.closed_at is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=TAKE_SESSION_CLOSED,
                headers={"WWW-Authenticate": "Bearer"},
            )
    return run


def get_take_open_run(run: Annotated[AssessmentRun, Depends(get_take_run)]) -> AssessmentRun:
    """아직 제출하지 않은 학생 기기의 검사."""
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    return run


def usable_assessments(db: Session, counselor: Counselor) -> Query:
    """이 상담사가 쓸 수 있는 검사. 기본 제공, 직접 등록, 학교 공유 검사 가운데 사용 중인 것."""
    return (
        db.query(Assessment)
        .filter(Assessment.status == "active")
        .filter(
            or_(Assessment.owner_id.is_(None), Assessment.owner_id == counselor.id, Assessment.visibility == "shared")
        )
    )
