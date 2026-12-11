"""공통 의존성 관리 파일"""
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from .core.security import decode_access_token, decode_take_token
from .database import get_db
from .models import Assessment, AssessmentRun, AuditLog, Case, ClassSession, Counselor, Memo, RiskAlert, SessionNote, Student, RunCode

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

def mine_or_unassigned_of(counselor_id: int):
    """학생 권한 필터 (결정 17): 그 상담사의 학생이거나 아직 담당이 없는 학생. 다른 계정의 학생은 걸러진다. 있다는 것도 알려 주지 않는다.
    학생 한 명의 주소뿐 아니라 전교생 명단과 학급 실시의 반 명단도 이 필터를 쓴다 (F25-j, 결정 150)."""
    return or_(Student.counselor_id == counselor_id, Student.counselor_id.is_(None))


def mine_or_unassigned(counselor: Counselor):
    """로그인한 상담사로 거르는 같은 필터."""
    return mine_or_unassigned_of(counselor.id)


def claim_student(db: Session, student: Student, counselor: Counselor) -> None:
    """담당 없는 학생에게 첫 행동(접수 · 검사 시작 · 일정 추가)을 하면 그 상담사가 담당이 된다 (결정 17). 이미 내 학생이면 그대로.
    단추도 설명도 없다 — 일을 시작한 사람이 담당이라는 것이 학교의 실제 규칙.
    '비어 있을 때만'을 DB가 보게 UPDATE 한 문장으로 — 두 상담사가 같은 순간 주장하면 하나만 성공하고, 진 쪽은 남의 학생처럼 404.
    누가 언제 담당이 됐는지 기록(claim_student)을 남긴다. commit은 부른 쪽이 그 행동과 함께."""
    if student.counselor_id == counselor.id:
        return
    claimed = (
        db.query(Student)
        .filter(Student.id == student.id, Student.counselor_id.is_(None))
        .update({"counselor_id": counselor.id}, synchronize_session=False)
    )
    db.expire(student, ["counselor_id"])  # 메모리의 학생은 옛 값을 들고 있다 — 다음에 읽을 때 DB에서 다시
    if not claimed:  # 그사이 다른 상담사가 담당이 됐다
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    db.add(AuditLog(counselor_id=counselor.id, action="claim_student", target_type="student", target_id=student.id))


