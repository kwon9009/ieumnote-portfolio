"""다른 기기에서 실시 스키마 (F6): 상담사 쪽 코드 상태 · 학생 기기의 코드 입력"""
from datetime import datetime
from typing import Literal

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


class NumberOut(BaseModel):
    """학급 실시(F7)의 출석번호 하나와 상태 — 이름은 없다."""
    number: int
    status: Literal["none", "joined", "done", "other"]


class GoOut(BaseModel):
    """코드를 연 결과. run: 실시 토큰(문항 받기 · 답 저장 · 제출만, 상담사 정보 없음). class: 학급 세션 — 번호를 고른 뒤 토큰을 받는다(F7)."""
    kind: Literal["run", "class"]
    access_token: str | None = None
    token_type: str = "bearer"
    expires_at: datetime | None = None
    class_label: str | None = None  # "2학년 1반"
    assessment_name: str | None = None
    numbers: list[NumberOut] | None = None
