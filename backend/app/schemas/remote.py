"""다른 기기에서 실시 스키마 (F6): 상담사 쪽 코드 상태 · 학생 기기의 코드 입력"""
from datetime import datetime

from pydantic import BaseModel, Field


class RunCodeOut(BaseModel):
    """상담사 화면의 코드 상태 — 3초마다 받아 학생 기기가 열었는지 · 어디까지 했는지 · 제출했는지 본다."""
    code: str  # 6자리
    expires_at: datetime  # 한국 시간. 지나면 못 연다 — 코드를 다시 만든다
    opened_at: datetime | None  # 학생 기기가 연 시각. 비어 있으면 아직
    finished_at: datetime | None  # 제출했으면 그 시각 — 화면이 결과로 넘어간다
    seen_count: int  # 답했거나 건너뛴 문항 수
    item_count: int


class GoIn(BaseModel):
    """학생 기기가 치는 코드. 띄어쓰기는 지우고 본다."""
    code: str = Field(min_length=6, max_length=7)


class GoOut(BaseModel):
    """학생 기기의 실시 토큰 — 문항 받기 · 답 저장 · 제출만 된다. 상담사 정보는 없다."""
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
