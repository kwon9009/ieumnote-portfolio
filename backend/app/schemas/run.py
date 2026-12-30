from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt, model_validator

from .drawing import DrawingRecordOut
from .external import ExternalResultOut
from .student import StudentWithCase


class RunCreate(BaseModel):
    student_id: int
    assessment_id: str  # 예: "phq_a"
    mode: Literal["paper", "onscreen", "class"]  # 종이 입력, 1:1 화면, 학급
    administered_on: date | None = None  # 종이 검사에 답한 날. 비우면 오늘

    @model_validator(mode="after")
    def date_only_for_paper(self) -> "RunCreate":
        """화면 실시는 시작한 시각이 실시일이라 따로 받지 않는다."""
        if self.administered_on is not None and self.mode != "paper":
            raise ValueError("실시일은 종이 입력(paper)에서만 보냅니다.")
        return self


class RunOut(BaseModel):
    """점수와 위기 여부는 넣지 않는다."""

    id: int
    student_id: int
    assessment_id: str
    mode: str
    started_at: datetime
    finished_at: datetime | None  # null이면 제출 전


class FormOption(BaseModel):
    value: int
    label: str


class FormFollowup(BaseModel):
    """values 중 하나를 골랐을 때 보이는 추가 질문."""

    values: list[int]
    label: str


class FormItem(BaseModel):
    """학생에게 보이는 문항. 위기 문항인지는 넣지 않는다."""

    no: int
    text: str
    options: list[FormOption] | None = None  # 이 문항에만 쓰는 보기
    followup: FormFollowup | None = None


class FormAnswer(BaseModel):
    """이미 저장한 답. 새로고침한 뒤 이어서 답할 때 쓴다."""

    no: int
    value: int | None  # 건너뛰었으면 null
    skipped: bool
    note: str | None


class FormGate(BaseModel):
    """문항보다 먼저 묻는 질문. continue_values에 없는 답이면 문항을 묻지 않고 마친다."""

    text: str
    continue_values: list[int]
    value: int | None = None


class GateIn(BaseModel):
    value: StrictInt


class RunForm(BaseModel):
    """학생 화면에 보낼 문항. 점수 구간과 위기 규칙은 넣지 않는다."""

    run_id: int
    instruction: str
    options: list[FormOption]
    items: list[FormItem]
    answers: list[FormAnswer]
    gate: FormGate | None = None


class AnswerIn(BaseModel):
    """value와 skipped 중 하나만 보낸다."""

    value: StrictInt | None = None  # 글자나 true/false는 받지 않는다
    skipped: StrictBool = False
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def value_or_skipped(self) -> "AnswerIn":
        if self.skipped == (self.value is not None):
            raise ValueError("고른 보기(value)와 건너뛰기(skipped) 중 하나만 보내야 합니다.")
        return self


class AssessmentBrief(BaseModel):
    id: str
    name: str
    full_name: str | None
    version: str
    cutoff: int | None  # 절단점. 추이 그래프의 기준선
    scoring: Literal["sum", "category"] = "sum"  # category면 총점 없이 위험 구분만 있다
    source: str | None


class PastChoiceOut(BaseModel):
    """바뀌기 전 답."""

    value: int | None
    label: str | None
    skipped: bool
    at: datetime | None


class RunItemOut(BaseModel):
    no: int
    text: str
    crisis_item: bool
    status: Literal["answered", "skipped", "unanswered"]
    value: int | None
    label: str | None
    score: int | None
    group: str | None  # 같은 묶음에서는 가장 높은 점수 하나만 총점에 들어간다
    counted: bool  # 점수가 총점에 들어갔는지
    risk: bool = False  # 위험 구분을 높이는 응답
    note: str | None
    answered_at: datetime | None
    history: list[PastChoiceOut]  # 바뀌기 전 답(먼저 고른 것부터)


class RunGateOut(BaseModel):
    text: str
    status: Literal["answered", "unanswered"]
    value: int | None
    label: str | None
    answered_at: datetime | None
    history: list[PastChoiceOut]


class NextInterview(BaseModel):
    assessment_id: str
    name: str
    run_id: int | None  # 이미 한 면담 가운데 가장 최근 것
    band_label: str | None
    administered_on: date | None


class AlertOut(BaseModel):
    id: int
    item_no: int | None
    source: str  # "assessment_item"(위기 응답) | "crisis_item_skipped"(건너뜀)
    level: Literal["crisis", "check"]  # check는 건너뛰었거나 답이 바뀐 경우
    answer_changed: bool
    detail: str  # 알림을 만들 때의 답. 예: PHQ-A 9번 문항 며칠 동안(1점)
    created_at: datetime
    acknowledged_by: int | None
    acknowledged_by_name: str | None
    acknowledged_at: datetime | None
    next_interview: NextInterview | None = None


class RunDetail(BaseModel):
    """상담사가 보는 검사 결과."""

    id: int
    student: StudentWithCase
    assessment: AssessmentBrief
    mode: str
    started_at: datetime
    finished_at: datetime | None  # null이면 제출 전
    total_score: int | None  # 제출 전이거나 계산할 수 없으면 null
    max_score: int | None
    total_prorated: bool  # 건너뛴 문항이 있어 비례 환산한 총점
    band_label: str | None
    band_guidance: str | None
    cutoff_note: str | None
    crisis_flag: bool  # 마지막 답을 기준으로 한 위기 여부
    items: list[RunItemOut]
    gate: RunGateOut | None = None
    stopped: bool = False  # 먼저 묻는 질문에서 끝난 실시
    alerts: list[AlertOut]


class RunSummary(BaseModel):
    """검사 이력의 한 줄. 문항별 응답은 넣지 않는다."""

    id: int
    assessment: AssessmentBrief
    mode: str
    started_at: datetime
    finished_at: datetime | None
    total_score: int | None
    max_score: int | None
    total_prorated: bool
    band_label: str | None
    crisis_flag: bool
    alert_level: Literal["crisis", "check"] | None  # 알림 가운데 가장 무거운 상태
    alert_items: list[int]  # 알림이 있는 문항 번호
    seen_count: int
    item_count: int


class StudentRuns(BaseModel):
    student: StudentWithCase
    runs: list[RunSummary]
    external_results: list[ExternalResultOut]
    drawing_records: list[DrawingRecordOut]
