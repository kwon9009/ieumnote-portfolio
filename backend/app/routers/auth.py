"""로그인 주소. 이메일과 비밀번호를 확인하고 로그인 토큰을 내어준다. 로그인 · 실패 · 로그아웃은 접속기록에 남는다 (P5-4)"""
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..core import login_guard, pin_guard
from ..core.config import PIN_MAX_FAILURES, SESSION_MAX_MINUTES, TRIAL
from ..core.request_context import current_client_ip
from ..core import keywrap
from ..core.security import DUMMY_HASH, create_access_token, create_lock_token, decode_access_token_payload, decode_lock_token, session_started_at, verify_password
from ..database import get_db
from ..deps import get_current_counselor, oauth2_scheme
from ..models import AuditLog, Counselor
from ..schemas.auth import CounselorOut, LockIn, LockOut, LogoutIn, TokenOut, UnlockIn

router = APIRouter()


def record(db: Session, action: str, counselor: Counselor | None, detail: str | None = None) -> None:
    """접속기록 한 줄 (P5-4): login · login_failed · logout. 접속지(IP)는 AuditLog 기본값이 요청에서 채운다."""
    db.add(AuditLog(counselor_id=counselor.id if counselor else None, action=action, target_type="counselor",
                    target_id=counselor.id if counselor else None, detail=detail))
    db.commit()


EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def tried_email(username: str) -> str:
    """없는 이메일로 실패했을 때 남길 값 — 이메일 꼴일 때만 그대로(200자까지), 아니면 표시만. 이메일 칸에 잘못 친 비밀번호가 2년 보관되는 접속기록에 남지 않게 (P5-4 검토)."""
    value = username.strip()
    return value[:200] if EMAIL_SHAPE.match(value) else "(이메일 꼴 아님)"


# 로그인 API
@router.post("/auth/login", response_model=TokenOut)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],      # OAuth2PasswordRequestForm : FastAPI에서 제공하는 로그인 폼. username, password 칸이 있음,
    # Depends(get_db) : FastAPI에서 제공하는 의존성 주입. get_db()를 호출해서 DB 세션을 만들어서 db에 넣어줌
    db: Annotated[Session, Depends(get_db)],
):
    """이메일(username 칸)과 비밀번호가 맞으면 로그인 토큰을 돌려준다. 같은 이메일로 너무 많이 틀리면 잠시 막는다(429, P5 점검 2).
    이메일은 저장할 때(첫 등록 · 계정 추가 · app.counselor)처럼 앞뒤 공백을 떼고 소문자로 본다 — 'Seo@School.kr'로 등록한 상담사가 그대로 쳐도 들어온다(F16)."""
    email = form.username.strip().lower()
    if login_guard.is_locked(email):
        seconds = login_guard.retry_after(email)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail=f"로그인 시도가 너무 많습니다. {max(1, -(-seconds // 60))}분 뒤에 다시 시도하세요.",
                            headers={"Retry-After": str(seconds)})
    counselor = db.query(Counselor).filter(Counselor.email == email).first()  # 이메일로 상담사 찾기

    # 없는 이메일이어도 가짜 해시로 한 번 확인한다 -> 응답 시간이 같아져서 가입 여부가 새지 않는다
    password_ok = verify_password(form.password, counselor.password_hash if counselor else DUMMY_HASH)

    if counselor is None or not password_ok:  # 이메일이 없거나, 비밀번호가 틀리면
        login_guard.record_failure(email)
        if login_guard.may_record_failure(current_client_ip()):  # 접속지마다 잠금 시간 안에 50줄까지 — 잠긴 뒤(429)와 함께, 홍수가 표를 키우지 못하게
            record(db, "login_failed", counselor, detail=None if counselor else tried_email(email))  # 상담사가 있으면 번호로 충분
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="이메일 또는 비밀번호가 올바르지 않습니다.", # 둘 중 무엇이 틀렸는지 알려주면 가입 여부가 새므로, 그냥 "둘 중 하나가 틀렸다"라고만 알려준다
            headers={"WWW-Authenticate": "Bearer"}, # 
        )

    if not keywrap.is_current(counselor.key_wrap):   # 열쇠를 비밀번호로 싸 둔다(F16-c) — 없거나 키가 바뀐 뒤 첫 로그인(record가 commit)
        counselor.key_wrap = keywrap.stored_for(form.password)
    login_guard.clear(email)
    token = create_access_token(counselor.id)  # record()의 commit 뒤에 읽으면 상담사를 다시 조회하므로 먼저 만든다
    record(db, "login", counselor)
    return {"access_token": token, "token_type": "bearer"}  # 로그인 토큰을 만들어서 돌려준다


