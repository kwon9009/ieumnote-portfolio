from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from ..services.roster import check_birth_date, check_consent_date, check_ended_on, check_phone

# Wee센터, 정신건강복지센터, 청소년상담복지센터, 병원, 경찰, 아동보호, 기타
AgencyKind = Literal["wee_center", "mental_health", "youth_center", "hospital", "protection", "other"]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
MAX_GUARDIANS = 5
# 재학, 전출, 휴학, 면제, 유예, 제적, 자퇴, 퇴학, 졸업(models.ENROLLMENT_STATUSES)
StudentStatus = Literal[
    "enrolled", "transferred", "on_leave", "exempted", "deferred", "removed", "withdrawn", "expelled", "graduated"
]
MAX_AGENCIES = 20


class Guardian(BaseModel):
    relation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    name: Short | None = None
    phone: Phone | None = None

    @field_validator("phone")
    @classmethod
    def phone_looks_like_a_number(cls, value: str | None) -> str | None:
        return check_phone(value)


class Agency(BaseModel):
    kind: AgencyKind
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    contact: Short | None = None
    phone: Phone | None = None
    referred_on: date | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None

    @field_validator("phone")
    @classmethod
    def phone_looks_like_a_number(cls, value: str | None) -> str | None:
        return check_phone(value)


class CaseSummary(BaseModel):
    """가장 최근 케이스."""

    id: int
    status: str  # open | monitoring | closed
    risk_level: str  # crisis | elevated | watch | none
    opened_at: datetime


class LatestRunOut(BaseModel):
    """가장 최근 검사. 실시 중이면 점수가 비어 있다."""

    id: int
    assessment_name: str
    total_score: int | None
    max_score: int | None  # 정의가 완성되지 않은 검사면 null
    band_label: str | None
    started_at: datetime
    finished_at: datetime | None


class EnrollmentLine(BaseModel):
    """학적 이력 한 줄(학년도마다 하나)."""

    school_year: int
    display_code: str  # 예: 1-3-04
    status: StudentStatus
    ended_on: date | None  # 전출일, 졸업일


class StudentListItem(BaseModel):
    """학생 목록과 홈의 담당 학생 표에 쓰는 한 줄."""

    id: int
    display_code: str  # 학년-반-번호. 예: 2-1-07
    name: str
    grade: int
    school_year: int
    gender: Literal["M", "F"] | None
    concern_group: Literal["general", "priority"] | None  # 정서행동특성검사 관심군
    suicide_risk: bool
    consent_at: date | None  # null이면 확인 전
    under_14: bool  # 만 14세 미만이면 보호자의 동의가 필요하다
    status: StudentStatus
    latest_case: CaseSummary | None
    latest_run: LatestRunOut | None
    last_note_at: datetime | None
    next_schedule_at: datetime | None
    enrollments: list[EnrollmentLine] = []


class StudentBrief(BaseModel):
    """다른 응답에 함께 싣는 학생 정보."""

    id: int
    display_code: str
    name: str
    grade: int
    concern_group: Literal["general", "priority"] | None
    suicide_risk: bool
    consent_at: date | None
    under_14: bool
    status: StudentStatus


class StudentWithCase(StudentBrief):
    """학생을 누르면 가장 최근 케이스로 이동한다."""

    case_id: int | None


class StudentDetail(StudentBrief):
    school_year: int
    class_no: int
    number: int
    birth_date: date | None
    consent_by: Literal["student", "guardian"] | None
    counselor_name: str | None  # null이면 담당 없음
    is_mine: bool  # 이름이 같은 상담사가 있을 수 있어 이름으로 판단하지 않는다
    phone: str | None = None
    guardians: list[Guardian] = []
    agencies: list[Agency] = []
    gender: Literal["M", "F"] | None = None
    memo: str | None = None
    recording_consent_at: date | None = None  # 보호자 녹음 동의일. null이면 음성을 올릴 수 없다
    recording_consent_note: str | None = None  # 녹음 동의의 목적과 보관 기간
    ended_on: date | None = None  # 전출일, 졸업일
    enrollments: list[EnrollmentLine] = []


class RosterItem(BaseModel):
    """명단 한 줄. 열람 기록을 남기지 않으므로 이름과 자리, 담당만 넣는다."""

    id: int
    display_code: str
    name: str
    grade: int
    class_no: int
    counselor_name: str | None
    is_mine: bool
    status: StudentStatus


