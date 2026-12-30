from datetime import date, datetime

from pydantic import BaseModel, Field


class ScaleScore(BaseModel):
    """value는 글자로 받는다. T점수뿐 아니라 백분위나 '높음' 같은 말도 적는다."""

    scale: str = Field(min_length=1, max_length=40)  # 예: "D(우울)"
    value: str = Field(max_length=40)  # 예: "71"


class ExternalResultIn(BaseModel):
    test_name: str = Field(min_length=1, max_length=100)  # 예: "MMPI-A"
    administered_on: date
    agency: str | None = Field(default=None, max_length=100)  # 실시 기관, 예: "○○ Wee센터"
    scores: list[ScaleScore] = Field(default_factory=list, max_length=40)
    summary: str | None = Field(default=None, max_length=4000)  # 해석 요약


class ExternalResultOut(BaseModel):
    id: int
    student_id: int
    test_name: str
    administered_on: date
    agency: str | None
    scores: list[ScaleScore]
    summary: str | None
    recorded_by_name: str | None
    created_at: datetime