@router.post("/auth/trial", response_model=TokenOut)
def enter_trial(db: Annotated[Session, Depends(get_db)]):
    """체험판 들어가기: 비밀번호 없이 가상 상담사(seed가 맨 먼저 넣는 상담사)의 토큰을 준다. 체험판(config.TRIAL)이 아닌 서버에는 없는 주소다(404)."""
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
    """로그아웃을 접속기록에 남긴다 (P5-4). 토큰은 서버가 기억하지 않으므로(JWT) 지우는 것은 브라우저 몫 — 만료 전까지 유효한 것은 그대로(P5 메모)."""
    record(db, "logout", counselor, detail=body.reason if body else None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/lock", response_model=LockOut)
def lock(
    token: Annotated[str, Depends(oauth2_scheme)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    body: LockIn | None = None,
):
    """잠글 때 (F20-b, 결정 96): 접속기록에 로그아웃(idle · lock)을 남기고 잠금 표를 준다 — 같은 브라우저가 PIN으로 풀 때 내민다.
    표의 만료는 비밀번호로 로그인한 때 + SESSION_MAX_MINUTES: 갱신(refresh)과 같은 상한이라 PIN으로 아무리 풀어도 하루에 한 번은 비밀번호를 친다.
    브라우저는 토큰을 지운다(전처럼). 표는 토큰이 아니라서 상담사 주소에선 통하지 않는다(scope lock)."""
    started = session_started_at(decode_access_token_payload(token) or {})
    record(db, "logout", counselor, detail=body.reason if body else "lock")
    ticket = create_lock_token(counselor.id, started, started + timedelta(minutes=SESSION_MAX_MINUTES))
    return {"lock_token": ticket, "has_pin": counselor.pin_hash is not None}


@router.post("/auth/unlock", response_model=TokenOut)
def unlock(body: UnlockIn, db: Annotated[Session, Depends(get_db)]):
    """PIN으로 잠금 풀기 (F20-b): 잠글 때 받은 표와 PIN이 맞으면 새 로그인 토큰(비밀번호로 처음 로그인한 시각은 이어받는다). 표는 한 번만 쓴다.
    표가 없거나 만료 · 위조면 401. 같은 표로 PIN_MAX_FAILURES번 틀리면 423이고 그 뒤엔 맞는 PIN도 423 — 비밀번호로 로그인해야 한다.
    틀린 것은 접속기록에 login_failed(pin), 푼 것은 login(pin)."""
    payload = decode_lock_token(body.lock_token)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="잠금 표가 없거나 만료되었습니다. 비밀번호로 로그인하세요.")
    jti = payload["jti"]
    if pin_guard.is_burned(jti):
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="이 잠금은 더 이상 PIN으로 풀 수 없습니다. 비밀번호로 로그인하세요.")
    counselor = db.get(Counselor, int(payload["sub"]))
    if counselor is None or counselor.pin_hash is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="PIN이 없습니다. 비밀번호로 로그인하세요.")
    if not verify_password(body.pin, counselor.pin_hash):
        count = pin_guard.record_failure(jti, payload["exp"])
        if login_guard.may_record_failure(current_client_ip()):
            record(db, "login_failed", counselor, detail="pin")
        if count >= PIN_MAX_FAILURES:
            raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=f"PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 비밀번호로 로그인하세요.")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail=f"PIN이 맞지 않습니다. {PIN_MAX_FAILURES - count}번 더 틀리면 비밀번호로만 풀 수 있습니다.")
    pin_guard.burn(jti, payload["exp"])  # 푼 표는 끝 — 한 번만 쓴다
    token = create_access_token(counselor.id, auth_time=session_started_at(payload))
    record(db, "login", counselor, detail="pin")
    return {"access_token": token, "token_type": "bearer"}

@router.post("/auth/refresh", response_model=TokenOut)
def refresh(
    token: Annotated[str, Depends(oauth2_scheme)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
):
    """아직 유효한 토큰을 새 토큰으로 바꿔 준다 (P5-3) — 일하는 동안은 로그인이 끊기지 않게, 화면이 수명의 절반이 지난 뒤 직접 조작이 있으면 부른다.
    만료되거나 가짜인 토큰은 401(위의 의존성). 비밀번호로 로그인한 지 SESSION_MAX_MINUTES가 지났으면 갱신해 주지 않는다(401) — 새어 나간 토큰을 영원히 살릴 수 없게."""
    started = session_started_at(decode_access_token_payload(token) or {})
    if datetime.now(timezone.utc) >= started + timedelta(minutes=SESSION_MAX_MINUTES):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="로그인이 필요합니다.", headers={"WWW-Authenticate": "Bearer"})
    return {"access_token": create_access_token(counselor.id, auth_time=started), "token_type": "bearer"}  # 처음 로그인한 시각은 그대로 이어받는다


@router.get("/auth/me", response_model=CounselorOut)
def read_me(counselor: Annotated[Counselor, Depends(get_current_counselor)]):
    """지금 로그인한 상담사 정보. 비밀번호 해시는 절대 내보내지 않는다."""
    return counselor