class IntakeFields(BaseModel):
    """등록과 수정에서 함께 받는 칸. 보낸 칸만 바뀐다."""

    concern_group: Literal["general", "priority"] | None = None  # null이면 해당 없음
    suicide_risk: bool | None = None
    consent_at: date | None = None  # 동의자(consent_by)와 함께 보낸다
    consent_by: Literal["student", "guardian"] | None = None  # 만 14세 미만은 guardian만
    # 보낸 목록으로 바꾼다. 빈 목록이나 null이면 비운다
    phone: Phone | None = None
    guardians: list[Guardian] | None = Field(default=None, max_length=MAX_GUARDIANS)
    agencies: list[Agency] | None = Field(default=None, max_length=MAX_AGENCIES)
    gender: Literal["M", "F"] | None = None
    memo: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    recording_consent_at: date | None = None
    recording_consent_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None

    @field_validator("phone")
    @classmethod
    def phone_looks_like_a_number(cls, value: str | None) -> str | None:
        return check_phone(value) if value else value

    @field_validator("birth_date", check_fields=False)
    @classmethod
    def birth_date_in_range(cls, value: date | None) -> date | None:
        return check_birth_date(value)

    @field_validator("consent_at", "recording_consent_at")
    @classmethod
    def consent_date_in_range(cls, value: date | None) -> date | None:
        return check_consent_date(value)


class StudentCreate(IntakeFields):
    """이름과 자리만 필수다. 학년도를 비우면 올해로 등록한다."""

    name: str = Field(min_length=1, max_length=30)
    school_year: int | None = Field(default=None, ge=2000, le=2100)
    grade: int = Field(ge=1, le=6)
    class_no: int = Field(ge=1, le=50)
    number: int = Field(ge=1, le=99)
    birth_date: date | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("이름을 적어 주세요.")
        return value


class StudentUpdate(IntakeFields):
    """보낸 칸만 바뀐다."""

    name: str | None = Field(default=None, min_length=1, max_length=30)
    school_year: int | None = Field(default=None, ge=2000, le=2100)
    grade: int | None = Field(default=None, ge=1, le=6)
    class_no: int | None = Field(default=None, ge=1, le=50)
    number: int | None = Field(default=None, ge=1, le=99)
    birth_date: date | None = None
    # 지금 학년도의 학적. 재학으로 바꾸면 끝난 날을 비운다
    status: StudentStatus | None = None
    ended_on: date | None = None

    @field_validator("ended_on")
    @classmethod
    def ended_on_in_range(cls, value: date | None) -> date | None:
        return check_ended_on(value)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("이름을 적어 주세요.")
        return value


class CsvConflict(BaseModel):
    """등록하지 못한 줄. kind는 이유다.

    - seat: 그 자리에 이름이 다른 학생이 있다.
    - previous_name: 지난해 자리의 학생과 이름이 다르다.
    - moved: 지난해 자리의 학생이 이미 다른 자리로 옮겼다.
    - occupied: 새 자리에 같은 이름의 학생이 이미 등록돼 있다.
    """

    line: int
    display_code: str
    name: str
    existing_name: str | None
    kind: Literal["seat", "previous_name", "moved", "occupied"] = "seat"
    previous_code: str | None = None


class CsvCandidate(BaseModel):
    """확인할 줄의 후보(이름이 같은 지난해 학생)."""

    id: int
    name: str
    display_code: str  # 지난해의 자리
    status: StudentStatus
    leaving: bool  # 새 명단에 없어 졸업으로 바뀔 학생인지


class CsvPending(BaseModel):
    """같은 학생인지 상담사가 골라야 하는 줄."""

    line: int
    name: str
    display_code: str  # 새 자리
    candidates: list[CsvCandidate]


class CsvGraduating(BaseModel):
    """새 명단에 없는 지난해 최고 학년 학생의 수."""

    school_year: int
    grade: int
    count: int


class CsvResult(BaseModel):
    """CSV 일괄 등록 결과. dry_run이면 세어 본 값이다."""

    school_years: list[int]  # 등록되는 학년도
    added: int
    skipped: int
    conflicts: list[CsvConflict]
    linked: int  # 지난해 학생을 새 자리로 옮긴 수
    to_confirm: list[CsvPending]  # dry_run에서만 채운다
    graduating: CsvGraduating | None
    graduated: int  # 졸업으로 적은 학생 수
