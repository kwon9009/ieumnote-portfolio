"""실적 내보내기 스키마 (F9-b): 나이스 업로드 파일의 줄 · '올렸음' 표시, 상담관리대장(F9-b-②), 학생별 상담기록 · 상담 사실 확인서(F9-b-③), 문서 양식(F9-b-④)"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


class NeisRowOut(BaseModel):
    """화면의 나이스 줄 하나 — 파일의 열이 될 값과 상태(채울 까닭 · 올린 날). 학생 이름은 상담사 화면에만, 파일엔 없다"""
    key: str                      # "note:12" · "schedule:7" — '올렸음' 표시에 쓴다
    held_at: datetime
    who: str                      # 학생 본인 · 보호자 · 교사 · 프로그램 · 행정 업무
    student_label: str | None     # '2-1-07 강하루' 또는 일정 제목
    category: str | None
    group: str | None
    neis_type: str | None
    headcount: int | None
    school_year: int
    grade: int | None
    gender: str | None
    title: str | None             # '20261029_1' — 파일을 한 번 만들면 고정
    line: str | None              # 적은 한 줄 또는 자동 문장
    auto: bool
    minutes: int | None
    method: str
    uploaded_at: datetime | None
    issues: list[str]             # 비어 있으면 올릴 줄. 아니면 채울 까닭(상담구분 · 걸린 시간 · 중분류 · 상담인원 · 한 줄에 이름)
    case_id: int | None = None
    student_id: int | None = None
    note_id: int | None = None
    schedule_id: int | None = None


class NeisListOut(BaseModel):
    rows: list[NeisRowOut]
    ready: int                    # 파일에 들어갈 줄
    fill: int                     # 채울 줄
    uploaded: int                 # 이미 올린 줄(기간 보기에서)


class NeisFileIn(BaseModel):
    """값 셋(상담분류 · Wee설치여부 · 상담사소속)은 보내지 않는다 — 학교 설정 · 내 나이스 값에서 읽는다(F14-a, schemas/settings.py)"""
    start: date | None = None
    end: date | None = None
    pending: bool = True          # 아직 안 올린 줄만


class UploadedIn(BaseModel):
    keys: Annotated[list[str], Field(min_length=1, max_length=2000)]
    uploaded: bool = True         # False = 올림 취소


class UploadedOut(BaseModel):
    updated: int


# ── 상담관리대장 (F9-b-②) ──
class LedgerRowOut(BaseModel):
    no: int
    held_at: datetime
    minutes: int | None
    title: str | None             # NEIS 상담제목 — 나이스 파일을 만들기 전엔 null
    student_id: int
    case_id: int | None
    case_no: str | None
    seat: str                     # 그날의 학년-반 '2-1'
    student_name: str
    group: str | None
    neis_type: str | None
    opinion: str | None           # 상담의견 — 나이스 한 줄 또는 자동 문장
    plan: str | None              # 조치계획 — 다음 계획
    target: str                   # 학생 · 보호자 — 양식의 '더 보일 수 있는 칸'(F9-b-④)
    method: str                   # 대면 · 비대면(전화) · 비대면(온라인)


class LedgerOut(BaseModel):
    rows: list[LedgerRowOut]
    title: str                    # '2026년 10월 상담관리대장'
    ledger_until: date | None     # 마지막 '결재 올림'의 기간 끝


class LedgerFileIn(BaseModel):
    start: date
    end: date
    hide_names: bool = False      # 내담자 칸에 자리만 — 다른 사람에게 보여 줄 때


class LedgerSubmitIn(BaseModel):
    until: date | None            # null = 표시 지우기


class LedgerSubmitOut(BaseModel):
    ledger_until: date | None


# ── 학생별 상담기록 · 상담 사실 확인서 (F9-b-③) ──
class RecordStudent(BaseModel):
    id: int
    name: str
    display_code: str
    seat: str                     # '2-1' — 학교 이름은 F14 프로필 뒤
    school_year: int
    gender: str | None
    birth_date: date | None
    counselor_name: str | None    # 담당 상담사


class RecordCase(BaseModel):
    id: int
    case_no: str | None
    status: str
    opened_at: datetime
    closed_at: datetime | None
    summary: str | None
    formulation: dict | None      # 사례개념화 아홉 칸 (결정 65)


class RecordNote(BaseModel):
    """회기 하나 — 가이드 [서식 4]의 칸으로 찍는다"""
    id: int
    case_id: int | None
    session_no: int | None        # 학생 회기만(접수 전 기록 제외), 케이스마다 1부터
    held_at: datetime
    minutes: int | None
    kind: str
    target: str                   # 서식 4 상담대상: 본인 · 보호자 · 담임교사 · 기타
    method: str                   # 서식 4 상담방법: 대면 · 비대면(전화) · 비대면(온라인)
    group: str | None             # 나이스 중분류
    neis_type: str | None         # 나이스 상담구분 — 서식 4 '상담영역' 자리에 그대로 적는다(매핑하지 않음)
    topic: str | None             # 상담주제: 나이스 한 줄 또는 자동 문장
    content: str                  # 상담내용(상세 일지)
    next_plan: str | None         # 향후계획
    pre_intake: bool
    author: str | None            # 작성자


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
    counts: dict[str, int]        # student · guardian · teacher 회기 수
    types: list[str]              # 학생 회기의 상담구분(중복 없이, 처음 나온 순서) — 주요상담내용의 기본 글
    start: date
    end: date


# ── 문서 양식 (F9-b-④, 결정 77) — services/forms.py의 spec 모양. 길이 · 빈칸은 여기서, 문서에 맞는지는 check_spec이 본다 ──
FieldLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class FormFieldIn(BaseModel):
    source: Annotated[str, StringConstraints(max_length=30)] | None = None   # 자료 키 — null이면 직접 적는 빈 칸
    label: FieldLabel
    show: bool = True
    over: Short | None = None     # 대장의 윗줄 묶음 이름(내담자 · 상담주제)


class FormGroupIn(BaseModel):
    key: Annotated[str, StringConstraints(max_length=30)]
    label: Short | None = None    # 묶음 제목 — 확인서의 '1. 인적 사항'
    fields: list[FormFieldIn] = Field(max_length=24)


class FormSpecIn(BaseModel):
    title: Short
    groups: list[FormGroupIn] = Field(max_length=4)
    texts: dict[str, Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]] = {}


class FormSourceOut(BaseModel):
    """편집 화면의 자료 항목"""
    label: str                    # 공식 양식의 이름
    group: str
    wide: bool


class FormOut(BaseModel):
    kind: str
    spec: FormSpecIn
    is_default: bool              # 고친 줄이 없다 = 공식 양식 그대로
    basis: str                    # 공식 근거
    updated_at: datetime | None
    updated_by: str | None        # 마지막으로 고친 상담사 이름
    sources: dict[str, FormSourceOut]
    text_labels: dict[str, str]


# ── 검사 결과 파일 · 실적 집계 (F9-c, 결정 81) ──
class ResultRowOut(BaseModel):
    no: int
    run_id: int
    administered_on: date
    student_id: int
    seat: str                     # '2-1-07'
    student_name: str
    assessment_name: str
    mode: str                     # 종이 · 화면 · 학급
    total_score: int | None
    prorated: bool
    band_label: str | None
    crisis: bool


class ResultsOut(BaseModel):
    rows: list[ResultRowOut]
    title: str                    # '2026년 10월 검사 결과'
    unfinished: int               # 아직 답하는 중인 실시 — 파일엔 없다


class ResultsFileIn(BaseModel):
    start: date
    end: date
    hide_names: bool = False


class SummaryLineOut(BaseModel):
    category: str | None          # 셋 다 None이면 분류 없는 줄, '합계'면 합계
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
    student_sessions: int         # 학생 회기(일지) 수
    guardian_sessions: int        # 보호자 상담 수
    students: int                 # 일지가 있는 학생 수
    uploaded: int                 # 나이스에 올린 줄
    fill: int                     # 채울 줄
    assessments: list[SummaryAssessmentOut]
    external: int                 # 외부 검사 결과 수
    drawings: int                 # 그림검사 기록 수 (F18-d)


class SummaryFileIn(BaseModel):
    start: date
    end: date
