from typing import Literal

from pydantic import BaseModel


class LogoutIn(BaseModel):
    """reason은 idle(자리 비움)이나 lock(잠금 버튼). 직접 로그아웃했으면 비어 있다."""

    reason: Literal["idle", "lock"] | None = None


class TokenOut(BaseModel):
    """OAuth2 표준 응답."""

    access_token: str
    token_type: str


class LockIn(BaseModel):
    """idle: 자리 비움, lock: 잠금 버튼."""

    reason: Literal["idle", "lock"] = "lock"


class LockOut(BaseModel):
    """PIN으로 풀 때 쓰는 잠금 토큰. has_pin이 False면 화면은 PIN 칸을 보이지 않는다."""

    lock_token: str
    has_pin: bool


class UnlockIn(BaseModel):
    lock_token: str
    pin: str


class CounselorOut(BaseModel):
    """상담사 정보. password_hash는 넣지 않는다."""

    id: int
    email: str
    name: str
    role: str
    has_pin: bool