def get_my_student(
        student_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> Student:
    """주소의 student_id가 '내 학생'이거나 '아직 담당이 없는 학생'이면 돌려준다. 없거나 남의 학생이면 똑같이 404.
    담당 없는 학생(CSV로 올린 전교생 명단)은 누구나 열 수 있고, 접수 · 검사 시작 · 일정 추가를 하는 순간 그 상담사의 학생이 된다 (결정 17, claim_student)."""
    student = (
        db.query(Student)
        .filter(Student.id == student_id)
        .filter(mine_or_unassigned(counselor))  # 권한 필터는 DB에서 — 내 학생 또는 담당 없는 학생일 때만 찾아진다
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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담을 찾을 수 없습니다.")
    return case

def get_my_note(
        # 주소의 note_id가 '내 상담일지'면 그 상담일지를 돌려준다. 없거나 남의 것이면 똑같이 404.
        note_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> SessionNote:   # -> : 이 함수가 돌려주는 값의 타입. SessionNote 모델 객체를 돌려준다.
    note = (
        db.query(SessionNote)
        .join(SessionNote.student)  # 상담일지에 그 학생을 이어 붙여서 — 케이스 없이 적은 기록(F9-a2-①b)도 같은 길로 찾는다(일지는 늘 학생을 안다)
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

CASE_CLOSED = "종결한 상담입니다. 새 상담일지를 쓰면 새 상담이 시작됩니다."
NOTE_DISCARDED = "삭제한 일지입니다. 복원한 뒤 수정할 수 있습니다."  # 폐기 대기 중인 일지의 고치기 · 지우기 (P5-5)


def get_my_open_case(case: Annotated[Case, Depends(get_my_case)]) -> Case:
    """'내 학생의 케이스'이고 종결 전이면 돌려준다. 종결했으면 409 — 일지는 진행 중 케이스에만 쓴다 (4-5 검토: 화면만이 아니라 서버도 막는다)."""
    if case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    return case


def get_my_open_note(note: Annotated[SessionNote, Depends(get_my_note)]) -> SessionNote:
    """'내 학생의 상담일지'이고 그 케이스가 종결 전이며 지운 일지가 아니면 돌려준다. 종결했으면 409 — 고치기 · 지우기도 막는다. 지운 일지도 409(되살린 뒤에, P5-5).
    케이스 없이 적은 기록(F9-a2-①b)은 종결이 없다 — 지운 것만 본다."""
    if note.case is not None and note.case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    if note.discarded_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOTE_DISCARDED)
    return note


def get_open_run(run: Annotated[AssessmentRun, Depends(get_my_run)]) -> AssessmentRun:
    """'내 학생의 검사'이고 아직 제출 전이면 돌려준다. 이미 제출했으면 409 — 문항 받기 · 저장 · 제출은 제출 전에만."""
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    return run

# 상담사가 학급 세션을 닫은 뒤 학생 기기가 받는 문구 (F23-l). 학생 화면은 이 글을 코드를 넣는 화면에 보인다
TAKE_SESSION_CLOSED = "검사 시간이 끝났어요. 지금까지 답한 것은 저장되어 있어요. 다 못 했으면 선생님께 말해 주세요."


def get_take_run(
        token: Annotated[str, Depends(oauth2_scheme)],
        db: Annotated[Session, Depends(get_db)],
) -> AssessmentRun:
    """학생 기기의 실시 토큰(F6)으로 그 실시를 돌려준다. 코드를 다시 만들었거나(옛 코드 줄이 없다) 시간이 지났으면 401이다. 문구는 학생 말투로.

    학급 실시(F7)의 세션을 상담사가 닫았으면 그것도 401이다 (F23-l, 결정 134): '세션 닫기'가 답하던 학생의 화면까지 끝낸다.
    전에는 닫은 뒤에도 세션 만료(연 지 3시간)까지 통해서, 검사 화면을 띄워 둔 채 떠난 컴퓨터실 PC를 다음 학생이 그대로 이어 볼 수 있었다.
    저장한 답은 그대로 남는다. 그 실시는 상담사가 자기 화면에서 이어서 마칠 수 있다(화면 실시의 주소, routers/runs.py).
    """
    claims = decode_take_token(token)
    code = db.query(RunCode).filter(RunCode.run_id == claims[0]).first() if claims is not None else None
    if code is None or code.key != claims[1]:  # 코드를 다시 만들면 key가 바뀐다 — 옛 토큰은 여기서 걸린다
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="코드의 시간이 지났어요. 선생님께 새 코드를 받아 주세요.",
                            headers={"WWW-Authenticate": "Bearer"})
    run = code.run
    if run.session_id is not None:  # 학급 실시로 만든 실시: 그 세션이 닫혔는지 요청마다 본다
        session = db.get(ClassSession, run.session_id)
        if session is not None and session.closed_at is not None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=TAKE_SESSION_CLOSED, headers={"WWW-Authenticate": "Bearer"})
    return run


def get_take_open_run(run: Annotated[AssessmentRun, Depends(get_take_run)]) -> AssessmentRun:
    """학생 기기의 실시가 아직 제출 전이면 돌려준다. 제출했으면 409 — 학생 화면은 '다 마쳤어요'를 보여 준다."""
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    return run


def usable_assessments(db: Session, counselor: Counselor) -> Query:
    """이 상담사가 지금 쓸 수 있는 검사: 사용 중(active)이고, 기본 제공이거나 자기가 등록한 것이거나 우리 학교 공유(shared, F11)인 것.
    검사 목록(2-5 ①)과 검사 시작(2-4 ①)이 이 조건 하나를 같이 쓴다 — 목록엔 보이는데 시작은 안 되는 일이 없게."""
    return (
        db.query(Assessment)
        .filter(Assessment.status == "active")  # 사용 중지(retired) · 작성 중(draft)인 검사는 쓸 수 없다
        .filter(or_(Assessment.owner_id.is_(None), Assessment.owner_id == counselor.id, Assessment.visibility == "shared"))  # 남이 '본인만'으로 등록한 검사는 쓸 수 없다
    )