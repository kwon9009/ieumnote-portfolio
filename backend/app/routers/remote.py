"""다른 기기에서 실시하는 검사 API.

상담사가 6자리 코드를 만들면 학생이 태블릿이나 휴대폰에서 그 코드로 들어온다. 코드는 두 시간 동안 한 번만 열 수 있다.
학생 기기는 그 검사에만 쓸 수 있는 토큰(scope take)을 받고, 문항 조회와 저장, 제출만 할 수 있다.
코드를 다시 만들면 먼저 만든 코드와 토큰은 무효가 된다.
"""

import secrets
from datetime import UTC, datetime, timedelta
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
from ..services.scoring import is_supervised
from . import runs

router = APIRouter()

CODE_LIFETIME = timedelta(hours=2)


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
    """사용 중인 코드와 겹치지 않는 6자리 번호(100000 이상)."""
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
    """코드를 새로 만든다. 제출하지 않은 화면 실시에만 만들 수 있다."""
    if run.mode != "onscreen":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="화면 실시만 다른 기기에서 열 수 있습니다.")
    if run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 제출한 검사입니다.")
    if is_supervised(run.assessment.definition):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="이 검사는 상담사 옆에서만 실시합니다. 다른 기기에서 열 수 없습니다.",
        )
    old = db.query(RunCode).filter(RunCode.run_id == run.id).first()
    if old is not None:
        db.delete(old)
        db.flush()
    code = RunCode(
        run_id=run.id,
        code=fresh_code(db),
        key=secrets.token_hex(16),
        expires_at=now_kst() + CODE_LIFETIME,
        created_by=counselor.id,
    )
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
    """코드를 열어 실시 토큰을 받는다. 같은 IP에서 여러 번 틀리면 잠시 막는다."""
    ip = current_client_ip() or (request.client.host if request.client else "unknown")
    guard_key = f"go:{ip}"  # IP마다 센다. 로그인 실패 제한과 같은 테이블을 쓴다
    if login_guard.is_locked(guard_key):
        seconds = login_guard.retry_after(guard_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"코드를 여러 번 틀렸어요. {max(1, -(-seconds // 60))}분 뒤에 다시 해 주세요.",
            headers={"Retry-After": str(seconds)},
        )
    digits = "".join(ch for ch in body.code if ch.isdigit())
    now = now_kst()
    code = (
        db.query(RunCode).filter(RunCode.code == digits, RunCode.expires_at > now).first() if len(digits) == 6 else None
    )
    if code is None and len(digits) == 6:
        from .classroom import class_name, open_session_by_code, session_numbers

        session = open_session_by_code(db, digits)
        if session is not None:
            login_guard.clear(guard_key)
            return {
                "kind": "class",
                "class_label": class_name(session),
                "assessment_name": session.assessment.name,
                "numbers": session_numbers(db, session),
            }
    if code is None:
        login_guard.record_failure(guard_key)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="코드가 맞지 않거나 시간이 지났어요. 선생님께 확인해 주세요."
        )
    if code.opened_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="이미 다른 기기에서 연 코드예요. 선생님께 새 코드를 받아 주세요.",
        )
    if code.run.finished_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 끝난 검사예요.")
    login_guard.clear(guard_key)
    code.opened_at = now
    db.add(AuditLog(counselor_id=code.created_by, action="open_code", target_type="run", target_id=code.run_id))
    db.commit()
    expires_utc = datetime.now(UTC) + (code.expires_at - now)
    return {
        "kind": "run",
        "access_token": create_take_token(code.run_id, code.key, expires_utc),
        "expires_at": code.expires_at,
    }


@router.get("/take/form", response_model=RunForm, response_model_exclude_unset=True)
def take_form(run: Annotated[AssessmentRun, Depends(get_take_open_run)]):
    """학생 기기에 보낼 문항. 응답 모양은 화면 실시(runs.read_run_form)와 같아야 한다.

    없는 칸은 null로 채우지 않고 뺀다(exclude_unset). null이 오면 화면이 추가 질문이 있는 것으로 읽는다.
    """
    return runs.read_run_form(run)


@router.put("/take/answers/{no}", status_code=status.HTTP_204_NO_CONTENT)
def take_answer(
    no: int,
    answer_in: AnswerIn,
    run: Annotated[AssessmentRun, Depends(get_take_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 기기에서 응답을 저장한다."""
    runs.save_answer(no, answer_in, run, db)


@router.post("/take/submit", status_code=status.HTTP_204_NO_CONTENT)
def take_submit(run: Annotated[AssessmentRun, Depends(get_take_open_run)], db: Annotated[Session, Depends(get_db)]):
    """학생 기기에서 제출한다. 결과는 돌려주지 않는다."""
    runs.submit_run(run, db)


@router.get("/take/status")
def take_status(run: Annotated[AssessmentRun, Depends(get_take_run)]):
    """검사를 계속해도 되는지 확인한다. 학생 기기가 15초마다 부르고, 401이면 검사 화면을 닫는다."""
    return {"finished": run.finished_at is not None}
