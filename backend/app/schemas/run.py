"""검사 실시 스키마"""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt, model_validator

from .drawing import DrawingRecordOut
from .external import ExternalResultOut
from .student import StudentBrief, StudentWithCase


class RunCreate(BaseModel):
    """검사를 시작할 때 받는 내용. 상담사는 토큰에서, 시작 시각은 서버가 정한다 (요청에서 받지 않는다)."""
    student_id: int
    assessment_id: str  # 예: "phq_a"
    mode: Literal["paper", "onscreen", "class"]  # A 종이 후 입력 · B 1:1 화면 · C 학급 (결정 5). 다른 값이면 422
    administered_on: date | None = None  # 종이 입력(paper)만: 학생이 종이에 답한 날 (4-2-b). 비우면 오늘. 오늘 이후 · 2000년 전이면 422

    @model_validator(mode="after")
    def date_only_for_paper(self) -> "RunCreate":
        """화면 실시는 시작 시각이 곧 실시 시각이라 실시일을 따로 받지 않는다 — 보내면 422 (화면 코드의 실수를 바로 드러내려고)."""
        if self.administered_on is not None and self.mode != "paper":
            raise ValueError("실시일은 종이 입력(paper)에서만 보냅니다.")
        return self


class RunOut(BaseModel):
    """검사 실시 한 건. 점수 · 위기 여부는 여기 없다 — 상담사용 결과 주소(2-4 ③)에서만 준다."""
    id: int
    student_id: int
    assessment_id: str
    mode: str
    started_at: datetime  # 한국 시간. 종이 입력은 학생이 답한 날 00:00 (실시일, 4-2-b) — 이력 · 추이 · '최근 검사'의 날짜 기준
    finished_at: datetime | None  # 비어 있으면 아직 제출 전. 종이 입력은 상담사가 입력(채점)한 시각


class FormOption(BaseModel):
    """보기 하나. value는 '몇 번 보기를 골랐나'를 나타내는 번호 — 학생 화면은 고른 번호를 그대로 돌려보낸다."""
    value: int
    label: str  # 예: "며칠 동안"


class FormFollowup(BaseModel):
    """덧붙여 적는 말의 물음 (F23-a): 이 값들 가운데 하나를 골랐으면 물음 아래에 한 줄을 적는다. P4 Screener의 '어떻게요?', '무엇인가요?'"""
    values: list[int]
    label: str


class FormItem(BaseModel):
    """문항 하나 — 번호와 글만. 위기 문항 표시(crisis_flag)는 일부러 없다."""
    no: int
    text: str
    options: list[FormOption] | None = None  # 이 문항만의 보기 (F23-a). 없으면 공통 보기(RunForm.options)를 쓴다
    followup: FormFollowup | None = None  # 덧붙여 적는 말의 물음 (F23-a). 종이(면담) 입력 화면이 쓴다


class FormAnswer(BaseModel):
    """이 실시에 이미 저장된 학생의 답 하나 — 새로고침 · 뒤로 가기 뒤에 이어서 열려고 (2-5 ②-b).
    학생이 고른 것 그대로만: 점수 · 고른 시각 · 바뀌기 전 답(history)은 담지 않는다."""
    no: int
    value: int | None  # 고른 보기 번호. 건너뛰었으면 비어 있다
    skipped: bool
    note: str | None  # 덧붙인 한 줄


class FormGate(BaseModel):
    """먼저 묻는 질문 (F23-e, P4 Screener): 문항보다 먼저 묻는다(화면 실시의 학생 화면과 종이 응답 입력 화면).
    공통 보기로 답하고, continue_values가 아니면 문항을 묻지 않고 제출한다."""
    text: str
    continue_values: list[int]
    value: int | None = None  # 이미 저장한 답. 처음 열면 비어 있다


class GateIn(BaseModel):
    """먼저 묻는 질문의 응답 (PUT /api/runs/{run_id}/gate). 공통 보기의 값 하나. 건너뛸 수 없다."""
    value: StrictInt


