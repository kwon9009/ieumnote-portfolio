"""다른 기기에서 실시 (F6, 결정 72): 상담사가 실시에 1회용 6자리 코드를 만들고, 학생 기기(태블릿 · 휴대폰 · 옆 PC)는 그 코드로만 들어온다.

학생 기기엔 상담사 토큰 · 이메일이 가지 않는다. 코드를 열면 실시 하나에만 통하는 토큰(scope take)을 받고, 그 토큰으로는 문항 받기 · 답 저장 · 제출만 된다.
코드는 2시간, 한 번만 열린다(두 번째 기기는 거절). 코드를 다시 만들면 옛 코드와 옛 토큰은 바로 무효.
문항 · 저장 · 제출의 규칙은 화면 실시(routers/runs.py)와 같은 함수를 부른다 — 같은 답이면 같은 결과.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..core import login_guard
from ..core.clock import now_kst
from ..core.request_context import current_client_ip
from ..core.security import create_take_token
from ..database import get_db
from ..deps import get_current_counselor, get_my_run, get_take_open_run, get_take_run
from ..models import AssessmentRun, AuditLog, ClassSession, Counselor, RunCode
from ..schemas.remote import GoIn, GoOut, RunCodeOut
from ..schemas.run import AnswerIn, RunForm
from . import runs
from ..services.scoring import is_supervised   # 상담사 옆에서만 실시하는 검사 (F23-e)

router = APIRouter()

CODE_LIFETIME = timedelta(hours=2)  # 검사 한 번에 넉넉한 시간. 지나면 코드를 다시 만든다


def _code_out(code: RunCode) -> dict:
    run = code.run
    return {
        "code": code.code,
        "expires_at": code.expires_at,
        "opened_at": code.opened_at,
        "finished_at": run.finished_at,
        "seen_count": len(run.responses or []),
        "item_count": len(run.assessment.definition["items"]),
    }


def fresh_code(db: Session) -> str:
    """아직 살아 있는 코드(실시 코드 · 학급 세션 코드)와 겹치지 않는 6자리 (100000~999999 — 앞에 0이 오지 않게)."""
    now = now_kst()
    while True:
        candidate = str(secrets.randbelow(900000) + 100000)
        taken = db.query(RunCode).filter(RunCode.code == candidate, RunCode.expires_at > now).first()
        session = db.query(ClassSession).filter(ClassSession.code == candidate, ClassSession.expires_at > now).first()
        if taken is None and session is None:
            return candidate


@router.post("/runs/{run_id}/code", status_code=status.HTTP_201_CREATED, response_model=RunCodeOut)
def create_run_code(
    run: Annotated[AssessmentRun, Depends(get_my_run)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """코드를 만든다(있으면 새것으로 바꾼다 — 옛 코드 · 옛 토큰은 무효). 화면 실시이고 제출 전일 때만."""
    if run.mode != "onscreen":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="화면 실시만 다른 기기에서 열 수 있습니다.")
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    if is_supervised(run.assessment.definition):   # 상담사 옆에서만 실시하는 검사 (F23-e)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="이 검사는 상담사 옆에서만 실시합니다. 다른 기기에서 열 수 없습니다.")
    old = db.query(RunCode).filter(RunCode.run_id == run.id).first()
    if old is not None:
        db.delete(old)
        db.flush()
    code = RunCode(run_id=run.id, code=fresh_code(db), key=secrets.token_hex(16), expires_at=now_kst() + CODE_LIFETIME, created_by=counselor.id)
    db.add(code)
    db.add(AuditLog(counselor_id=counselor.id, action="create_code", target_type="run", target_id=run.id))
    db.commit()
    db.refresh(code)
    return _code_out(code)


@router.get("/runs/{run_id}/code", response_model=RunCodeOut)
def read_run_code(
    run: Annotated[AssessmentRun, Depends(get_my_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """지금 코드와 진행 상태. 코드가 없으면 404."""
    code = db.query(RunCode).filter(RunCode.run_id == run.id).first()
    if code is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="코드가 없습니다.")
    return _code_out(code)


@router.post("/go", response_model=GoOut)
def open_code(body: GoIn, request: Request, db: Annotated[Session, Depends(get_db)]):
    """학생 기기: 코드를 열어 실시 토큰을 받는다. 틀린 코드가 접속지마다 잠금 수를 넘으면 잠시 막는다(로그인 실패 제한과 같은 규칙)."""
    ip = current_client_ip() or (request.client.host if request.client else "unknown")
    guard_key = f"go:{ip}"  # 접속지마다 센다 — 로그인 실패 제한(login_guard)과 같은 표를 쓴다
    if login_guard.is_locked(guard_key):
        seconds = login_guard.retry_after(guard_key)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=f"코드를 여러 번 틀렸어요. {max(1, -(-seconds // 60))}분 뒤에 다시 해 주세요.",
                            headers={"Retry-After": str(seconds)})
    digits = "".join(ch for ch in body.code if ch.isdigit())
    now = now_kst()
    code = db.query(RunCode).filter(RunCode.code == digits, RunCode.expires_at > now).first() if len(digits) == 6 else None
    if code is None and len(digits) == 6:
        from .classroom import class_label, open_session_by_code, session_numbers  # 학급 세션 코드인가 (F7) — 순환 import를 피해 여기서
        session = open_session_by_code(db, digits)
        if session is not None:
            login_guard.clear(guard_key)
            return {"kind": "class", "class_label": class_label(session), "assessment_name": session.assessment.name, "numbers": session_numbers(db, session)}
    if code is None:
        login_guard.record_failure(guard_key)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="코드가 맞지 않거나 시간이 지났어요. 선생님께 확인해 주세요.")
    if code.opened_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 다른 기기에서 연 코드예요. 선생님께 새 코드를 받아 주세요.")
    if code.run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 끝난 검사예요.")
    login_guard.clear(guard_key)
    code.opened_at = now
    db.add(AuditLog(counselor_id=code.created_by, action="open_code", target_type="run", target_id=code.run_id))  # 학생 기기가 열었다 — 접속지는 자동
    db.commit()
    expires_utc = datetime.now(timezone.utc) + (code.expires_at - now)  # 토큰 만료 = 코드 만료
    return {"kind": "run", "access_token": create_take_token(code.run_id, code.key, expires_utc), "expires_at": code.expires_at}


@router.get("/take/form", response_model=RunForm, response_model_exclude_unset=True)  # exclude_unset: 화면 실시의 문항 주소와 같은 모양으로 내보낸다(F23-h)
def take_form(run: Annotated[AssessmentRun, Depends(get_take_open_run)]):
    """학생 기기용 문항. 화면 실시와 같은 내용이다(점수와 위기 표시 없음).

    모양도 화면 실시의 주소(runs.read_run_form)와 같아야 한다: 없는 칸(문항만의 보기, 덧붙여 적는 물음, 먼저 묻는 질문)은 null로 채우지 않고 뺀다.
    한쪽만 null로 채워 보내던 때, 학생 검사 화면이 그 null을 '물음이 있다'로 읽어 학생 기기에서 보기를 고르는 순간 화면이 비었다 (F23-h).
    """
    return runs.read_run_form(run)


@router.put("/take/answers/{no}", status_code=status.HTTP_204_NO_CONTENT)
def take_answer(no: int, answer_in: AnswerIn, run: Annotated[AssessmentRun, Depends(get_take_open_run)], db: Annotated[Session, Depends(get_db)]):
    """학생 기기용 저장 — 위기 알림까지 화면 실시와 같은 함수."""
    runs.save_answer(no, answer_in, run, db)


@router.post("/take/submit", status_code=status.HTTP_204_NO_CONTENT)
def take_submit(run: Annotated[AssessmentRun, Depends(get_take_open_run)], db: Annotated[Session, Depends(get_db)]):
    """학생 기기용 제출 — 채점은 서버가, 돌려주는 것은 204뿐."""
    runs.submit_run(run, db)


@router.get("/take/status")
def take_status(run: Annotated[AssessmentRun, Depends(get_take_run)]):
    """학생 기기가 '이 검사를 아직 해도 되는가'만 묻는다. 검사 화면이 15초마다 부른다 (F23-l).
    코드를 다시 만들었거나, 시간이 지났거나, 상담사가 학급 세션을 닫았으면 401이고 학생 기기는 검사 화면을 닫는다. 제출한 실시는 200이다."""
    return {"finished": run.finished_at is not None}
