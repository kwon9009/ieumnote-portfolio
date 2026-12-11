"""학급 실시 (F7, 결정 73): 상담사가 반과 검사를 골라 세션을 열면 6자리 세션 코드. 컴퓨터실 PC마다 /go 에 코드를 치고 출석번호를 고르면 그 학생의 실시가 생긴다.

다른 기기 실시(F6)와 같은 토대 — 학생 PC는 실시 토큰(scope take)으로 문항 · 저장 · 제출만 한다. 참여한 학생은 세션을 연 상담사의 담당이 된다(결정 17 —
위기 알림이 담당 상담사에게 가므로). 세션은 3시간, '세션 닫기'로 끝낸다.

반의 명단은 세션을 연 상담사에게 보이는 학생만이다(내 학생과 담당 없는 학생, deps.mine_or_unassigned). 다른 계정의 학생은 명단에도 번호 목록에도 없고,
그 번호를 직접 불러도 명단에 없는 번호와 똑같이 답한다 (F25-j, 결정 150: 상담사 한 명에 계정 하나, 다른 계정의 학생은 어디에도 알리지 않는다).
지난 학생(전출, 졸업처럼 재학이 아닌 학생)도 반의 명단에 없다 (F25-m, 결정 153). 다만 떠나기 전에 그 세션에서 검사를 시작한 학생의 줄은 그 세션의 현황에 남는다.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.clock import current_school_year, now_kst
from ..core.security import create_take_token
from ..database import get_db
from ..deps import claim_student, get_current_counselor, mine_or_unassigned_of, usable_assessments
from ..models import Assessment, AssessmentRun, AuditLog, ClassSession, ClassSessionStudent, Counselor, RunCode, Student
from ..schemas.classroom import JoinIn, SessionBrief, SessionCreate, SessionOut
from ..schemas.remote import GoOut
from .remote import fresh_code

from ..services.scoring import administration_modes, is_supervised   # 허용 실시 방식 (F18-c), 상담사 옆에서만 실시하는 검사 (F23-e)

router = APIRouter()

SESSION_LIFETIME = timedelta(hours=3)  # 한 반이 컴퓨터실에서 끝내기에 넉넉한 시간


def _picked_ids(db: Session, session: ClassSession) -> set[int]:
    """이 세션에 고른 학생의 번호(id)들 (F25-i). 비어 있으면 반 전체다."""
    return {row.student_id for row in db.query(ClassSessionStudent).filter(ClassSessionStudent.session_id == session.id).all()}


def class_name(session: ClassSession) -> str:
    """반의 이름: "2학년 1반". 학생 기기에는 이 이름만 보인다."""
    return f"{session.grade}학년 {session.class_no}반"


def class_label(db: Session, session: ClassSession) -> str:
    """상담사 화면에 보이는 세션의 이름: 반의 이름. 일부만 고른 세션이면 고른 수를 붙인다("2학년 1반 3명")."""
    picked = len(_picked_ids(db, session))
    return class_name(session) + (f" {picked}명" if picked else "")


def class_roster(db: Session, counselor_id: int, school_year: int, grade: int, class_no: int, keep: frozenset[int] = frozenset()) -> list[Student]:
    """그 상담사에게 보이는 반 명단(출석번호 순): 내 학생과 담당 없는 학생. 다른 계정의 학생은 넣지 않는다 (F25-j).
    지난 학생(전출, 졸업처럼 재학이 아닌 학생)도 넣지 않는다 (F25-m). keep에 든 학생은 지난 학생이어도 남긴다: 떠나기 전에 그 세션에서 검사를 시작한 학생이다."""
    return (
        db.query(Student)
        .filter(Student.school_year == school_year, Student.grade == grade, Student.class_no == class_no)
        .filter(mine_or_unassigned_of(counselor_id))
        .filter(or_(Student.status == "enrolled", Student.id.in_(keep)))
        .order_by(Student.number)
        .all()
    )


def _runs_of(db: Session, session: ClassSession) -> dict[int, AssessmentRun]:
    return {run.student_id: run for run in db.query(AssessmentRun).filter(AssessmentRun.session_id == session.id).all()}


def _students_of(db: Session, session: ClassSession, runs: dict[int, AssessmentRun]) -> list[Student]:
    """이 세션에 참여할 학생: 반 명단 순서. 일부만 고른 세션이면 고른 학생만 (F25-i).
    이 세션에서 이미 검사를 시작한 학생(runs)은 그 뒤에 전출해도 줄이 남는다 (F25-m): 치른 검사가 현황에서 사라지지 않게."""
    students = class_roster(db, session.counselor_id, session.school_year, session.grade, session.class_no, keep=frozenset(runs))
    picked = _picked_ids(db, session)
    return [student for student in students if student.id in picked] if picked else students


def _is_open(session: ClassSession, now: datetime) -> bool:
    return session.closed_at is None and session.expires_at > now


def session_out(db: Session, session: ClassSession) -> dict:
    """상담사 화면용: 반 명단 순서로 출석번호마다 진행. 점수는 제출한 줄만(상담사 화면이라 보여도 된다)."""
    runs = _runs_of(db, session)
    rows = []
    for student in _students_of(db, session, runs):
        run = runs.get(student.id)
        row_status = "none" if run is None else "done" if run.finished_at is not None else "joined"
        rows.append({
            "number": student.number, "name": student.name, "student_id": student.id, "run_id": run.id if run else None, "status": row_status,
            "seen_count": len(run.responses or []) if run else 0,
            "total_score": run.total_score if run is not None and run.finished_at is not None else None,
            "band_label": run.band_label if run is not None and run.finished_at is not None else None,
        })
    return {
        "id": session.id, "code": session.code, "assessment_id": session.assessment_id, "assessment_name": session.assessment.name,
        "school_year": session.school_year, "grade": session.grade, "class_no": session.class_no, "label": class_label(db, session),
        "expires_at": session.expires_at, "closed_at": session.closed_at, "item_count": len(session.assessment.definition["items"]),
        "rows": rows, "joined": sum(1 for row in rows if row["status"] in ("joined", "done")), "done": sum(1 for row in rows if row["status"] == "done"),
    }


def get_my_session(
    session_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> ClassSession:
    session = db.query(ClassSession).filter(ClassSession.id == session_id, ClassSession.counselor_id == counselor.id).first()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학급 실시를 찾을 수 없습니다.")
    return session


@router.post("/class-sessions", status_code=status.HTTP_201_CREATED, response_model=SessionOut)
def create_session(
    body: SessionCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """세션을 연다. 그 반의 명단이 없으면 409 — 학생 목록에서 명단(CSV)을 먼저 올린다."""
    assessment = usable_assessments(db, counselor).filter(Assessment.id == body.assessment_id).first()
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")
    if "onscreen" not in administration_modes(assessment.definition):   # 종이(면담)로만 하는 검사 (F18-c, 결정 89)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="이 검사는 종이(면담)로만 실시합니다. 학급 실시를 열 수 없습니다.")
    if is_supervised(assessment.definition):   # 상담사 옆에서만 실시하는 검사 (F23-e)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="이 검사는 상담사 옆에서만 실시합니다. 학급 실시를 열 수 없습니다.")
    year = current_school_year()
    roster = class_roster(db, counselor.id, year, body.grade, body.class_no)
    if not roster:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{body.grade}학년 {body.class_no}반의 명단이 없습니다. 학생 등록에서 명단(CSV)을 먼저 업로드해 주세요.")
    # 일부만 고른 세션 (F25-i, 결정 149): 고른 학생은 모두 그 반의 학생이어야 한다. 반 전원을 골랐으면 반 전체로 연다(줄을 만들지 않는다)
    picked: set[int] = set()
    if body.student_ids is not None:
        picked = set(body.student_ids)
        if not picked:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시할 학생을 한 명 이상 선택해 주세요.")
        if not picked <= {student.id for student in roster}:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{body.grade}학년 {body.class_no}반의 학생이 아닌 학생이 선택되어 있습니다.")
        if picked == {student.id for student in roster}:
            picked = set()
    session = ClassSession(counselor_id=counselor.id, assessment_id=assessment.id, school_year=year, grade=body.grade, class_no=body.class_no,
                           code=fresh_code(db), expires_at=now_kst() + SESSION_LIFETIME)
    db.add(session)
    db.flush()
    for student_id in sorted(picked):
        db.add(ClassSessionStudent(session_id=session.id, student_id=student_id))
    db.add(AuditLog(counselor_id=counselor.id, action="create_session", target_type="session", target_id=session.id))
    db.commit()
    db.refresh(session)
    return session_out(db, session)


@router.get("/class-sessions", response_model=list[SessionBrief])
def list_open_sessions(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내가 연 세션 중 아직 열린 것(닫지 않았고 시간 안) — 검사 시작 화면의 한 줄."""
    now = now_kst()
    sessions = (
        db.query(ClassSession)
        .filter(ClassSession.counselor_id == counselor.id, ClassSession.closed_at.is_(None), ClassSession.expires_at > now)
        .order_by(ClassSession.id.desc())
        .all()
    )
    briefs = []
    for session in sessions:
        out = session_out(db, session)
        briefs.append({"id": session.id, "label": out["label"], "assessment_name": out["assessment_name"], "code": session.code, "done": out["done"], "total": len(out["rows"])})
    return briefs