class RunForm(BaseModel):
    """학생 화면용 문항. 검사 이름 · 점수 구간 · 위기 규칙 · 상담사 안내는 일부러 담지 않는다."""
    run_id: int
    instruction: str  # 예: "지난 2주 동안, 다음과 같은 문제들로 인해 얼마나 자주 방해를 받았나요?"
    options: list[FormOption]  # 모든 문항이 같은 보기를 쓴다
    items: list[FormItem]
    answers: list[FormAnswer]  # 이미 저장한 답 (문항 번호순). 처음 열면 빈 목록
    gate: FormGate | None = None  # 먼저 묻는 질문 (F23-e). 그런 질문이 있는 검사에만 있다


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


# ── 상담사용 결과 (2-4 ③) ─────────────────────────────────

class AssessmentBrief(BaseModel):
    """결과에 함께 싣는 검사 정보."""
    id: str
    name: str  # 예: "PHQ-A"
    full_name: str | None
    version: str
    cutoff: int | None  # 절단점(개입 검토 기준) — 추이 그래프의 기준선 (4-3). 정의에 없으면 비어 있음
    scoring: Literal["sum", "category"] = "sum"  # 채점 방식 (F23-a): category면 총점 없이 위험 구분(band_label)만 있다
    source: str | None  # 출처 · 사용 조건 한 줄 (F18-b, 결정 88) — 결과 머리 아래 작은 글자


class PastChoiceOut(BaseModel):
    """바뀌기 전 답 하나 — 고른 보기 또는 건너뜀, 그때 시각 (종이의 '지운 흔적')."""
    value: int | None
    label: str | None
    skipped: bool
    at: datetime | None


class RunItemOut(BaseModel):
    """결과의 문항 한 줄."""
    no: int
    text: str
    crisis_item: bool  # 위기 문항인가 (예: PHQ-A 9번) — 상담사 화면에서만 보인다
    status: Literal["answered", "skipped", "unanswered"]  # 답함 · 건너뜀 · 아직 안 봄(제출 전)
    value: int | None
    label: str | None  # 예: "며칠 동안"
    score: int | None
    group: str | None  # 묶음 이름 (F19-b): 원판에서 한 문항 안의 여러 진술(CATS-2 9번 등). 같은 이름끼리 가장 높은 점수 하나만 총점에
    counted: bool  # 이 줄의 점수가 총점에 들어갔는가. 묶음에서는 한 줄만 참이고 나머지 줄의 점수는 화면에 괄호로 보인다
    risk: bool = False  # 위험 구분 채점(F23-a)에서 구분을 올리는 응답인가 (원판 양식의 음영 칸). 점수를 더하는 검사는 늘 거짓
    note: str | None  # 학생이 덧붙인 한 줄
    answered_at: datetime | None  # 지금 답을 고른 시각
    history: list[PastChoiceOut]  # 바뀌기 전 답들 (먼저 고른 것부터)


class RunGateOut(BaseModel):
    """결과의 먼저 묻는 질문 한 줄 (F23-e). 번호가 없고 문항 줄들 위에 놓인다."""
    text: str
    status: Literal["answered", "unanswered"]  # 답함, 아직 안 봄(제출 전)
    value: int | None
    label: str | None  # 예: "아니요"
    answered_at: datetime | None
    history: list[PastChoiceOut]  # 바뀌기 전 답들


class NextInterview(BaseModel):
    """위기 응답 뒤에 이어서 할 면담 검사 (F23-c, P4 Screener). 이 검사의 실시일 뒤에 그 학생에게 이미 채점까지 했으면 그 실시를 같이 준다."""
    assessment_id: str
    name: str
    run_id: int | None  # 이미 한 면담 가운데 가장 최근 것. 없으면 None(화면이 '검사 시작'을 보인다)
    band_label: str | None  # 그 면담의 위험 구분
    administered_on: date | None  # 그 면담의 실시일


