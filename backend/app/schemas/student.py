"""학생 관련 주소가 밖으로 내보내는 데이터 스키마 정의"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from ..services.roster import check_birth_date, check_consent_date, check_ended_on, check_phone

# 연락처 묶음 (F9-a2-②, 결정 54) — 학생 연락처 · 보호자(여러 명) · 연계기관 이력. 전부 암호 칸(models.Student). 상담확인서 · 의뢰서 · 위기 명단 · 정행특 대장(F9-b)의 재료
AgencyKind = Literal["wee_center", "mental_health", "youth_center", "hospital", "protection", "other"]  # Wee센터 · 정신건강복지센터 · 청소년상담복지센터 · 병원 · 경찰 · 아동보호 · 기타
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
MAX_GUARDIANS = 5
# 학적 상태 (F25-m, 결정 153): 재학, 전출, 휴학, 면제, 유예, 제적, 자퇴, 퇴학, 졸업(models.ENROLLMENT_STATUSES, 지침 별표 7의 용어). 값은 학적 이력의 지금 학년도 줄에 있다(models.Student.status). 재학이 아니면 화면이 '지난 학생'으로 다룬다
StudentStatus = Literal["enrolled", "transferred", "on_leave", "exempted", "deferred", "removed", "withdrawn", "expelled", "graduated"]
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


class EnrollmentLine(BaseModel):
    """학적 이력의 한 줄 (F25-o, 결정 155): 그 학년도의 자리와 학적. 학생 한 명에 학년도마다 한 줄이다(models.StudentEnrollment)."""
    school_year: int
    display_code: str  # 그해의 자리 '1-3-04'
    status: StudentStatus  # 그해의 학적. 진급한 학생의 지난 줄은 재학으로 남는다
    ended_on: date | None  # 전출일, 졸업일처럼 그 줄에 적은 날


class StudentListItem(BaseModel):
    """학생 목록 · 홈 담당 학생 표의 한 줄 (services/student_rows). 케이스가 한 번도 없던 학생은 latest_case가 null."""
    id: int
    display_code: str  # '2-1-07' 학년-반-번호 — 저장하지 않고 자리에서 계산 (4-9)
    name: str
    grade: int
    school_year: int  # 학년도 — 표의 '학년도' 칸 (F18-g)
    gender: Literal["M", "F"] | None  # 성별 — 표의 '성별' 칸 (F18-g)
    concern_group: Literal["general", "priority"] | None  # 정서행동특성검사 관심군 (4-9-d) — 표의 '정서행동특성검사' 칸
    suicide_risk: bool  # 같은 검사의 자살위험 — 표의 '자살위험' 칸
    consent_at: date | None  # 상담 동의일 (P5-6) — null = 확인 전
    under_14: bool  # 생년월일 기준 오늘 만 14세 미만 — 보호자 동의만 (모르면 false)
    status: StudentStatus  # 학적 상태 (F25-m): 재학이 아니면 지난 학생. 목록의 탭과 이름 뒤의 글자가 쓴다
    latest_case: CaseSummary | None  # 케이스가 한 번도 없던 학생은 null
    latest_run: LatestRunOut | None  # 최근 검사 (4-4: 학생 목록도 홈과 같은 칸)
    last_note_at: datetime | None  # 가장 최근 상담일지의 상담 일시 (케이스 전체에서)
    next_schedule_at: datetime | None  # 앞으로 잡힌 가장 가까운 일정
    enrollments: list[EnrollmentLine] = []  # 학적 이력, 늦은 학년도부터 (F25-o): 학생 목록이 '학년도 고르기'에 쓴다(그해에 다닌 학생을 그해의 자리로). 홈의 표에는 싣지 않는다(빈 목록)

class StudentBrief(BaseModel):
    """다른 모양 안에 함께 싣는 학생 기본 정보 (케이스 상세 등). 화면은 늘 '강하루 2-1-07' 한 묶음으로 보인다 (format.studentLabel)."""
    id: int
    display_code: str
    name: str
    grade: int
    concern_group: Literal["general", "priority"] | None  # 학생정서·행동특성검사 관심군 (4-9-d) — 케이스 위험도와 출처가 다른 별도 칸
    suicide_risk: bool
    consent_at: date | None  # 상담 동의일 (P5-6, 결정 22) — null = 확인 전, 머리의 '상담 동의 확인 전' 태그
    under_14: bool  # 생년월일 기준 오늘 만 14세 미만 — 보호자(법정대리인) 동의만 받을 수 있다(법 제22조의2); 생년월일을 모르면 false. 태그가 '보호자 동의 확인 전'이 된다
    status: StudentStatus  # 학적 상태 (F25-m): 재학이 아니면 머리의 이름 옆에 '전출' 같은 글자가 붙는다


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
    counselor_name: str | None  # 담당 상담사 이름. null = 담당 없음(명단에만 있는 학생) — 등록하거나 첫 행동(접수 · 검사 · 일정)을 하면 담당이 된다 (결정 17 · 93)
    is_mine: bool  # 내 학생인가 — 화면은 이름이 아니라 이것으로 판단한다(동명이인 상담사)
    phone: str | None = None  # 연락처 묶음 (F9-a2-②): 학생 연락처
    guardians: list[Guardian] = []  # 보호자 여러 명 — 비어 있으면 빈 목록
    agencies: list[Agency] = []  # 연계기관 이력
    gender: Literal["M", "F"] | None = None  # 성별 (결정 65)
    memo: str | None = None  # 학생 메모
    recording_consent_at: date | None = None  # 보호자 녹음 동의일 (F12, 가이드 p.18) — null = 확인 전, 축어록 음성을 올릴 수 없다
    recording_consent_note: str | None = None  # 녹음 동의의 목적 · 활용 범위 · 보관 기간 한 줄
    ended_on: date | None = None  # 전출일, 졸업일처럼 학적이 바뀐 날 (F25-m). 재학이면 늘 비어 있고, 날짜를 모르면 비워 둘 수 있다
    enrollments: list[EnrollmentLine] = []  # 학적 이력, 늦은 학년도부터 (F25-o): 학생 정보 창이 두 줄 이상일 때 보여 주고, 잘못 생긴 줄을 지운다


class RosterItem(BaseModel):
    """전교생 명단의 한 줄 (4-9-b): 누구인지 · 자리 · 담당만 — 학급 실시의 반 명단, 등록 화면이 자리로 이름을 확인하는 자리 (F18-g).
    열람 기록 없이 가는 명단이라 관심군 · 자살위험 · 상담 동의 · 나이는 싣지 않는다 (F4-1) — 그런 칸은 열람 기록이 남는 학생 한 명 주소로만."""
    id: int
    display_code: str
    name: str
    grade: int
    class_no: int  # 학년 · 반으로 거를 때 (F4 학년 칩)
    counselor_name: str | None  # 담당 상담사 이름(내 이름). null = 담당 없음(명단에만 있다) — 등록하거나 첫 행동을 하면 담당이 된다 (결정 17 · 93). 다른 계정의 학생은 명단에 없다 (F25-j)
    is_mine: bool
    status: StudentStatus  # 학적 (F25-m): 명단은 재학 중인 학생만 싣지만, past=true로 받으면 지난 학생이 '전출' 같은 값과 함께 온다


class IntakeFields(BaseModel):
    """등록과 고치기가 함께 받는 칸 (F18-g, 결정 93): 정서행동특성검사 · 상담 동의 · 연락처 묶음(F9-a2-②) · 성별 · 메모 · 녹음 동의.
    전부 선택이고 '보낸 칸만' 뜻이 있다(services/roster.apply_student_fields) — 등록 양식이 학생 정보 창과 같은 칸을 다 받고, 고치기는 바뀐 칸만 보낸다.
    birth_date · concern_group에 null을 보내면 비운다. consent_at · consent_by는 둘 다 null일 때만 비운다 — 하나만 null이면 422(둘은 함께 움직인다)."""
    concern_group: Literal["general", "priority"] | None = None  # 정서행동특성검사 관심군 — null = 해당 없음 (4-9-d)
    suicide_risk: bool | None = None
    consent_at: date | None = None  # 상담 동의일 (P5-6) — 동의자와 함께 보낸다, 둘 다 null이면 '확인 전'으로
    consent_by: Literal["student", "guardian"] | None = None  # 동의자 — 만 14세 미만은 guardian 만 (서버가 생년월일로 본다)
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

    @field_validator("birth_date", check_fields=False)
    @classmethod
    def birth_date_in_range(cls, value: date | None) -> date | None:
        return check_birth_date(value)

    @field_validator("consent_at", "recording_consent_at")
    @classmethod
    def consent_date_in_range(cls, value: date | None) -> date | None:
        return check_consent_date(value)


class StudentCreate(IntakeFields):
    """학생 한 명 등록 (4-9-b → F18-g, 결정 93): 이름과 자리는 꼭, 나머지(IntakeFields)는 선택. 학년도를 비우면 올해 학년도.
    생년월일은 선택 — 만 14세 판정 · 진급 때 같은 학생 잇기에 쓴다 (결정 10). 등록한 학생은 등록한 상담사의 담당이 되어 바로 학생 목록에 보인다."""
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
    """학생 고치기 (4-9-b · d · P5-6): 보낸 칸만 바뀐다 — 이름 오타 · 반 이동 · 생년월일, 그리고 IntakeFields의 칸."""
    name: str | None = Field(default=None, min_length=1, max_length=30)
    school_year: int | None = Field(default=None, ge=2000, le=2100)
    grade: int | None = Field(default=None, ge=1, le=6)
    class_no: int | None = Field(default=None, ge=1, le=50)
    number: int | None = Field(default=None, ge=1, le=99)
    birth_date: date | None = None
    # 학적 (F25-m, 결정 153): 지금 학년도의 학적 줄에 적힌다. 상태를 재학으로 보내면 끝난 날은 비워진다. 등록(StudentCreate)은 받지 않는다(새 학생은 재학)
    status: StudentStatus | None = None
    ended_on: date | None = None  # null을 보내면 비운다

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
    """CSV의 한 줄을 넣지 않고 알려 준다. 상담사가 어느 쪽이 맞는지 보고 고친다. kind가 까닭이다 (F25-n).
    seat: 이미 있는 자리인데 이름이 다르다(existing_name. 다른 계정의 학생이 앉은 자리면 비운다, 결정 150).
    previous_name: 지난해 자리(previous_code)의 학생 이름(existing_name)이 이 줄과 다르다.
    moved: 지난해 그 자리의 학생이 이미 다른 자리(previous_code)로 이어져 있다.
    occupied: 새 자리에 같은 이름의 학생이 이미 등록되어 있어(담당이나 기록이 있다) 지난해 자리(previous_code)의 학생과 잇지 못한다."""
    line: int
    display_code: str
    name: str
    existing_name: str | None
    kind: Literal["seat", "previous_name", "moved", "occupied"] = "seat"
    previous_code: str | None = None


class CsvCandidate(BaseModel):
    """확인할 줄의 후보: 이름이 같은 지난해 학생 (F25-n). 내 학생이거나 담당 없는 학생뿐이다.
    한 학년 아래의 학생이고(진급), 그런 학생이 없는 줄에서는 같은 학년의 학생이다(유급)."""
    id: int
    name: str
    display_code: str  # 지난해의 자리
    status: StudentStatus
    leaving: bool  # 새 명단에 없어 졸업으로 바뀔 학생이기도 하다(CsvGraduating의 count에 들어 있다). 같은 학생으로 고르면 졸업하지 않는다


class CsvPending(BaseModel):
    """같은 학생인지 상담사가 골라야 하는 줄 (F25-n): 이전 자리로 잇지 못했는데 이름이 같은 지난해 학생이 있다."""
    line: int
    name: str
    display_code: str  # 새 자리
    candidates: list[CsvCandidate]


class CsvGraduating(BaseModel):
    """새 명단에 없는 지난해 맨 위 학년의 학생 수 (F25-n): 올릴 때 한꺼번에 졸업으로 바꿀 수 있다."""
    school_year: int  # 그 학생들이 있는 학년도(명단의 학년도보다 하나 앞)
    grade: int
    count: int


class CsvResult(BaseModel):
    """CSV 일괄 등록 결과 (4-9-b): 추가 N · 건너뜀 N(같은 자리 · 같은 이름) · 겹침 목록. dry_run이면 세어 본 것뿐."""
    school_years: list[int]  # 줄들이 실제로 들어가는 학년도, 작은 것부터. 화면이 "2027학년도"를 말할 수 있게 (결정 61). 화면에서 고른 학년도는 학년도 칸을 비운 줄에만 적용되므로, 칸에 다른 해를 적은 명단이면 그 해다 (F25-n)
    added: int
    skipped: int
    conflicts: list[CsvConflict]
    # 새 학년도 명단으로 잇기 (F25-n, 결정 154)
    linked: int  # 지난해 학생과 이어 새 자리로 옮긴 줄. 학생은 같은 학생으로 남고 기록이 이어진다
    to_confirm: list[CsvPending]  # 세어 보기(dry_run)에서만: 같은 학생인지 골라야 하는 줄. 고르기 전에는 added에도 linked에도 세지 않는다
    graduating: CsvGraduating | None  # 세어 보기에서만: 새 명단에 없는 지난해 맨 위 학년의 학생(없으면 null)
    graduated: int  # 올릴 때 졸업으로 적은 학생 수
