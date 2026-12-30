"""로그인 API. 로그인과 실패, 로그아웃은 접속기록에 남긴다."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..core import keywrap, login_guard, pin_guard
from ..core.config import PIN_MAX_FAILURES, SESSION_MAX_MINUTES, TRIAL
from ..core.request_context import current_client_ip
from ..core.security import (
    DUMMY_HASH,
    create_access_token,
    create_lock_token,
    decode_access_token_payload,
    decode_lock_token,
    session_started_at,
    verify_password,
)
from ..database import get_db
from ..deps import get_current_counselor, oauth2_scheme
from ..models import AuditLog, Counselor
from ..schemas.auth import CounselorOut, LockIn, LockOut, LogoutIn, TokenOut, UnlockIn

router = APIRouter()


def record(db: Session, action: str, counselor: Counselor | None, detail: str | None = None) -> None:
    """접속기록을 남긴다. IP는 AuditLog의 기본값이 요청에서 채운다."""
    db.add(
        AuditLog(
            counselor_id=counselor.id if counselor else None,
            action=action,
            target_type="counselor",
            target_id=counselor.id if counselor else None,
            detail=detail,
        )
    )
    db.commit()


EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def tried_email(username: str) -> str:
    """없는 이메일로 실패했을 때 접속기록에 남길 값.

    이메일 칸에 비밀번호를 잘못 넣는 경우가 있어서 이메일 형식일 때만 그대로 적는다.
    """
    value = username.strip()
    return value[:200] if EMAIL_SHAPE.match(value) else "(이메일 꼴 아님)"


@router.post("/auth/login", response_model=TokenOut)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
):
    """이메일(username 칸)과 비밀번호로 로그인한다. 같은 이메일로 여러 번 틀리면 429."""
    email = form.username.strip().lower()
    if login_guard.is_locked(email):
        seconds = login_guard.retry_after(email)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"로그인 시도가 너무 많습니다. {max(1, -(-seconds // 60))}분 뒤에 다시 시도하세요.",
            headers={"Retry-After": str(seconds)},
        )
    counselor = db.query(Counselor).filter(Counselor.email == email).first()

    # 없는 이메일이어도 해시를 한 번 계산한다. 응답 시간으로 가입 여부를 알 수 없게 하기 위해서다
    password_ok = verify_password(form.password, counselor.password_hash if counselor else DUMMY_HASH)

    if counselor is None or not password_ok:
        login_guard.record_failure(email)
        # 요청이 몰려도 접속기록이 끝없이 쌓이지 않도록 IP마다 줄 수를 제한한다
        if login_guard.may_record_failure(current_client_ip()):
            record(db, "login_failed", counselor, detail=None if counselor else tried_email(email))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="이메일 또는 비밀번호가 올바르지 않습니다.",  # 어느 쪽이 틀렸는지 알려 주지 않는다
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 첫 로그인이거나 DATA_KEY가 바뀌었으면 비밀번호로 다시 감싼다
    if not keywrap.is_current(counselor.key_wrap):
        counselor.key_wrap = keywrap.stored_for(form.password)
    login_guard.clear(email)
    token = create_access_token(counselor.id)  # record()가 커밋하면 counselor를 다시 조회하므로 먼저 만든다
    record(db, "login", counselor)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/auth/trial", response_model=TokenOut)
def enter_trial(db: Annotated[Session, Depends(get_db)]):
    """비밀번호 없이 가상 상담사로 들어간다. 체험판이 아니면 404."""
    counselor = db.query(Counselor).order_by(Counselor.id).first() if TRIAL else None
    if counselor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    token = create_access_token(counselor.id)
    record(db, "login", counselor, detail="trial")
    return {"access_token": token, "token_type": "bearer"}


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    body: LogoutIn | None = None,
):
    """로그아웃을 접속기록에 남긴다. 토큰은 브라우저가 지운다."""
    record(db, "logout", counselor, detail=body.reason if body else None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/lock", response_model=LockOut)
def lock(
    token: Annotated[str, Depends(oauth2_scheme)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    body: LockIn | None = None,
):
    """화면을 잠근다. PIN으로 풀 때 쓸 잠금 토큰을 돌려준다.

    잠금 토큰은 비밀번호로 로그인한 때부터 SESSION_MAX_MINUTES까지만 유효해서 PIN만으로 계속 쓸 수는 없다.
    """
    started = session_started_at(decode_access_token_payload(token) or {})
    record(db, "logout", counselor, detail=body.reason if body else "lock")
    ticket = create_lock_token(counselor.id, started, started + timedelta(minutes=SESSION_MAX_MINUTES))
    return {"lock_token": ticket, "has_pin": counselor.pin_hash is not None}


@router.post("/auth/unlock", response_model=TokenOut)
def unlock(body: UnlockIn, db: Annotated[Session, Depends(get_db)]):
    """PIN으로 잠금을 푼다. 잠금 토큰은 한 번만 쓸 수 있다.

    토큰이 없거나 만료됐으면 401. PIN을 PIN_MAX_FAILURES번 틀리면 423이고, 그 뒤로는 비밀번호로 로그인해야 한다.
    """
    payload = decode_lock_token(body.lock_token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="잠금 표가 없거나 만료되었습니다. 비밀번호로 로그인하세요."
        )
    jti = payload["jti"]
    if pin_guard.is_burned(jti):
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="이 잠금은 더 이상 PIN으로 풀 수 없습니다. 비밀번호로 로그인하세요.",
        )
    counselor = db.get(Counselor, int(payload["sub"]))
    if counselor is None or counselor.pin_hash is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="PIN이 없습니다. 비밀번호로 로그인하세요.")
    if not verify_password(body.pin, counselor.pin_hash):
        count = pin_guard.record_failure(jti, payload["exp"])
        if login_guard.may_record_failure(current_client_ip()):
            record(db, "login_failed", counselor, detail="pin")
        if count >= PIN_MAX_FAILURES:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=f"PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 비밀번호로 로그인하세요.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"PIN이 맞지 않습니다. {PIN_MAX_FAILURES - count}번 더 틀리면 비밀번호로만 풀 수 있습니다.",
        )
    pin_guard.burn(jti, payload["exp"])
    token = create_access_token(counselor.id, auth_time=session_started_at(payload))
    record(db, "login", counselor, detail="pin")
    return {"access_token": token, "token_type": "bearer"}


@router.post("/auth/refresh", response_model=TokenOut)
def refresh(
    token: Annotated[str, Depends(oauth2_scheme)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
):
    """유효한 토큰을 새 토큰으로 바꾼다.

    비밀번호로 로그인한 지 SESSION_MAX_MINUTES가 지났으면 401. 유출된 토큰을 계속 갱신할 수 없게 하기 위해서다.
    """
    started = session_started_at(decode_access_token_payload(token) or {})
    if datetime.now(UTC) >= started + timedelta(minutes=SESSION_MAX_MINUTES):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="로그인이 필요합니다.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"access_token": create_access_token(counselor.id, auth_time=started), "token_type": "bearer"}


@router.get("/auth/me", response_model=CounselorOut)
def read_me(counselor: Annotated[Counselor, Depends(get_current_counselor)]):
    """로그인한 상담사의 정보."""
    return counselor