@router.get("/class-sessions/{session_id}", response_model=SessionOut)
def read_session(session: Annotated[ClassSession, Depends(get_my_session)], db: Annotated[Session, Depends(get_db)]):
    """진행 현황 — 상담사 화면이 5초마다 받는다."""
    return session_out(db, session)


@router.post("/class-sessions/{session_id}/close", response_model=SessionOut)
def close_session(
    session: Annotated[ClassSession, Depends(get_my_session)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """세션 닫기: 더는 참여하지 못하고, 답하던 학생의 화면도 끝난다 (F23-l, 결정 134. 전에는 답하던 학생은 제출까지 됐다).

    여기서는 닫은 시각만 적는다. 학생 기기의 요청은 그때부터 deps.get_take_run이 거절한다(학생 기기는 15초마다 묻다가 스스로 닫힌다).
    저장한 답은 남고, 마치지 못한 실시는 상담사가 그 실시의 기록에서 '이어서 실시'로 마칠 수 있다.
    """
    if session.closed_at is None:
        session.closed_at = now_kst()
        db.add(AuditLog(counselor_id=counselor.id, action="close_session", target_type="session", target_id=session.id))
        db.commit()
    return session_out(db, session)


def open_session_by_code(db: Session, digits: str) -> ClassSession | None:
    """학생 PC가 친 코드가 열린 세션의 것인가 (remote.open_code가 먼저 묻는다)."""
    now = now_kst()
    session = db.query(ClassSession).filter(ClassSession.code == digits).order_by(ClassSession.id.desc()).first()
    return session if session is not None and _is_open(session, now) else None


def session_numbers(db: Session, session: ClassSession) -> list[dict]:
    """학생 PC의 번호 고르기: 번호와 상태만 — 이름은 보이지 않는다."""
    runs = _runs_of(db, session)
    numbers = []
    for student in _students_of(db, session, runs):
        run = runs.get(student.id)
        number_status = "none" if run is None else "done" if run.finished_at is not None else "joined"
        numbers.append({"number": student.number, "status": number_status})
    return numbers


@router.post("/class/{code}/join", response_model=GoOut)
def join_session(code: str, body: JoinIn, db: Annotated[Session, Depends(get_db)]):
    """학생 PC: 출석번호를 고르면 그 학생의 실시(없으면 새로)와 실시 토큰. 같은 번호를 다시 고르면(새로고침 · PC 바꿈) 옛 탭은 끊긴다."""
    digits = "".join(ch for ch in code if ch.isdigit())
    session = open_session_by_code(db, digits)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="세션 코드가 맞지 않거나 끝났어요. 선생님께 확인해 주세요.")
    student = (
        db.query(Student)
        .filter(Student.school_year == session.school_year, Student.grade == session.grade, Student.class_no == session.class_no, Student.number == body.number)
        .filter(mine_or_unassigned_of(session.counselor_id))   # 다른 계정의 학생은 명단에 없는 번호와 똑같이 (F25-j)
        .first()
    )
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="그 번호의 학생이 명단에 없어요. 선생님께 말해 주세요.")
    picked = _picked_ids(db, session)
    if picked and student.id not in picked:   # 일부만 고른 세션 (F25-i): 고르지 않은 번호는 화면의 목록에 없지만, 주소를 직접 불러도 막는다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="이번 검사의 대상이 아닌 번호예요. 선생님께 말해 주세요.")
    run = db.query(AssessmentRun).filter(AssessmentRun.session_id == session.id, AssessmentRun.student_id == student.id).first()
    if run is None and student.status != "enrolled":   # 지난 학생(전출, 졸업처럼 재학이 아닌 학생)의 번호는 명단에 없는 번호와 똑같이 (F25-m). 떠나기 전에 시작한 검사는 이어서 할 수 있다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="그 번호의 학생이 명단에 없어요. 선생님께 말해 주세요.")
    if run is not None and run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 번호예요. 선생님께 말해 주세요.")
    now = now_kst()
    counselor = db.get(Counselor, session.counselor_id)
    if run is None:
        claim_student(db, student, counselor)  # 담당 없는 학생이면 세션을 연 상담사의 학생이 된다 — 위기 알림이 그 상담사에게 간다
        run = AssessmentRun(student_id=student.id, assessment_id=session.assessment_id, mode="class", started_at=now, session_id=session.id)
        db.add(run)
        db.flush()
    code_row = db.query(RunCode).filter(RunCode.run_id == run.id).first()
    if code_row is None:
        code_row = RunCode(run_id=run.id, code="", key=secrets.token_hex(16), expires_at=session.expires_at, opened_at=now, created_by=session.counselor_id)  # code는 비운다 — /go 로 열지 않는다
        db.add(code_row)
    else:
        code_row.key = secrets.token_hex(16)
        code_row.opened_at = now
    db.add(AuditLog(counselor_id=session.counselor_id, action="join_session", target_type="run", target_id=run.id, detail=f"{session.grade}-{session.class_no} {body.number}번"))
    db.commit()
    expires_utc = datetime.now(timezone.utc) + (session.expires_at - now)
    return {"kind": "run", "access_token": create_take_token(run.id, code_row.key, expires_utc), "expires_at": session.expires_at}
