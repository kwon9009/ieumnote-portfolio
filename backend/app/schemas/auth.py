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

class LockIn(BaseModel):
    """잠글 때 까닭 (F20-b) — idle: 자리 비움 잠금, lock: 사이드바 '잠금' 단추. 접속기록엔 전처럼 logout(idle · lock)으로 남는다."""
    reason: Literal["idle", "lock"] = "lock"


class LockOut(BaseModel):
    """잠근 브라우저가 받아 두는 잠금 표 (F20-b, 결정 96) — PIN으로 풀 때 내민다. has_pin이 거짓이면 화면은 PIN 칸을 보이지 않는다."""
    lock_token: str
    has_pin: bool


class UnlockIn(BaseModel):
    lock_token: str
    pin: str


class CounselorOut(BaseModel):
    """상담사를 밖으로 보여 줄 때의 모양. password_hash는 안 보여 줌."""
    id: int
    email: str
    name: str
    role: str
    has_pin: bool  # 잠금 해제 PIN을 정해 두었나 (F20-b) — 설정의 'PIN' 칸이 본다
