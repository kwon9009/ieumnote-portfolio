"""검사 실시 스키마"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt, model_validator


class RunCreate(BaseModel):
    """검사를 시작할 때 받는 내용. 상담사는 토큰에서, 시작 시각은 서버가 정한다 (요청에서 받지 않는다)."""
    student_id: int
    assessment_id: str  # 예: "phq_a"
    mode: Literal["paper", "onscreen", "class"]  # A 종이 후 입력 · B 1:1 화면 · C 학급 (결정 5). 다른 값이면 422


class RunOut(BaseModel):
    """검사 실시 한 건. 점수 · 위기 여부는 여기 없다 — 상담사용 결과 주소(2-4 ③)에서만 준다."""
    id: int
    student_id: int
    assessment_id: str
    mode: str
    started_at: datetime  # 한국 시간
    finished_at: datetime | None  # 비어 있으면 아직 제출 전


class FormOption(BaseModel):
    """보기 하나. value는 '몇 번 보기를 골랐나'를 나타내는 번호 — 학생 화면은 고른 번호를 그대로 돌려보낸다."""
    value: int
    label: str  # 예: "며칠 동안"


class FormItem(BaseModel):
    """문항 하나 — 번호와 글만. 위기 문항 표시(crisis_flag)는 일부러 없다."""
    no: int
    text: str


class RunForm(BaseModel):
    """학생 화면용 문항. 검사 이름 · 점수 구간 · 위기 규칙 · 상담사 안내는 일부러 담지 않는다."""
    run_id: int
    instruction: str  # 예: "지난 2주 동안, 다음과 같은 문제들로 인해 얼마나 자주 방해를 받았나요?"
    options: list[FormOption]  # 모든 문항이 같은 보기를 쓴다
    items: list[FormItem]


class AnswerIn(BaseModel):
    """문항 하나의 응답 — 고른 보기(value) 또는 건너뛰기(skipped) 중 하나. 문항 번호는 주소에서 받는다 (PUT /api/runs/{run_id}/answers/{no})."""
    value: StrictInt | None = None  # 고른 보기 번호. 글자 "1" · true/false · 1.0은 숫자로 치지 않는다 (422)
    skipped: StrictBool = False  # 학생이 이 문항을 건너뜀 — 답하지 않은 것도 기록한다 (2-4 ②-b)
    note: str | None = Field(default=None, max_length=200)  # 이 문항에 덧붙인 한 줄 (선택, 건너뛸 때도 쓸 수 있다)

    @model_validator(mode="after")
    def value_or_skipped(self) -> "AnswerIn":
        """둘 다 있거나 둘 다 없으면 422 — 무엇을 저장할지 알 수 없다."""
        if self.skipped == (self.value is not None):
            raise ValueError("고른 보기(value)와 건너뛰기(skipped) 중 하나만 보내야 합니다.")
        return self
