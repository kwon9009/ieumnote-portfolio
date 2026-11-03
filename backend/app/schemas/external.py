"""외부 검사 결과 스키마 (F10, ⑨): 밖에서 실시한 검사의 결과만 — 검사지 · 문항은 받지 않는다."""
from datetime import date, datetime

from pydantic import BaseModel, Field


class ScaleScore(BaseModel):
    """척도 하나의 점수. 값은 글자 — T점수(71)도, 백분위도, '높음' 같은 말도 그대로 적는다."""
    scale: str = Field(min_length=1, max_length=40)  # 예: "D(우울)"
    value: str = Field(max_length=40)  # 예: "71"


class ExternalResultIn(BaseModel):
    """새로 적기 · 고치기에 받는 내용. 실시일은 오늘 이후 · 2000년 전이면 서버가 422."""
    test_name: str = Field(min_length=1, max_length=100)  # 예: "MMPI-A"
    administered_on: date  # 실시일
    agency: str | None = Field(default=None, max_length=100)  # 실시 기관 — 예: "○○ Wee센터"
    scores: list[ScaleScore] = Field(default_factory=list, max_length=40)
    summary: str | None = Field(default=None, max_length=4000)  # 해석 요약 — 민감정보, 암호화 칸


class ExternalResultOut(BaseModel):
    """한 건 — 검사 이력 표의 한 줄과 고치기 창이 쓴다."""
    id: int
    student_id: int
    test_name: str
    administered_on: date
    agency: str | None
    scores: list[ScaleScore]
    summary: str | None
    recorded_by_name: str | None  # 기록한 상담사 이름
    created_at: datetime
