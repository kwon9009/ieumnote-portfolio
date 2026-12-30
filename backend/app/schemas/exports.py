from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


class NeisRowOut(BaseModel):
    key: str  # 예: "note:12", "schedule:7"
    held_at: datetime
    who: str
    student_label: str | None
    category: str | None
    group: str | None
    neis_type: str | None
    headcount: int | None
    school_year: int
    grade: int | None
    gender: str | None
    title: str | None  # 예: 20261029_1
    line: str | None
    auto: bool
    minutes: int | None
    method: str
    uploaded_at: datetime | None
    issues: list[str]  # 나이스에 올릴 수 없는 이유. 비어 있으면 올릴 수 있다
    case_id: int | None = None
    student_id: int | None = None
    note_id: int | None = None
    schedule_id: int | None = None


class NeisListOut(BaseModel):
    rows: list[NeisRowOut]
    ready: int  # 올릴 수 있는 줄
    fill: int  # 채워야 하는 줄
    uploaded: int  # 이미 올린 줄


class NeisFileIn(BaseModel):
    start: date | None = None
    end: date | None = None
    pending: bool = True  # 아직 올리지 않은 줄만


class UploadedIn(BaseModel):
    keys: Annotated[list[str], Field(min_length=1, max_length=2000)]
    uploaded: bool = True  # False면 표시를 취소한다


class UploadedOut(BaseModel):
    updated: int


class LedgerRowOut(BaseModel):
    no: int
    held_at: datetime
    minutes: int | None
    title: str | None
    student_id: int
    case_id: int | None
    case_no: str | None
    seat: str  # 예: 2-1
    student_name: str
    group: str | None
    neis_type: str | None
    opinion: str | None
    plan: str | None
    target: str
    method: str


class LedgerOut(BaseModel):
    rows: list[LedgerRowOut]
    title: str
    ledger_until: date | None  # 마지막으로 결재를 올린 날짜


class LedgerFileIn(BaseModel):
    start: date
    end: date
    hide_names: bool = False  # 이름 대신 자리만 적는다


class LedgerSubmitIn(BaseModel):
    until: date | None  # null이면 표시를 지운다


class LedgerSubmitOut(BaseModel):
    ledger_until: date | None


class RecordStudent(BaseModel):
    id: int
    name: str
    display_code: str
    seat: str
    school_year: int
    gender: str | None
    birth_date: date | None
    counselor_name: str | None  # 담당 상담사


class RecordCase(BaseModel):
    id: int
    case_no: str | None
    status: str
    opened_at: datetime
    closed_at: datetime | None
    summary: str | None
    formulation: dict | None


class RecordNote(BaseModel):
    """상담 한 건. 가이드 서식 4의 칸을 따른다."""
    id: int
    case_id: int | None
    session_no: int | None  # 케이스마다 학생과 한 상담만 1부터 센다
    held_at: datetime
    minutes: int | None
    kind: str
    target: str  # 본인, 보호자, 담임교사, 기타
    method: str  # 대면, 비대면(전화), 비대면(온라인)
    group: str | None
    neis_type: str | None
    topic: str | None
    content: str
    next_plan: str | None
    pre_intake: bool
    author: str | None


class RecordOut(BaseModel):
    student: RecordStudent
    cases: list[RecordCase]
    notes: list[RecordNote]
    start: date | None
    end: date | None


class CertificateSession(BaseModel):
    held_at: datetime
    minutes: int | None
    kind: str
    target: str
    neis_type: str | None


class CertificateOut(BaseModel):
    student: RecordStudent
    sessions: list[CertificateSession]
    counts: dict[str, int]  # student, guardian, teacher 횟수
    types: list[str]
    start: date
    end: date


# 문서에 맞는지는 services/forms.check_spec에서 확인한다
FieldLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class FormFieldIn(BaseModel):
    source: Annotated[str, StringConstraints(max_length=30)] | None = None  # null이면 직접 적는 빈 칸
    label: FieldLabel
    show: bool = True
    over: Short | None = None  # 대장의 윗줄 제목


class FormGroupIn(BaseModel):
    key: Annotated[str, StringConstraints(max_length=30)]
    label: Short | None = None
    fields: list[FormFieldIn] = Field(max_length=24)


class FormSpecIn(BaseModel):
    title: Short
    groups: list[FormGroupIn] = Field(max_length=4)
    texts: dict[str, Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]] = {}


class FormSourceOut(BaseModel):
    label: str  # 공식 서식의 이름
    group: str
    wide: bool


class FormOut(BaseModel):
    kind: str
    spec: FormSpecIn
    is_default: bool  # 고친 적이 없는 양식
    basis: str  # 근거가 되는 서식
    updated_at: datetime | None
    updated_by: str | None
    sources: dict[str, FormSourceOut]
    text_labels: dict[str, str]


class ResultRowOut(BaseModel):
    no: int
    run_id: int
    administered_on: date
    student_id: int
    seat: str  # 예: 2-1-07
    student_name: str
    assessment_name: str
    mode: str  # 종이, 화면, 학급
    total_score: int | None
    prorated: bool
    band_label: str | None
    crisis: bool


class ResultsOut(BaseModel):
    rows: list[ResultRowOut]
    title: str
    unfinished: int  # 아직 답하는 중인 실시. 파일에는 넣지 않는다


class ResultsFileIn(BaseModel):
    start: date
    end: date
    hide_names: bool = False


class SummaryLineOut(BaseModel):
    category: str | None  # 셋 다 null이면 분류 없음, '합계'면 합계
    group: str | None
    neis_type: str | None
    count: int
    headcount: int
    minutes: int


class SummaryAssessmentOut(BaseModel):
    name: str
    count: int
    crisis: int


class SummaryOut(BaseModel):
    title: str
    lines: list[SummaryLineOut]
    total: SummaryLineOut
    student_sessions: int  # 학생 상담 수
    guardian_sessions: int  # 보호자 상담 수
    students: int  # 상담일지가 있는 학생 수
    uploaded: int
    fill: int
    assessments: list[SummaryAssessmentOut]
    external: int
    drawings: int


class SummaryFileIn(BaseModel):
    start: date
    end: date
