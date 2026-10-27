"""로그인 관련 주소가 밖으로 내보내는 모양. DB 모양(models.py)과 따로 정한다."""
from typing import Literal

from pydantic import BaseModel


class LogoutIn(BaseModel):
    """로그아웃 까닭 (P5-4) — idle: 자리 비움 잠금(4-8), lock: 머리말 '잠금' 단추(F1). 직접 누른 로그아웃은 비어 있다."""
    reason: Literal["idle", "lock"] | None = None


class TokenOut(BaseModel):
    """로그인 성공하면 돌려주는 모양 (OAuth2 표준)."""
    access_token: str
    token_type: str

class CounselorOut(BaseModel):
    """상담사를 밖으로 보여 줄 때의 모양. password_hash는 안 보여 줌."""
    id: int
    email: str
    name: str
    role: str
