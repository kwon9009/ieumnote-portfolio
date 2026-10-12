"""공통 의존성 관리 파일"""
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .core.security import decode_access_token
from .database import get_db
from .models import Counselor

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
