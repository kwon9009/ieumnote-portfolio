"""공통 의존성 관리 파일"""
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from .core.security import decode_access_token
from .database import get_db
from .models import Assessment, AssessmentRun, Case, Counselor, Memo, RiskAlert, SessionNote, Student

# 요청 머리말(Authorization: Bearer <로그인 토큰>)에서 토큰을 꺼내는 도구
# 토큰이 아예 없으면 401. tokenUrl은 /docs의 Authorize 버튼이 로그인할 주소
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def get_current_counselor(
        token: Annotated[str, Depends(oauth2_scheme)],
        db: Annotated[Session, Depends(get_db)],
) -> Counselor:
    """토큰을 확인해서 지금 로그인한 상담사를 돌려준다. 문제가 있으면 401."""
    not_logged_in = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="로그인이 필요합니다.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    counselor_id = decode_access_token(token)  # 토큰이 이상하면 None을 돌려줌
    if counselor_id  is None:   # 위조/만료/형식 오류
        raise not_logged_in     # not_logged_in은 401 예외를 담은 변수. raise not_logged_in 하면 401이 발생함

    counselor = db.get(Counselor, counselor_id)  # 번호(기본 키)로 바로 찾기
    if counselor is None:  # 토큰은 진짜인데 그사이 계정이 없어진 경우
        raise not_logged_in

    return counselor

def get_my_student(
        student_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> Student:
    """주소의 student_id가 '내 학생'이면 그 학생을 돌려준다. 없거나 남의 학생이면 똑같이 404."""
    student = (
        db.query(Student)
        .filter(Student.id == student_id)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서 — 내 학생일 때만 찾아진다
        .first()
    )
    if student is None:  # 없는 학생이든 남의 학생이든 똑같이 — 존재 여부를 알려 주지 않는다 (검사 시작과 같은 문구)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    return student


def get_my_case(
        case_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> Case:
    """주소의 case_id가 '내 학생의 케이스'면 그 케이스를 돌려준다. 없거나 남의 것이면 똑같이 404."""
    case = (
        db.query(Case)
        .join(Case.student)     # 케이스에 그 학생을 이어 붙여서
        .filter(Case.id == case_id)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서 — 내 학생의 케이스일 때만 찾아진다
        .first()
    )
    if case is None:  # 없는 케이스든 남의 케이스든 똑같이 — 존재 여부를 알려 주지 않는다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="케이스를 찾을 수 없습니다.")
    return case

def get_my_note(
        # 주소의 note_id가 '내 상담일지'면 그 상담일지를 돌려준다. 없거나 남의 것이면 똑같이 404.
        note_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> SessionNote:   # -> : 이 함수가 돌려주는 값의 타입. SessionNote 모델 객체를 돌려준다.
    note = (
        db.query(SessionNote)
        .join(SessionNote.case)  # 상담일지에 그 케이스를 이어 붙이고
        .join(Case.student)      # 케이스에 그 학생을 이어 붙여서
        .filter(SessionNote.id == note_id)  # 상담일지 번호가 맞는 것만
        .filter(Student.counselor_id == counselor.id)   # 권한 필터는 DB에서 - 내 학생의 상담일지일 때만 찾아진다
        .first()    # 첫 번째 상담일지를 가져온다. 없으면 None
    )
    if note is None:    # 없는 일지든 남의 일지든 똑같이 - 존재 여부를 알려 주지 않는다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담일지를 찾을 수 없습니다.")
    return note

def get_my_run(
        run_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> AssessmentRun:
    """주소의 run_id가 '내 학생의 검사 실시'면 그것을 돌려준다. 없거나 남의 것이면 똑같이 404."""
    run = (
        db.query(AssessmentRun)
        .join(AssessmentRun.student)    # 검사 실시에 그 학생을 이어 붙여서
        .filter(AssessmentRun.id == run_id)
        .filter(Student.counselor_id == counselor.id)   # 권한 필터는 DB에서 - 내 학생의 검사일 때만 찾아진다
        .first()
    )
    if run is None:     # 없는 기록이든 남의 기록이든 똑같이 - 존재 여부를 알려 주지 않는다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="검사 기록을 찾을 수 없습니다.")
    return run

def get_my_memo(
        memo_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> Memo:
    """주소의 memo_id가 '내 메모'면 돌려준다. 없거나 남의 것이면 똑같이 404."""
    memo = db.query(Memo).filter(Memo.id == memo_id, Memo.counselor_id == counselor.id).first()
    if memo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="메모를 찾을 수 없습니다.")
    return memo

def get_my_alert(
        alert_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> RiskAlert:
    """주소의 alert_id가 '내 학생의 알림'이면 돌려준다. 없거나 남의 것이면 똑같이 404."""
    alert = (
        db.query(RiskAlert)
        .join(RiskAlert.student)    # 알림에 그 학생을 이어 붙여서
        .filter(RiskAlert.id == alert_id)
        .filter(Student.counselor_id == counselor.id)   # 권한 필터는 DB에서 - 내 학생의 알림일 때만 찾아진다
        .first()
    )
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="알림을 찾을 수 없습니다.")
    return alert

CASE_CLOSED = "종결한 케이스입니다. 다시 온 학생은 새로 접수하세요."


def get_my_open_case(case: Annotated[Case, Depends(get_my_case)]) -> Case:
    """'내 학생의 케이스'이고 종결 전이면 돌려준다. 종결했으면 409 — 일지는 진행 중 케이스에만 쓴다 (4-5 검토: 화면만이 아니라 서버도 막는다)."""
    if case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    return case


def get_my_open_note(note: Annotated[SessionNote, Depends(get_my_note)]) -> SessionNote:
    """'내 학생의 상담일지'이고 그 케이스가 종결 전이면 돌려준다. 종결했으면 409 — 고치기 · 지우기도 막는다."""
    if note.case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    return note


def get_open_run(run: Annotated[AssessmentRun, Depends(get_my_run)]) -> AssessmentRun:
    """'내 학생의 검사'이고 아직 제출 전이면 돌려준다. 이미 제출했으면 409 — 문항 받기 · 저장 · 제출은 제출 전에만."""
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    return run

def usable_assessments(db: Session, counselor: Counselor) -> Query:
    """이 상담사가 지금 쓸 수 있는 검사: 사용 중(active)이고, 기본 제공이거나 자기가 등록한 것.
    검사 목록(2-5 ①)과 검사 시작(2-4 ①)이 이 조건 하나를 같이 쓴다 — 목록엔 보이는데 시작은 안 되는 일이 없게."""
    return (
        db.query(Assessment)
        .filter(Assessment.status == "active")  # 사용 중지(retired) · 작성 중(draft)인 검사는 쓸 수 없다
        .filter(or_(Assessment.owner_id.is_(None), Assessment.owner_id == counselor.id))  # 남이 등록한 검사는 쓸 수 없다
    )