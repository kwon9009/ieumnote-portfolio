"""로그인 주소. 이메일과 비밀번호를 확인하고 로그인 토큰을 내어준다"""
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..core import login_guard
from ..core.config import SESSION_MAX_MINUTES
from ..core.security import DUMMY_HASH, create_access_token, decode_access_token_payload, session_started_at, verify_password
from ..database import get_db
from ..deps import get_current_counselor, oauth2_scheme
from ..models import Counselor
from ..schemas.auth import CounselorOut, TokenOut

router = APIRouter()

# 로그인 API
@router.post("/auth/login", response_model=TokenOut)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],      # OAuth2PasswordRequestForm : FastAPI에서 제공하는 로그인 폼. username, password 칸이 있음,
    # Depends(get_db) : FastAPI에서 제공하는 의존성 주입. get_db()를 호출해서 DB 세션을 만들어서 db에 넣어줌
    db: Annotated[Session, Depends(get_db)],
):
    """이메일(username 칸)과 비밀번호가 맞으면 로그인 토큰을 돌려준다. 같은 이메일로 너무 많이 틀리면 잠시 막는다(429, P5 점검 2)."""
    if login_guard.is_locked(form.username):
        seconds = login_guard.retry_after(form.username)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail=f"로그인 시도가 너무 많습니다. {max(1, -(-seconds // 60))}분 뒤에 다시 시도하세요.",
                            headers={"Retry-After": str(seconds)})
    counselor = db.query(Counselor).filter(Counselor.email == form.username).first()  # 이메일로 상담사 찾기

    # 없는 이메일이어도 가짜 해시로 한 번 확인한다 -> 응답 시간이 같아져서 가입 여부가 새지 않는다
    password_ok = verify_password(form.password, counselor.password_hash if counselor else DUMMY_HASH)

    if counselor is None or not password_ok:  # 이메일이 없거나, 비밀번호가 틀리면
        login_guard.record_failure(form.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="이메일 또는 비밀번호가 올바르지 않습니다.", # 둘 중 무엇이 틀렸는지 알려주면 가입 여부가 새므로, 그냥 "둘 중 하나가 틀렸다"라고만 알려준다
            headers={"WWW-Authenticate": "Bearer"}, # 
        )

    login_guard.clear(form.username)
    return {"access_token": create_access_token(counselor.id), "token_type": "bearer"}  # 로그인 토큰을 만들어서 돌려준다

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
