from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class RunCodeOut(BaseModel):
    """상담사 화면이 3초마다 조회한다."""

    code: str
    expires_at: datetime
    opened_at: datetime | None  # 학생 기기가 연 시각
    finished_at: datetime | None  # 제출한 시각
    seen_count: int  # 답했거나 건너뛴 문항 수
    item_count: int


class GoIn(BaseModel):
    """띄어쓰기는 지우고 확인한다."""

    code: str = Field(min_length=6, max_length=7)


class NumberOut(BaseModel):
    """학급 실시의 출석번호와 상태. 이름은 넣지 않는다."""

    number: int
    status: Literal["none", "joined", "done"]


class GoOut(BaseModel):
    """run이면 실시 토큰을 받고, class면 출석번호를 고른 뒤에 받는다."""

    kind: Literal["run", "class"]
    access_token: str | None = None
    token_type: str = "bearer"
    expires_at: datetime | None = None
    class_label: str | None = None  # 예: "2학년 1반"
    assessment_name: str | None = None
    numbers: list[NumberOut] | None = None
