"""학생 관련 주소가 밖으로 내보내는 데이터 스키마 정의"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from ..services.roster import check_birth_date, check_consent_date, check_phone

# 연락처 묶음 (F9-a2-②, 결정 54) — 학생 연락처 · 보호자(여러 명) · 연계기관 이력. 전부 암호 칸(models.Student). 상담확인서 · 의뢰서 · 위기 명단 · 정행특 대장(F9-b)의 재료
AgencyKind = Literal["wee_center", "mental_health", "youth_center", "hospital", "protection", "other"]  # Wee센터 · 정신건강복지센터 · 청소년상담복지센터 · 병원 · 경찰 · 아동보호 · 기타
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
MAX_GUARDIANS = 5
MAX_AGENCIES = 20


class Guardian(BaseModel):
    """보호자 한 명: 관계는 꼭(어머니 · 아버지 · 조모 … 자유 글), 이름 · 연락처는 선택."""
    relation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    name: Short | None = None
    phone: Phone | None = None

    @field_validator("phone")
    @classmethod
    def phone_looks_like_a_number(cls, value: str | None) -> str | None:
        return check_phone(value)


class Agency(BaseModel):
    """연계기관 이력 한 건: 종류 · 기관명은 꼭, 담당자 · 연락처 · 의뢰일 · 메모는 선택."""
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
    """학생 목록에 함께 싣는 '가장 최근 케이스' 요약"""
    id: int
    status: str     # open | monitoring | closed
    risk_level: str  # crisis | elevated | watch | none
    opened_at: datetime

class LatestRunOut(BaseModel):
    """학생 표의 '최근 검사' 칸 — 실시일이 가장 늦은 검사. 실시 중이면 점수가 비어 있다."""
    id: int
    assessment_name: str  # 예: "PHQ-A"
    total_score: int | None
    max_score: int | None  # 정의가 불완전한 검사(등록기 초안)면 비어 있을 수 있다
    band_label: str | None
    started_at: datetime
    finished_at: datetime | None


class StudentListItem(BaseModel):
    """학생 목록 · 홈 담당 학생 표의 한 줄 (services/student_rows). 케이스가 한 번도 없던 학생은 latest_case가 null."""
    id: int
    display_code: str  # '2-1-07' 학년-반-번호 — 저장하지 않고 자리에서 계산 (4-9)
    name: str
    grade: int
    concern_group: Literal["general", "priority"] | None  # 정서행동특성검사 관심군 (4-9-d) — 표의 작은 뱃지
    suicide_risk: bool
    consent_at: date | None  # 상담 동의일 (P5-6) — null = 확인 전
    under_14: bool  # 생년월일 기준 오늘 만 14세 미만 — 보호자 동의만 (모르면 false)
    latest_case: CaseSummary | None  # 케이스가 한 번도 없던 학생은 null
    latest_run: LatestRunOut | None  # 최근 검사 (4-4: 학생 목록도 홈과 같은 칸)
    last_note_at: datetime | None  # 가장 최근 상담일지의 상담 일시 (케이스 전체에서)
    next_schedule_at: datetime | None  # 앞으로 잡힌 가장 가까운 일정

class StudentBrief(BaseModel):
    """다른 모양 안에 함께 싣는 학생 기본 정보 (케이스 상세 등). 화면은 늘 '2-1-07 강하루' 한 묶음으로 보인다 (format.studentLabel)."""
    id: int
    display_code: str
    name: str
    grade: int
    concern_group: Literal["general", "priority"] | None  # 학생정서·행동특성검사 관심군 (4-9-d) — 케이스 위험도와 출처가 다른 별도 칸
    suicide_risk: bool
    consent_at: date | None  # 상담 동의일 (P5-6, 결정 22) — null = 확인 전, 머리의 '상담 동의 확인 전' 태그
    under_14: bool  # 생년월일 기준 오늘 만 14세 미만 — 보호자(법정대리인) 동의만 받을 수 있다(법 제22조의2); 생년월일을 모르면 false. 태그가 '보호자 동의 확인 전'이 된다


class StudentWithCase(StudentBrief):
    """결과 화면 머리의 학생: 가장 최근 케이스 번호를 같이 — 학생 코드를 누르면 케이스로 (없으면 학생 화면으로) (4-4)."""
    case_id: int | None


class StudentDetail(StudentBrief):
    """등록 · 고치기 응답 (4-9-b): 기본 정보 + 자리 칸 + 담당 상담사 이름(없으면 null)."""
    school_year: int
    class_no: int
    number: int
    birth_date: date | None
    consent_by: Literal["student", "guardian"] | None  # 동의자 (P5-6) — 학생 본인 · 보호자(법정대리인). 동의일(consent_at)과 함께 있거나 함께 비어 있다
    counselor_name: str | None  # 담당 상담사 이름. null = 담당 없음 — 첫 행동(접수 · 검사 · 일정) 때 담당이 된다 (결정 17)
    is_mine: bool  # 내 학생인가 — 화면은 이름이 아니라 이것으로 판단한다(동명이인 상담사)
    phone: str | None = None  # 연락처 묶음 (F9-a2-②): 학생 연락처
    guardians: list[Guardian] = []  # 보호자 여러 명 — 비어 있으면 빈 목록
    agencies: list[Agency] = []  # 연계기관 이력
    gender: Literal["M", "F"] | None = None  # 성별 (결정 65)
    memo: str | None = None  # 학생 메모
    recording_consent_at: date | None = None  # 보호자 녹음 동의일 (F12, 가이드 p.18) — null = 확인 전, 축어록 음성을 올릴 수 없다
    recording_consent_note: str | None = None  # 녹음 동의의 목적 · 활용 범위 · 보관 기간 한 줄


class RosterItem(BaseModel):
    """전교생 찾기의 한 줄 (4-9-b): 누구인지 · 자리 · 담당만 — 접수 · 검사 · 일정을 잡으려고 찾는 자리.
    열람 기록 없이 모든 상담사에게 가는 명단이라 관심군 · 자살위험 · 상담 동의 · 나이는 싣지 않는다 (F4-1) — 그런 칸은 학생 한 명 주소(내 학생 · 담당 없는 학생)와 담당 없는 학생 목록(F4-2-b)으로만, 둘 다 열람 기록이 남는다."""
    id: int
    display_code: str
    name: str
    grade: int
    class_no: int  # 학년 · 반으로 거를 때 (F4 학년 칩)
    counselor_name: str | None  # 담당 상담사 이름. null = 담당 없음 — 첫 행동 때 담당이 된다 (결정 17). 남의 이름이면 그 학생의 주소는 전부 404
    is_mine: bool


class UnassignedItem(BaseModel):
    """담당 없는 학생 한 줄 (F4-2-b): 누구인지 · 자리 + 정서행동특성검사 관심군 — 학생 목록의 '담당 없음'이 관심군을 앞에, 뱃지와 함께 보인다.
    아무도 맡지 않은 학생은 어느 상담사나 열 수 있어(결정 17) 관심군도 싣되, 열람 기록이 남는 이 주소로만 (명단 RosterItem엔 싣지 않는다, F4-1)."""
    id: int
    display_code: str
    name: str
    grade: int
    class_no: int
    concern_group: Literal["general", "priority"] | None
    suicide_risk: bool


class UnassignedCounts(BaseModel):
    """담당 없는 학생 수 (F4-2-b) — 학생 목록의 '담당 없음' 칩(F4-3에선 홈의 한 줄도). 누구인지는 싣지 않는다."""
    total: int
    concern: int  # 관심군 — 일반관리군 · 우선관리군 · 자살위험
    urgent: int  # 우선관리군 또는 자살위험('학생 정보'에서 자살위험은 우선관리군 + 자살위험으로 저장된다)
    suicide: int  # 자살위험


class StudentCreate(BaseModel):
    """학생 한 명 등록 (4-9-b). 학년도를 비우면 올해 학년도. 생년월일은 선택 — 만 14세 판정 · 진급 때 같은 학생 잇기에만 쓴다 (결정 10)."""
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

    @field_validator("birth_date")
    @classmethod
    def birth_date_in_range(cls, value: date | None) -> date | None:
        return check_birth_date(value)


class StudentUpdate(BaseModel):
    """학생 고치기 (4-9-b · d · P5-6): 보낸 칸만 바뀐다 — 이름 오타 · 반 이동 · 생년월일 · 관심군 · 상담 동의. birth_date · concern_group에 null을 보내면 비운다. consent_at · consent_by는 둘 다 null일 때만 비운다 — 하나만 null이면 422(둘은 함께 움직인다)."""
    name: str | None = Field(default=None, min_length=1, max_length=30)
    school_year: int | None = Field(default=None, ge=2000, le=2100)
    grade: int | None = Field(default=None, ge=1, le=6)
    class_no: int | None = Field(default=None, ge=1, le=50)
    number: int | None = Field(default=None, ge=1, le=99)
    birth_date: date | None = None
    concern_group: Literal["general", "priority"] | None = None  # 정서행동특성검사 관심군 — null = 해당 없음 (4-9-d)
    suicide_risk: bool | None = None
    consent_at: date | None = None  # 상담 동의일 (P5-6) — 동의자와 함께 보낸다, 둘 다 null이면 '확인 전'으로
    consent_by: Literal["student", "guardian"] | None = None  # 동의자 — 만 14세 미만은 guardian 만 (고치기 주소가 생년월일로 본다)
    # 연락처 묶음 (F9-a2-②): 보낸 목록이 그대로 저장된다(빈 목록 · null = 비우기, 안 보내면 그대로). 학생 연락처는 ""로 비운다
    phone: Phone | None = None
    guardians: list[Guardian] | None = Field(default=None, max_length=MAX_GUARDIANS)
    agencies: list[Agency] | None = Field(default=None, max_length=MAX_AGENCIES)
    gender: Literal["M", "F"] | None = None  # 성별 — null은 비우기 (결정 65)
    memo: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None  # ""는 비우기
    recording_consent_at: date | None = None  # 보호자 녹음 동의일 (F12) — null은 '확인 전'으로 비우기
    recording_consent_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None  # ""는 비우기

    @field_validator("phone")
    @classmethod
    def phone_looks_like_a_number(cls, value: str | None) -> str | None:
        return check_phone(value) if value else value  # ""는 비우기로 통과

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("이름을 적어 주세요.")
        return value

    @field_validator("birth_date")
    @classmethod
    def birth_date_in_range(cls, value: date | None) -> date | None:
        return check_birth_date(value)

    @field_validator("consent_at", "recording_consent_at")
    @classmethod
    def consent_date_in_range(cls, value: date | None) -> date | None:
        return check_consent_date(value)


class CsvConflict(BaseModel):
    """CSV의 한 줄이 이미 있는 자리인데 이름이 다르다 — 쓰지 않고 알려 준다. 상담사가 어느 쪽이 맞는지 보고 고친다."""
    line: int
    display_code: str
    name: str
    existing_name: str


class CsvResult(BaseModel):
    """CSV 일괄 등록 결과 (4-9-b): 추가 N · 건너뜀 N(같은 자리 · 같은 이름) · 겹침 목록. dry_run이면 세어 본 것뿐."""
    school_year: int  # 화면에서 고른 학년도(안 고르면 올해) — 학년도 칸을 비운 줄에 적용됐다. 화면이 "2026학년도"를 말할 수 있게 (결정 61)
    added: int
    skipped: int
    conflicts: list[CsvConflict]