class AlertOut(BaseModel):
    """이 검사에서 나온 위기 알림과 지금 상태. 알림은 지우지 않고, 답이 바뀌면 상태로 보여 준다."""
    id: int
    item_no: int | None
    source: str  # "assessment_item"(위기 응답) | "crisis_item_skipped"(위기 문항 건너뜀)
    level: Literal["crisis", "check"]  # crisis: 위기 응답이 그대로 / check: 확인 권장 — 건너뜀이거나 답이 바뀜
    answer_changed: bool  # 알림을 만든 뒤 그 문항의 답이 바뀌었는가
    detail: str  # 예: "PHQ-A 9번 문항 며칠 동안(1점)" — 알림을 만든 순간의 답
    created_at: datetime
    acknowledged_by: int | None  # 확인한 상담사 번호 (확인 처리 4-2)
    acknowledged_by_name: str | None  # 확인한 상담사 이름 — 화면에 '김서연 확인'
    acknowledged_at: datetime | None
    next_interview: NextInterview | None = None  # 이 알림 뒤에 이어서 할 면담 검사 (F23-c). 위기 응답이 그대로인 알림에만


class RunDetail(BaseModel):
    """상담사용 결과. 점수 · 구간 · 안내 · 위기 알림이 들어 있다 — 학생 화면용 문항(RunForm)과 달리 상담사에게만 간다."""
    id: int
    student: StudentWithCase  # 학생 코드 → 케이스 링크 (4-4)
    assessment: AssessmentBrief
    mode: str
    started_at: datetime
    finished_at: datetime | None  # 비어 있으면 아직 제출 전 — 지금까지의 응답만
    total_score: int | None  # 제출 전이거나 산출 불가면 비어 있음. 위험 구분 채점(F23-a)은 늘 비어 있다
    max_score: int | None  # 위험 구분 채점은 점수 범위가 없다
    total_prorated: bool  # 건너뛴 문항이 있어 비례 환산한 총점인가 — 화면에 '환산'이라고 꼭 표시
    band_label: str | None
    band_guidance: str | None  # 구간 안내 (상담사용, 예: "상담 개입 검토 (절단점 10 이상)")
    cutoff_note: str | None
    crisis_flag: bool  # 최종 답 기준 위기 여부 — 답이 바뀐 알림은 alerts에서 본다
    items: list[RunItemOut]
    gate: RunGateOut | None = None  # 먼저 묻는 질문과 그 응답 (F23-e). 그런 질문이 없는 검사와, 그 응답을 저장하기 전에 채점한 실시는 비어 있다
    stopped: bool = False  # 먼저 묻는 질문에서 마친 실시인가. 참이면 문항을 묻지 않았고 band_label은 구분이 아니라 그 응답을 적은 말이다
    alerts: list[AlertOut]


# ── 학생별 검사 이력 (2-5 ③-b) ──────────────────────────────

class RunSummary(BaseModel):
    """검사 이력의 한 줄 — 결과(RunDetail)의 요약. 문항별 응답 · 학생의 말은 담지 않는다 (결과 화면에서)."""
    id: int
    assessment: AssessmentBrief
    mode: str
    started_at: datetime
    finished_at: datetime | None  # 비어 있으면 아직 제출 전
    total_score: int | None  # 제출 전이거나 산출 불가면 비어 있음. 위험 구분 채점(F23-a)은 늘 비어 있다
    max_score: int | None  # 위험 구분 채점은 점수 범위가 없다
    total_prorated: bool  # 비례 환산한 총점인가 — 결과 화면과 같은 계산
    band_label: str | None
    crisis_flag: bool  # 최종 답 기준 위기 여부
    alert_level: Literal["crisis", "check"] | None  # 이 실시 알림들의 지금 상태 중 가장 무거운 것. 알림이 없으면 비어 있음
    alert_items: list[int]  # 알림이 있는 문항 번호 (예: [9])
    seen_count: int  # 답했거나 건너뛴 문항 수 — 제출 전이면 어디까지 했는지
    item_count: int


class StudentRuns(BaseModel):
    """학생별 검사 이력: 학생 기본 정보 + 실시 목록(최근에 시작한 것부터). 케이스 없는 학생의 화면도 이것 하나로 그린다.
    student.case_id: 가장 최근 케이스(종결 포함) — 있으면 학생 화면이 케이스 화면으로 보낸다 (4-5)."""
    student: StudentWithCase
    runs: list[RunSummary]
    external_results: list[ExternalResultOut]  # 밖에서 실시한 검사의 결과 (F10) — 같은 표에 실시일 순으로 섞어 보인다
    drawing_records: list[DrawingRecordOut]  # 그림검사 기록 (F18-d, 결정 90) — 같은 표에, 최근 실시일 먼저. 그림은 정보만
