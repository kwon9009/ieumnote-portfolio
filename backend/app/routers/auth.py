"""로그인 주소. 이메일과 비밀번호를 확인하고 로그인 토큰을 내어준다"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..core.security import DUMMY_HASH, create_access_token, verify_password
from ..database import get_db
from ..deps import get_current_counselor
from ..models import Counselor

router = APIRouter()

# 로그인 API
@router.post("/auth/login")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],      # OAuth2PasswordRequestForm : FastAPI에서 제공하는 로그인 폼. username, password 칸이 있음,
    # Depends(get_db) : FastAPI에서 제공하는 의존성 주입. get_db()를 호출해서 DB 세션을 만들어서 db에 넣어줌
    db: Annotated[Session, Depends(get_db)],
):
    """이메일(username 칸)과 비밀번호가 맞으면 로그인 토큰을 돌려준다."""
    counselor = db.query(Counselor).filter(Counselor.email == form.username).first()  # 이메일로 상담사 찾기

    # 없는 이메일이어도 가짜 해시로 한 번 확인한다 -> 응답 시간이 같아져서 가입 여부가 새지 않는다
    password_ok = verify_password(form.password, counselor.password_hash if counselor else DUMMY_HASH)

    if counselor is None or not password_ok:  # 이메일이 없거나, 비밀번호가 틀리면
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="이메일 또는 비밀번호가 올바르지 않습니다.", # 둘 중 무엇이 틀렸는지 알려주면 가입 여부가 새므로, 그냥 "둘 중 하나가 틀렸다"라고만 알려준다
            headers={"WWW-Authenticate": "Bearer"}, # 
        )

    return {"access_token": create_access_token(counselor.id), "token_type": "bearer"}  # 로그인 토큰을 만들어서 돌려준다

@router.get("/auth/me")
def read_me(counselor: Annotated[Counselor, Depends(get_current_counselor)]):
    """지금 로그인한 상담사 정보. 비밀번호 해시는 절대 내보내지 않는다."""
    return {
        "id": counselor.id,
        "email": counselor.email,
        "name": counselor.name,
        "role": counselor.role,
    }
