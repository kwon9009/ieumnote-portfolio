"""테이블 모델 — backend/db-schema.sql의 P1 범위(상담사·학생·케이스·상담일지)를 코드로 옮긴 것.

원칙 두 가지가 코드에 그대로 박혀 있다:
  1) students에는 실명 · 학년도 · 학년 · 반 · 번호까지만 있다 — 연락처 · 주민번호 칸은 없다 (4-9, 결정 10). 학생 코드 '2-1-07'은 저장하지 않고 자리에서 계산한다.
  2) 위험 수준(risk_level)은 케이스에 붙는다 — 학생이라는 사람이 아니라 '지금 이 시기'의 상태.
검사 관련 표(검사 정의 · 실시 기록 · 위기 알림 · 외부 검사 결과)는 P2 2-1에서 더함.
일정 · 메모(대시보드 · ⑪ 상담 일정)는 P4 4-0에서 더함.
학생 기록 칸 16개는 칸마다 암호화한다(F5-1b, core/encrypted_types) — 읽고 쓰는 코드는 그대로이고, SQL에서 그 칸으로 거르거나 정렬하지 않는다.

"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event, func, inspect, select, text
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from .database import Base
from .core.clock import age_on, now_kst  # 만 14세 판정 — Student.under_14 (P5-6)
from .core.encrypted_types import EncryptedBytes, EncryptedJSON, EncryptedText, EncryptedValue  # 학생 기록 칸 암호화 (F5-1b, 결정 25 · 31 · 32 · 35)
from .core.request_context import current_client_ip  # 접속기록의 접속지 기본값 (P5-4)


def _none() -> None:
    """비울 수 있는 값 칸(EncryptedValue)의 기본값 — '비어 있음'도 칸 타입을 지나 암호문이 되게. 칸을 빼고 넣는 길(대량 넣기)에서도 NULL이 남지 않는다.
    default=None은 '기본값 없음'으로 처리돼서 함수로 둔다"""
    return None


class Counselor(Base):
    __tablename__ = "counselors"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))  # 비밀번호 원문은 어디에도 저장하지 않는다
    name: Mapped[str] = mapped_column(String(50))
    role: Mapped[str] = mapped_column(String(20), default="counselor")  # counselor | admin
    key_wrap: Mapped[str | None] = mapped_column(String(400))  # 열쇠(DATA_KEY)를 이 상담사의 비밀번호로 싼 글자(F16-c, 결정 86) — 백업 파일 머리에 들어간다. 비면 다음 로그인 때 채운다
    ledger_until: Mapped[date | None] = mapped_column(Date)  # 상담관리대장을 '결재 올림'한 기간의 끝(F9-b) — 다음 대장은 그 다음 날부터. 비어 있으면 아직 없음
    neis_category: Mapped[str | None] = mapped_column(String(10))     # 나이스 파일의 상담분류 — 전문상담 | 순회상담 (F14-a, 비어 있으면 전문상담)
    neis_affiliation: Mapped[str | None] = mapped_column(String(30))  # 나이스 파일의 상담사소속 — 전문상담교사 · 전문상담사 · 임상심리사 · 직접 (F14-a, 비어 있으면 전문상담교사)
    pin_hash: Mapped[str | None] = mapped_column(String(255))  # 잠금 해제 PIN의 해시(F20-b, 결정 96). 비어 있으면 PIN 없음 — 잠금은 비밀번호로만 풀린다. 원문은 저장하지 않는다
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    students: Mapped[list["Student"]] = relationship(back_populates="counselor")

    @property
    def has_pin(self) -> bool:
        """잠금 해제 PIN을 정해 두었나 (F20-b) — /auth/me와 잠금 표가 알려 준다. 해시는 내보내지 않는다."""
        return self.pin_hash is not None


class Student(Base):
    """학생 한 명 = 한 행 = 한 타임라인. 해가 바뀌어도 행을 새로 만들지 않고 자리(학년도 · 학년 · 반 · 번호)만 갱신한다 (4-9, 결정 10).
    지난 학년도의 자리는 학적 이력(StudentEnrollment)에 한 줄씩 남는다 (F25-l, 결정 152).

    실명 · 학년도 · 학년 · 반 · 번호까지만 둔다 — 연락처 · 주민번호 칸은 없다(최소 수집). 생년월일은 선택(만 14세 판정 · 진급 때 같은 학생 잇기).
    보호는 이름 유무가 아니라 접근 제한(담당만) · 열람 기록 · 자리 비움 잠금 · AI에 이름 안 보내기(결정 21)에서 나온다.
    """
    __tablename__ = "students"
    # 같은 학년도의 같은 자리는 한 명. 이름은 유니크가 아니다(동명이인은 흔하다) — 그래서 화면도 이름만 따로 쓰지 않고 늘 '강하루 2-1-07' 한 묶음으로
    __table_args__ = (UniqueConstraint("school_year", "grade", "class_no", "number", name="uq_students_seat"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30))                                       # 실명
    school_year: Mapped[int] = mapped_column(Integer)                                   # 학년도 (3월 1일 시작 — core/clock.school_year_of)
    grade: Mapped[int] = mapped_column(Integer)                                         # 학년
    class_no: Mapped[int] = mapped_column(Integer)                                      # 반 (숫자)
    number: Mapped[int] = mapped_column(Integer)                                        # 번호
    birth_date: Mapped[date | None] = mapped_column(Date)                               # 선택
    # 상담 동의 (P5-6, 결정 22): 민감정보(상담 내용 · 검사 결과) 별도 동의 — 법 제23조. 동의일 · 동의자(student 본인 | guardian 법정대리인), 둘은 함께 있거나 함께 비어 있다.
    # 비어 있으면 '확인 전' — 저장을 막지 않고 머리에 태그만. 만 14세 미만(생년월일 · 동의일 기준)은 guardian 만 (법 제22조의2, services/roster.check_consent)
    consent_at: Mapped[date | None] = mapped_column(Date)
    consent_by: Mapped[str | None] = mapped_column(String(10))
    # 학생정서·행동특성검사 결과 (4-9-d): 케이스 위험도(우리 판단)와 출처가 다른 공식 검사라 학생에 붙는 별도 칸.
    # concern_group = general(일반관리군) · priority(우선관리군) · 비면 해당 없음. suicide_risk = 같은 검사의 자살위험군 표시
    concern_group: Mapped[str | None] = mapped_column(EncryptedValue("students.concern_group", str), default=_none)
    suicide_risk: Mapped[bool] = mapped_column(EncryptedValue("students.suicide_risk", bool, nullable=False), default=False,  # 둘 다 암호화 — 비어 있음 · 아니요도 암호문(결정 32)
                                               server_default=text("0"))  # DB 선언(DEFAULT 0)과 맞춘 것 — 앱이 쓴 행은 늘 암호문, 원문 SQL로 넣은 시험 행만 평문 '0'
    # 연락처 묶음 (F9-a2-②, 결정 54) — 전부 암호 칸: 전화번호 · 관계 · 기관 · 메모는 자유 글(결정 25 · 31)과 같은 성격이고 SQL이 거르지 않는다.
    # 상담확인서 · 의뢰서 · 위기 명단 · 정행특 대장(F9-b)이 전부 여기서 나온다. 비어 있으면 NULL(자유 글 칸과 같게)
    phone: Mapped[str | None] = mapped_column(EncryptedText("students.phone"))            # 학생 연락처
    guardians: Mapped[list | None] = mapped_column(EncryptedJSON("students.guardians"))   # 보호자 여러 명: [{"relation": "어머니", "name": "…" | null, "phone": "…" | null}]
    agencies: Mapped[list | None] = mapped_column(EncryptedJSON("students.agencies"))     # 연계기관 이력: [{"kind": "wee_center", "name": "…", "contact", "phone", "referred_on": "2026-10-01", "note"}]
    gender: Mapped[str | None] = mapped_column(String(1))  # 성별 M | F — 상담관리대장 · 서식의 칸 (결정 65). 평문
    memo: Mapped[str | None] = mapped_column(EncryptedText("students.memo"))  # 학생 메모 — 자유 글, 암호 (결정 65)
    # 녹음 동의 (F12, 결정 23 · 가이드 p.18 "상담 내용을 녹음 · 녹화하는 경우 상담 목적 · 정보 활용 범위 · 보관 기간 등에 대한 보호자 동의"): 동의일이 있어야 축어록 음성을 올릴 수 있다.
    # 상담 동의(consent_at)와 다른 동의 — 녹음은 따로 받는다. 서식은 공식 문서에 없어 앱은 받은 사실만 적는다
    recording_consent_at: Mapped[date | None] = mapped_column(Date)   # 보호자 녹음 동의일 — 비어 있으면 '확인 전'
    recording_consent_note: Mapped[str | None] = mapped_column(EncryptedText("students.recording_consent_note"))   # 목적 · 활용 범위 · 보관 기간 한 줄 — 암호
    counselor_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))       # 비어 있으면 "담당 없음"
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    counselor: Mapped["Counselor | None"] = relationship(back_populates="students")
    cases: Mapped[list["Case"]] = relationship(back_populates="student")
    # 학적 이력, 늦은 학년도부터 (F25-o, 결정 155). 읽기만 한다: 줄은 아래의 학생 이벤트와 services/roster, 줄 지우기 주소가 적는다(이 묶음에 더하거나 빼도 DB에 가지 않는다)
    enrollments: Mapped[list["StudentEnrollment"]] = relationship(order_by="StudentEnrollment.school_year.desc()", viewonly=True)

    @property
    def display_code(self) -> str:
        """자리를 한 글자로: '2-1-07' (학년-반-번호). 저장하지 않고 늘 자리에서 계산한다 — 해가 바뀌면 같은 코드가 다른 학생에게 간다."""
        return f"{self.grade}-{self.class_no}-{self.number:02d}"

    @property
    def under_14(self) -> bool:
        """오늘 만 14세 미만인가 (P5-6) — 보호자(법정대리인) 동의만 받을 수 있다(법 제22조의2). 생년월일을 모르면 False. 학생 모양(StudentBrief)을 ORM 그대로 내보내는 주소도 있어 속성으로 둔다"""
        return self.birth_date is not None and age_on(self.birth_date, now_kst().date()) < 14


class StudentEnrollment(Base):
    """학생의 학적 이력: 학생 한 명에 학년도마다 한 줄 (F25-l, 결정 152). 그해의 자리(학년, 반, 번호)와 상태, 다닌 기간.

    학생 표의 자리는 '지금' 하나뿐이라 진급하면 덮어쓰였다. 지난해의 자리를 이 표가 맡는다(연도별 검색, 그해 같은 반이던 학생 찾기).
    지금 자리의 학년도 줄은 학생 표와 늘 같은 값이다. 앱의 어느 길로 학생을 넣거나 자리를 고쳐도 아래의 두 이벤트가 맞춘다.
    """
    __tablename__ = "student_enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "school_year", name="uq_student_enrollments_year"),   # 한 학생에 학년도마다 한 줄
        Index("ix_student_enrollments_class", "school_year", "grade", "class_no"),           # 그해 그 반의 학생 찾기
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    school_year: Mapped[int] = mapped_column(Integer)
    grade: Mapped[int] = mapped_column(Integer)
    class_no: Mapped[int] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="enrolled", server_default=text("'enrolled'"))   # 값은 아래 ENROLLMENT_STATUSES
    started_on: Mapped[date | None] = mapped_column(Date)   # 비어 있으면 그 학년도의 처음부터 (전입한 날을 적는 칸)
    ended_on: Mapped[date | None] = mapped_column(Date)     # 비어 있으면 끝까지 (전출일, 졸업일처럼 학적이 바뀐 날을 적는 칸)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# 학적 상태 (F25-m, 결정 153): 재학과, 재학이 아닌 여덟. 용어와 순서는 「학교생활기록 작성 및 관리지침」 별표 7(학적처리에 사용하는 용어)을 따른다.
# 자퇴, 퇴학, 제적, 휴학은 고등학교의 용어이고 의무교육인 중학교는 유예, 면제를 쓴다(별표 7의 풀이). 어느 것을 고를지는 상담사에게 맡긴다.
# 화면의 글은 labels.ts STUDENT_STATUS_LABEL, 복구 미리 보기의 글은 core/restore_changes.ENROLL_NAME (셋이 같은지는 test_student_status가 본다)
ENROLLMENT_STATUSES = ("enrolled", "transferred", "on_leave", "exempted", "deferred", "removed", "withdrawn", "expelled", "graduated")   # 재학, 전출, 휴학, 면제, 유예, 제적, 자퇴, 퇴학, 졸업


def _current_line(column):
    """학생의 '지금 학년도' 학적 줄에서 한 칸을 읽는 하위 질의 (F25-m). 학생 표의 학년도와 같은 학년도의 줄이 지금 줄이다(학생 한 명에 학년도마다 한 줄)."""
    return (select(column)
            .where(StudentEnrollment.student_id == Student.id, StudentEnrollment.school_year == Student.school_year)
            .correlate_except(StudentEnrollment)
            .scalar_subquery())


# 학생의 학적 상태와 끝난 날 (F25-m, 결정 153). 값은 학적 이력의 지금 학년도 줄에만 있다. 학생 표에 같은 값을 한 번 더 두지 않고, 학생을 읽을 때 그 줄에서 함께 읽는다.
# status는 학생을 읽는 질의마다 따라온다(명단에서 지난 학생을 거를 때도 이 속성으로 거른다). 줄이 없으면 재학으로 읽는다.
# ended_on은 학생 정보 창처럼 그 값을 쓰는 곳에서만 읽는다(deferred). 적는 곳은 services/roster.set_enrollment_status 하나다
Student.status = column_property(func.coalesce(_current_line(StudentEnrollment.status), "enrolled"))
Student.ended_on = column_property(_current_line(StudentEnrollment.ended_on), deferred=True)


SEAT_KEYS = ("school_year", "grade", "class_no", "number")


@event.listens_for(Student, "after_insert")
def _enroll_new_student(_mapper, connection, student: Student) -> None:
    """학생이 생기면 그 학년도의 학적 줄을 만든다 (F25-l). 등록, 명단(CSV), 가상 자료, 시험 도우미 어느 길로 넣어도 같다."""
    connection.execute(StudentEnrollment.__table__.insert().values(student_id=student.id, **{key: getattr(student, key) for key in SEAT_KEYS}))


@event.listens_for(Student, "after_update")
def _follow_seat_change(_mapper, connection, student: Student) -> None:
    """학생의 자리가 바뀌면 그 학년도의 학적 줄에 옮겨 적는다 (F25-l). 자리가 그대로인 저장(메모, 동의 등)에서는 아무것도 하지 않는다.

    같은 학년도 안에서 고치면 그 줄의 자리만 바뀐다(번호를 잘못 넣은 것을 바로잡는 경우).
    학년도가 커지면(진급) 앞 학년도의 줄은 그대로 남고 새 학년도의 줄이 생긴다.
    학년도가 작아지면(잘못 올린 해를 되돌림) 지금 자리보다 늦은 학년도의 줄을 지운다: 지금 자리가 늘 가장 늦은 학년도다."""
    if not any(inspect(student).attrs[key].history.has_changes() for key in SEAT_KEYS):
        return
    rows = StudentEnrollment.__table__
    mine = rows.c.student_id == student.id
    seat = {"grade": student.grade, "class_no": student.class_no, "number": student.number}
    connection.execute(rows.delete().where(mine, rows.c.school_year > student.school_year))
    kept = connection.execute(rows.update().where(mine, rows.c.school_year == student.school_year).values(**seat))
    if kept.rowcount == 0:
        connection.execute(rows.insert().values(student_id=student.id, school_year=student.school_year, **seat))


class Case(Base):
    __tablename__ = "cases"
    # 학생당 진행 중(종결 아님) 케이스는 하나 — 접수 요청 둘이 같은 순간에 와도 DB가 둘째를 막는다 (4-5 검토). 종결한 케이스는 여럿 둘 수 있다
    __table_args__ = (
        Index("uq_cases_one_active_per_student", "student_id", unique=True, sqlite_where=text("status != 'closed'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)  # NULL = 진행 중
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | monitoring | closed
    risk_level: Mapped[str] = mapped_column(EncryptedValue("cases.risk_level", str, nullable=False), default="none")  # none | watch | elevated | crisis — 암호화(결정 32)
    summary: Mapped[str | None] = mapped_column(EncryptedText("cases.summary"))
    case_no: Mapped[str | None] = mapped_column(String(12), unique=True)  # 고유번호 '2026-001'(학년도-순번) — 상담을 시작할 때 자동 (결정 65, 다른 상담 도구와 같다). 나이스 상담제목 · 서식에 쓴다
    formulation: Mapped[dict | None] = mapped_column(EncryptedJSON("cases.formulation"))  # 사례개념화 아홉 칸 {personal, route, presenting, prior, family, impression, tests, strengths, goals} — 암호 JSON (결정 65)

    student: Mapped["Student"] = relationship(back_populates="cases")
    notes: Mapped[list["SessionNote"]] = relationship(
        back_populates="case", order_by="SessionNote.held_at.desc()",
        primaryjoin="and_(Case.id == SessionNote.case_id, SessionNote.discarded_at.is_(None))",  # 살아 있는 일지만 — 케이스 화면 · '최근 상담' · 회기 번호가 다 이걸 본다 (P5-5)
    )  # 최근 회기가 맨 위로 오도록 정렬
    discarded_notes: Mapped[list["SessionNote"]] = relationship(
        primaryjoin="and_(Case.id == SessionNote.case_id, SessionNote.discarded_at.isnot(None))",
        order_by=lambda: [SessionNote.discarded_at.desc(), SessionNote.id.desc()], viewonly=True,  # 같은 초에 둘을 지우면 번호로 — 순서가 흔들리지 않게 (lambda: SessionNote는 아래에서 정의된다)
    )  # 지운 일지 = 폐기 대기 (P5-5, 결정 4) — 되살릴 수 있고 진짜 지우는 주소는 없다. 최근에 지운 것이 위


class SessionNote(Base):
    __tablename__ = "session_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 어느 학생의 기록인가 — 늘 있다. 케이스는 비어 있을 수 있다 (F9-a2-①b, 결정 38 · 53): 케이스 없는 학생의 '기록 한 줄'(담임 상의 · 보호자 전화 · 복도에서 잠깐)은
    # case_id 없이 저장되고, 나중에 접수하면 그 케이스로 붙는다(routers/cases.open_case). 권한 검사(deps.get_my_note) · 최근 상담(services/student_rows)은 학생으로 찾는다
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"))  # NULL = 아직 케이스에 붙지 않은 기록
    pre_intake: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))  # 케이스 없이 적은 기록인가 — 접수 뒤 케이스에 붙어도 남는다: '접수 전 기록'으로 보이고 회기를 세지 않는다
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    held_at: Mapped[datetime] = mapped_column(DateTime)  # 상담한 날짜·시각
    kind: Mapped[str] = mapped_column(String(10), default="student", server_default=text("'student'"))  # 누구와: student(학생 — 회기를 센다) · guardian(보호자) · teacher(담임/교사) · other(기타) (4-10 · F9-a, 결정 18 · 38). 나이스 중분류가 여기서 정해진다
    content: Mapped[str] = mapped_column(EncryptedText("session_notes.content"))  # 회기 내용 — 민감정보, 암호화(F5-1b)
    next_plan: Mapped[str | None] = mapped_column(EncryptedText("session_notes.next_plan"))
    # 나이스 묶음 (F9-a, 결정 37 · 38) — 글 칸 아래 접힌 한 줄: 방법 · 걸린 시간 · 상담구분 · 한 줄. 내보내기(F9-b)가 이 칸으로 나이스 줄 · 상담관리대장을 만든다
    method: Mapped[str] = mapped_column(String(12), default="in_person", server_default=text("'in_person'"))  # in_person(대면) · phone(전화) · online(온라인) — 나이스 상담매체
    minutes: Mapped[int | None] = mapped_column(Integer)  # 걸린 시간(분) — 나이스 상담시간. 비어 있으면 아직 안 채움(저장은 막지 않는다 — 내보내기의 '채울 줄')
    neis_type: Mapped[str | None] = mapped_column(EncryptedValue("session_notes.neis_type", str, block=64), default=_none)  # 나이스 상담구분('자해 및 자살' 같은 값 — 암호화, 결정 32). '누구와'의 목록(data/neis_types.json)에서. 비어 있음도 암호문
    neis_line: Mapped[str | None] = mapped_column(EncryptedText("session_notes.neis_line"))  # 나이스 상담내용 한 줄(이름 없이) — 암호화. 비우면 내보낼 때 '대인관계 관련 개인상담'처럼 자동(F9-b)
    neis_title: Mapped[str | None] = mapped_column(String(12))  # 나이스 상담제목 '20261029_1'(결정 39) — 업로드 파일을 만들 때 한 번 매기고 고정(F9-b). 평문(번호뿐)
    neis_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)  # '나이스에 올렸음'을 누른 시각 — 비어 있으면 아직 안 올린 줄(내보내기 기본 범위). 내려받기만으로는 찍지 않는다
    # 그날의 자리 — 쓸 때 학생의 학년도 · 학년 · 반을 적어 둔다: 진급해도 지난 대장 · 나이스 줄이 바뀌지 않게. 이행 전 일지는 같은 학년도일 때만 채웠다(f2a3b4c5d6e7)
    school_year: Mapped[int | None] = mapped_column(Integer)
    grade: Mapped[int | None] = mapped_column(Integer)
    class_no: Mapped[int | None] = mapped_column(Integer)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_items.id"), unique=True)  # 짝이 되는 일정 (결정 64, 이행 d7e8f9a0b1c2): 새 일지는 늘 일정 하나와 함께 — 이행 전 일지는 비어 있을 수 있다
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime)  # 지운 시각 = 폐기 대기 (P5-5). 비어 있으면 살아 있는 일지. 진짜 지우는 주소는 없다(공공기록물법 제27조 — 폐기는 학교 기록물 절차)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    case: Mapped["Case | None"] = relationship(back_populates="notes")  # back_populates 로 둔다 — backref 로 바꾸면 Case.notes 의 '살아 있는 일지만' 조건을 물려받아 지운 일지를 못 찾는다(되살리기가 깨진다)
    student: Mapped["Student"] = relationship()  # 케이스 없는 기록도 학생은 안다 (F9-a2-①b)
    counselor: Mapped["Counselor"] = relationship()  # 작성자 — 학생별 상담기록의 작성자 칸 (F9-b-③)
    schedule: Mapped["ScheduleItem | None"] = relationship(back_populates="log")
    transcript: Mapped["Transcript | None"] = relationship(back_populates="note", uselist=False, lazy="selectin")   # 회기의 축어록 (F12) — 하나뿐

    @property
    def transcript_status(self) -> str | None:
        """케이스 화면의 '축어록' 링크 글자 — 없음(None) · queued · running · done · failed · confirmed (schemas/note.NoteOut)"""
        return self.transcript.status if self.transcript is not None else None


@event.listens_for(SessionNote, "before_insert")
def _fill_student_from_case(_mapper, connection, note: SessionNote) -> None:
    """일지는 늘 학생을 안다 (F9-a2-①b): case_id만 주고 만들면 그 케이스의 학생을 채운다 — 케이스로만 넣던 옛 자리(시험 · 측정 · 복구 도구)가 그대로 돌게.
    앱의 주소는 둘 다 직접 준다(routers/notes.new_note)."""
    if note.student_id is None and note.case_id is not None:
        note.student_id = connection.execute(select(Case.student_id).where(Case.id == note.case_id)).scalar_one()

class Transcript(Base):
    """축어록 (F12, 결정 23): 한 회기(상담일지)에 하나. 음성 파일을 올리면 이 PC 안에서 글로 옮기고(services/stt), 상담사가 검수해 확정한다.
    발화 목록(segments)은 회기 대화 전문이라 암호 칸(결정 25). 음성 파일은 표 밖(AUDIO_DIR, 통째 암호화 — core/audio_store)에 확정할 때까지만 두고 경로만 적는다.
    상태: queued(줄에) → running(변환 중, progress) → done(검수 대기) → confirmed(확정 · 음성 삭제) / failed(까닭 error). 직접 입력(typed)은 바로 done."""
    __tablename__ = "transcripts"

    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[int] = mapped_column(ForeignKey("session_notes.id"), unique=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))   # 올린 사람
    source: Mapped[str] = mapped_column(String(8))   # audio(음성 파일) | typed(직접 입력)
    status: Mapped[str] = mapped_column(String(10))
    file_name: Mapped[str | None] = mapped_column(EncryptedText("transcripts.file_name"))   # 올린 파일 이름 — 학생 이름이 섞이기 쉬워 암호
    audio_path: Mapped[str | None] = mapped_column(String(255))   # 암호화한 음성 파일 자리(AUDIO_DIR/번호.enc) — 지우면 그대로 두고 audio_deleted_at에 시각
    audio_seconds: Mapped[int | None] = mapped_column(Integer)   # 음성 길이(초) — 엔진이 잰 값
    audio_deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    progress: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))   # 0~100
    error: Mapped[str | None] = mapped_column(String(200))   # failed의 까닭 한 줄(음성 · 글 조각 없음)
    segments: Mapped[list | None] = mapped_column(EncryptedJSON("transcripts.segments"))   # [{no, start, end, speaker, text, flag, done}] — 암호
    language: Mapped[str] = mapped_column(String(8), default="ko", server_default=text("'ko'"))
    model_name: Mapped[str | None] = mapped_column(String(60))   # 어느 모델로 옮겼나(기록용)
    transcribed_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    note: Mapped["SessionNote"] = relationship(back_populates="transcript")


class AuditLog(Base):
    """접속기록 - 누가, 언제, 어디서(IP), 무엇을 했는가 (backend/db-schema.sql의 audit_logs 테이블; 안전성 확보조치 기준 제2조 · 제8조, P5-4)
    설계 원칙 "사람의 확인 행위를 데이터로 남긴다"의 첫 구현. 남기기만 하고, 고치거나 지우는 주소는 일부러 만들지 않는다 — 민감정보 처리 시스템이라 2년 이상 보관.
    월 1회 점검(제8조 ②)은 `python -m app.audit_report`.
    """
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))  # 누가 — 없는 이메일로 로그인에 실패했을 땐 비어 있다(이메일은 detail에)
    action: Mapped[str] = mapped_column(String(30))  # 무엇을 했나: view_case | view_run(검사 결과, 2-4 ③) | list_runs(학생별 검사 이력, 2-5 ③-b) | view_dashboard(4-1) | list_students(학생 목록, 4-4) | list_unassigned(담당 없는 학생 — 관심군이 실린다, F4-2-b) | view_alerts(헤더 알림 창, F2) | view_student(학생 정보, P5-4) | delete_run(빈 실시 지우기, 4-2-c) | open_case · update_case · close_case(접수 · 위험도/상태 · 종결, 4-5) | create_student · update_student · import_students · claim_student(4-9) | login · login_failed · logout(P5-4, logout의 detail idle · lock은 잠금, login의 detail pin은 PIN으로 풀기 F20-b) | set_pin · remove_pin(잠금 해제 PIN 정하기 · 없애기, F20-b) | discard_note · restore_note(일지 지우기 = 폐기 대기 · 되살리기, P5-5) | backup · check_backup(백업 · 백업 풀어 보기, F5-2 — 누구가 비면 자동 · 명령) | restore_check · restore_db · reindex_db(복구 미리 보기 · 복구 · 색인 다시 만들기, F5-2c — 명령이라 누구 비움) | export_neis · mark_neis(나이스 업로드 파일 · '나이스에 올렸음' 표시, F9-b) | view_ledger · export_ledger · mark_ledger(상담관리대장 보기 · 엑셀 · '결재 올림', F9-b-②) | export_record · export_certificate(학생별 상담기록 · 상담 사실 확인서, F9-b-③) | view_results(검사 결과 파일 화면, F9-c) | export_results(검사 결과 엑셀) | export_summary(실적 집계 엑셀) | upload_transcript(축어록 음성 올림 · 직접 입력, F12) | view_transcript(축어록 화면) | edit_transcript(검수 저장) | confirm_transcript(확정 · 음성 삭제) | play_audio(음성 듣기) | delete_audio | retry_transcript | delete_transcript | ai_draft(일지 초안 요청 — 내용 없이 길이 · 모델, F13) | ai_summary(축어록 요약 요청) | create_counselor · reset_password(계정 명령 python -m app.counselor — 누구는 비움, F14-b) | edit_form(문서 양식 고치기 · 기본 양식으로, F9-b-④) | edit_settings(학교 설정 · 내 나이스 값, F14-a) | edit_assessment(검사 등록 · 고치기 · 사용 중지 · 초안 삭제, F11) | create_drawing · update_drawing · delete_drawing · add_drawing_image · view_drawing_image · delete_drawing_image(그림검사 기록 · 그림, F18-d — 대상은 기록 번호) | print_seal(직인 그림을 넣어 인쇄, F25-q. 덧붙임에 서류 이름)
    target_type: Mapped[str] = mapped_column(String(30))  # 무엇에: case | run | student | note(일지 지우기 · 되살리기) | counselor(대시보드 · 로그인) | db(DB 통째 — 백업, F5-2) | form(문서 양식, F9-b-④ — 어느 것은 비움)
    target_id: Mapped[int | None] = mapped_column(Integer)  # 어느 것에: 케이스 번호 · 검사 실시 번호 — 없는 이메일의 로그인 실패는 비어 있다
    ip: Mapped[str | None] = mapped_column(String(45), default=current_client_ip)  # 어디서 — 요청의 접속지(core/request_context, IPv6까지 45자). 요청 밖(seed · 명령)은 비어 있다
    detail: Mapped[str | None] = mapped_column(String(200))  # 덧붙임: 로그인 실패 때 시도한 이메일 · 로그아웃 까닭(idle = 자리 비움 잠금 · lock = 머리말 '잠금' 단추) · 복구로 옮겨 붙인 줄은 '복구 전 기록'으로 시작(F5-2c)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())  # 언제 - DB가 채운다 (SQLite는 UTC)

    
# ----- P2 검사 모듈 --------------------------
class Assessment(Base):
    """검사 정의 - 2계층 구조.
    
    기본 제공(owner_id 없음): 사용 조건을 확인한 공개 검사. data/assessments/*.json에서 불러온다(2-3).
    등록 검사(owner_id 있음): 사용권이 확인된 검사(학교 자체 제작 · 공개 척도 · 저자 · 출판사의 서면 허락 — 결정 80)를 상담사가 직접 등록한다 (F11 검사 등록기 — services/registry.py).
    출판사가 파는 검사(MMPI · TCI 등)는 등록하지 않는다 — 결과만 external_results에. 같은 정의 모양이라 채점 엔진 하나가 둘 다 채점한다
    """
    __tablename__ = "assessments"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # 검사 코드 ex) "phq_a", "gad_7" 같은 이름표 (번호가 아니라 글자)
    name: Mapped[str] = mapped_column(String(100))  # 검사 이름
    definition: Mapped[dict] = mapped_column(JSON)  # 문항, 보기, 채점 규칙 (2-2 엔진이 읽음)
    version: Mapped[str] = mapped_column(String(20))  # 정의 버전. 공개 검사라면 data/assessments/*.json의 "version"과 일치해야 한다
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))  # NULL이면 기본 제공 검사, 아니면 등록 검사
    visibility: Mapped[str] = mapped_column(String(20), default="builtin")  # builtin | private | shared
    status: Mapped[str] = mapped_column(String(20), default="active")  # draft | active | retired
    license_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)  # 등록자가 사용권을 확인했는가
    license_note: Mapped[str | None] = mapped_column(Text)  # 사용권 근거 (출처 표기, 구매, 연구 허가)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())   # 언제 등록했는가

class AssessmentRun(Base):
    """검사 실시 한 번. 시작할 때 만들어지고, 제출하면 응답, 점수, 위기 여부가 채워진다(2-4)."""
    __tablename__ = "assessment_runs"
    # 지운 번호를 다시 쓰지 않는다(4-2-c 빈 실시 지우기) — 열람 기록(audit_logs.target_id) · 검사 모드 탭 잠금이 번호로 가리킨다.
    # SQLite만 해당(AUTOINCREMENT), PostgreSQL은 원래 번호를 다시 쓰지 않는다. 이행: alembic/versions/*_assessment_runs_autoincrement.py
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessments.id"))
    mode: Mapped[str] = mapped_column(String(20))   # paper(A 종이 후 입력) | onscreen(B 1:1 화면) | class(C 학급) - 결정 5
    battery_run_id: Mapped[int | None] = mapped_column(Integer)     # 여러 검사를 묶어 실시할 때의 묶음 번호. 현재는 비워둠 (결정 6)
    responses: Mapped[list | None] = mapped_column(EncryptedJSON("assessment_runs.responses"))    # 암호화(F5-1b) — 문항마다 저장(2-4 ②). [{"no": 1, "value": 2, "at": "2026-10-21T10:27:10", "note": "...", "history": [{"value": 3, "at": "..."}]}, {"no": 9, "skipped": true, "at": "..."}] — history는 바뀌기 전 답
    total_score: Mapped[int | None] = mapped_column(EncryptedValue("assessment_runs.total_score", int), default=_none)  # 제출하면 채점 엔진이 채운다. 건너뛴 문항이 있으면 비어 있음(산출 불가)
    band_label: Mapped[str | None] = mapped_column(EncryptedValue("assessment_runs.band_label", str, block=160, grow=True), default=_none)  # "중간 수준" 등. 총점이 없으면 비어 있음
    crisis_flag: Mapped[bool] = mapped_column(EncryptedValue("assessment_runs.crisis_flag", bool, nullable=False), default=False)   # 위기 규칙이 걸렸는가 — 넷 다 암호화(결정 32)
    started_at: Mapped[datetime] = mapped_column(DateTime)  # 한국 시간 - 주소(API)에서 채운다
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)  # 비어 있으면 아직 제출 전
    session_id: Mapped[int | None] = mapped_column(ForeignKey("class_sessions.id"))  # 학급 실시(F7)에서 만든 실시면 그 세션 번호. 혼자 한 실시는 비어 있다. 없는 세션의 번호는 DB가 막는다(F25-k, 이행 e9f0a1b2c3d4)

    student: Mapped["Student"] = relationship()  # 누구의 검사인가 — '내 학생의 검사인가' 확인에 쓴다
    assessment: Mapped["Assessment"] = relationship()  # 무슨 검사인가 — 문항 · 채점 규칙을 여기서 읽는다


class RunCode(Base):
    """다른 기기에서 실시 (F6, 결정 72): 한 실시에 1회용 6자리 코드. 학생 기기는 이 코드로만 들어온다 — 상담사 토큰은 가지 않는다.
    2시간 뒤 만료, 한 번 열리면(opened_at) 다른 기기는 거절. 코드를 다시 만들면 이 줄을 지우고 새로 넣는다(옛 토큰도 무효)."""
    __tablename__ = "run_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("assessment_runs.id"), unique=True)
    code: Mapped[str] = mapped_column(String(6), index=True)
    key: Mapped[str] = mapped_column(String(32))  # 토큰에 품는 무작위 값 — 코드를 다시 만들면 바뀌어 옛 토큰이 안 맞는다
    expires_at: Mapped[datetime] = mapped_column(DateTime)  # 한국 시간
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)  # 학생 기기가 연 시각
    created_by: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    run: Mapped["AssessmentRun"] = relationship()


class ClassSession(Base):
    """학급 실시 (F7, 결정 73): 한 반에 세션 코드 하나. 컴퓨터실 PC마다 코드를 치고 출석번호를 고르면 그 학생의 실시(assessment_runs.session_id)가 생긴다.
    3시간 뒤 만료, '세션 닫기'로 끝낸다. 참여한 학생은 세션을 연 상담사의 담당이 된다(결정 17)."""
    __tablename__ = "class_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessments.id"))
    school_year: Mapped[int] = mapped_column(Integer)
    grade: Mapped[int] = mapped_column(Integer)
    class_no: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(6), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)  # 한국 시간
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    assessment: Mapped["Assessment"] = relationship()


class ClassSessionStudent(Base):
    """학급 실시에 참여할 학생 (F25-i, 결정 149): 반의 일부만 골라 연 세션에만 줄이 있다. 줄이 없는 세션은 반 전체다(전부터 있던 세션도 그렇다)."""
    __tablename__ = "class_session_students"

    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), primary_key=True)


class RiskAlert(Base):
    """위기 알림. "알림이 갔는가"(created_at)와 "사람이 확인했는가(acknowledged_*)를 따로 남긴다 - 확인 처리는 P4 4-2."""
    __tablename__ = "risk_alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("assessment_runs.id"))    # 어느 검사 실시에서 나왔나 (검사 밖의 신호면 비움)
    item_no: Mapped[int | None] = mapped_column(Integer)  # 어느 문항에서 나왔나 — 같은 실시의 같은 문항은 알림 한 번 (2-4 ②)
    source: Mapped[str] = mapped_column(String(30))  # "assessment_item"(위기 응답) | "crisis_item_skipped"(위기 문항 건너뜀) | "keyword_gate" | "classifier"
    detail: Mapped[str] = mapped_column(EncryptedValue("risk_alerts.detail", str, block=512, nullable=False, grow=True))   # 무엇이 걸렸나 (예: "PHQ-A 9번 문항 · 며칠 동안 (1점)") — 암호화 · 길이 맞춤: 보기 이름 길이로 몇 점 응답인지 드러나지 않게(결정 32)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())  # 알림이 생성된 시각
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))  # 누가 확인했나
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)  # 비어 있으면 아직 아무도 확인 안 함 (확인 처리 4-2)

    student: Mapped["Student"] = relationship()  # 누구의 알림인가 — '내 학생의 알림인가' 확인에 쓴다
    run: Mapped["AssessmentRun | None"] = relationship()  # 어느 검사 실시에서 — 알림의 지금 상태를 계산하려면 그 실시의 정의 · 응답이 필요하다

class ExternalResult(Base):
    """밖에서 실시한 검사의 결과만 기록한다 (MMPI처럼 문항 전산 입력이 금지된 검사). 검사지 · 문항은 저장하지 않는다."""
    __tablename__ = "external_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    test_name: Mapped[str] = mapped_column(String(100))  # 'MMPI-A' 등
    administered_at: Mapped[datetime] = mapped_column(DateTime)  # 실시일
    administered_by: Mapped[str | None] = mapped_column(String(100))  # 실시 기관 · 플랫폼
    scores: Mapped[list | None] = mapped_column(EncryptedJSON("external_results.scores"))  # [{"scale": "D", "t": 71}, ...] — 암호화(F5-1b)
    summary: Mapped[str | None] = mapped_column(EncryptedText("external_results.summary"))  # 해석 요약 — 민감정보, 암호화(F5-1b)
    attachment_path: Mapped[str | None] = mapped_column(String(255))  # 결과지 파일 위치 (나중에, 암호화 저장)
    recorded_by: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DrawingRecord(Base):
    """그림검사 기록 (F18-d, 결정 90): HTP(집 · 나무 · 사람) · KFD(동적 가족화)는 채점할 문항이 없다 — 상담사가 그리게 하고, 그림을 보며 묻고(질문은 예시일 뿐), 적은 것을 남긴다.
    사후질문의 질문 · 답(inquiry) · 관찰 · 소견은 암호 칸(학생이 한 말 — 결정 25). 그림 이미지는 drawing_images(표 안, 암호). AI 해석은 없다."""
    __tablename__ = "drawing_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))  # 기록한 상담사
    kind: Mapped[str] = mapped_column(String(4))  # htp | kfd — 고치기로는 못 바꾼다
    tested_on: Mapped[date] = mapped_column(Date)  # 실시일
    minutes: Mapped[int | None] = mapped_column(Integer)  # 걸린 시간(분)
    layout: Mapped[str] = mapped_column(String(10))  # HTP: combined(통합형 한 장) | separate(개별형 장마다) / KFD: single
    inquiry: Mapped[dict | None] = mapped_column(EncryptedJSON("drawing_records.inquiry"))  # {"house": "질문 – 답 …", "tree": …, "person1": …, "person2": …} / {"family": …} — 암호
    observation: Mapped[str | None] = mapped_column(EncryptedText("drawing_records.observation"))  # 그린 순서 · 지운 곳 · 머뭇거린 곳 · 그리면서 한 말 — 암호
    opinion: Mapped[str | None] = mapped_column(EncryptedText("drawing_records.opinion"))  # 상담사 소견 — 암호
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)  # 고치거나 그림을 붙이고 뗀 시각

    images: Mapped[list["DrawingImage"]] = relationship(back_populates="record", cascade="all, delete-orphan", order_by="DrawingImage.id")


class DrawingImage(Base):
    """그림검사 기록에 붙인 그림 한 장(사진 · 스캔). 종이 한 장에 하나(part) — 통합형은 combined, 개별형은 house · tree · person1 · person2, KFD는 family.
    바이트는 표 안에 암호로(EncryptedBytes) — 백업이 DB 파일만 싸므로 표 밖 파일은 복원에 따라오지 않는다. 화면이 긴 변 1600px JPEG로 줄여 올린다(보통 200~500KB)."""
    __tablename__ = "drawing_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("drawing_records.id"), index=True)
    part: Mapped[str] = mapped_column(String(10))
    content_type: Mapped[str] = mapped_column(String(20))  # image/jpeg | image/png | image/webp — 파일 머리로 정한다
    size: Mapped[int] = mapped_column(Integer)  # 바이트
    data: Mapped[bytes] = mapped_column(EncryptedBytes("drawing_images.data"))  # 그림 바이트 — 암호
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    record: Mapped["DrawingRecord"] = relationship(back_populates="images")


class ScheduleItem(Base):
    """상담 일정 한 건 (P4 4-0). 대시보드의 '오늘 일정' · 학생 표의 '다음 일정' · 월간 일정(4-11)이 같이 쓴다.
    학생이 있는 일정(개인상담 · 보호자 상담 · 재검사)과 없는 일정(학급 검사 · 연계 회의)을 한 표에 — 하루 일정을 시각순으로 한 번에 읽으려고."""
    __tablename__ = "schedule_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))  # 누구의 일정인가 — 대시보드는 내 일정만
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"))  # 비어 있으면 학생 없는 일정 (학급 검사 · 회의)
    kind: Mapped[str] = mapped_column(String(20))  # 유형 4 (결정 64, 다른 상담 도구와 같다): student(내담자별) | program(프로그램별) | admin(행정 업무) | other(기타). 옛 값(counseling · guardian · retest · class_test · meeting)은 이행 d7e8f9a0b1c2가 바꿨다
    relation: Mapped[str | None] = mapped_column(String(10))  # 내담자별 일정의 관계 (결정 64): student(학생 본인) | guardian(보호자) | teacher(교사) | other(기타) — 짝이 되는 상담일지의 kind와 같다. 다른 유형은 비어 있다
    title: Mapped[str | None] = mapped_column(EncryptedText("schedule_items.title"))  # 학생 없는 일정의 이름 ("Wee센터 연계 회의"). 학생 일정은 비워 두면 화면이 "2-1-07 · 개인상담"으로 만든다. 학생 이름이 들어갈 수 있어 암호화(결정 35)
    assessment_id: Mapped[str | None] = mapped_column(ForeignKey("assessments.id"))  # 재검사 · 학급 검사의 검사
    starts_at: Mapped[datetime] = mapped_column(DateTime)  # 한국 시간. '5교시' 같은 교시 표기는 학교마다 달라 나중에 (설정)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(EncryptedText("schedule_items.note"))  # 한 줄 ("검사 먼저 — PHQ-A 재검사", "전화", "컴퓨터실 · 세션 코드 발급 예정") — 암호화(F5-1b)
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned | done | cancelled
    done_at: Mapped[datetime | None] = mapped_column(DateTime)  # 완료한 시각 (F1) — 홈 '지난 일정'에 오늘 완료한 것을 흐리게 남기려고. 다시 예정 · 취소면 비운다
    # 학생 없는 일정의 나이스 한 줄 (F9-a2-①a, 결정 40 · 52 · 55): 학급 검사 · 연계 회의 · 행정 업무를 '완료'할 때 적는다 — 한 일정 = 나이스 줄 하나.
    # 중분류 · 상담구분 · 시간 · 인원은 평문(학생 한 명의 기록이 아니라 모둠 · 교사 · 기관 일의 분류와 수 — 통계가 SQL로 센다), 한 줄만 암호(자유 글 — note · title과 같은 까닭)
    neis_group: Mapped[str | None] = mapped_column(String(20))  # 나이스 중분류 — 학급 검사 '심리검사' · 연계 회의 '교내외 의뢰'로 정해지고, 행정 업무는 data/neis_types.json schedule_kinds의 묶음에서 고른다
    neis_type: Mapped[str | None] = mapped_column(String(64))   # 나이스 상담구분 — 그 중분류의 목록에서(services/neis.check_schedule_neis). 비면 내보내기의 '채울 줄'
    minutes: Mapped[int | None] = mapped_column(Integer)        # 걸린 시간(분) — 나이스 상담시간
    headcount: Mapped[int | None] = mapped_column(Integer)      # 상담인원(명) — 집단 · 연수의 참여 수
    neis_line: Mapped[str | None] = mapped_column(EncryptedText("schedule_items.neis_line"))  # 나이스 상담내용 한 줄(이름 없이) — 암호화
    neis_title: Mapped[str | None] = mapped_column(String(12))  # 나이스 상담제목 — 일지와 같은 규칙(F9-b)
    neis_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)  # '나이스에 올렸음' 시각 — 일지와 같다
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual(직접 등록) | retest_rule(검사 결과 수준에 따라 자동 등록 — 날짜는 바꿀 수 있다, ⑪)
    source_run_id: Mapped[int | None] = mapped_column(ForeignKey("assessment_runs.id"))  # 자동 등록이면 어느 검사 결과에서 나왔나
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    student: Mapped["Student | None"] = relationship()  # 화면에 학생 코드를 보여 주려고
    assessment: Mapped["Assessment | None"] = relationship()  # 검사 이름
    log: Mapped["SessionNote | None"] = relationship(back_populates="schedule", uselist=False)  # 짝이 되는 상담일지 (결정 64: 일정 = 일지 한 벌) — 없으면 아직 안 쓴 일정


class FormTemplate(Base):
    """문서 양식 (F9-b-④, 결정 77): 상담사가 화면에서 고친 양식 — 문서(kind)마다 한 줄, 학교 공용. 줄이 없으면 공식 기본 양식(services/forms.py).
    칸 이름 · 문구뿐이라 암호화하지 않는다. 누가 언제 바꿨는지는 여기와 접속기록(edit_form)에."""
    __tablename__ = "form_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), unique=True)   # ledger(상담관리대장) | record(학생별 상담기록) | certificate(상담 사실 확인서)
    spec: Mapped[str] = mapped_column(Text)                        # 양식 JSON — 제목 · 묶음 · 칸(자료 키 · 이름 · 보임 · 윗줄 묶음) · 문구
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)         # 한국 시간(now_kst)

    editor: Mapped["Counselor | None"] = relationship()


class SchoolSetting(Base):
    """학교 설정 (F14-a, 결정 78): 학교 공용 한 줄(id = 1) — 학교 이름 · Wee 설치 구분 · 2학기 시작일 · 교시 시각. 줄이 없으면 기본값(services/settings.py).
    학생 정보가 아니라 암호화하지 않는다. 나이스 파일의 상담분류 · 상담사소속은 상담사마다 달라 counselors에 있다."""
    __tablename__ = "school_settings"

    id: Mapped[int] = mapped_column(primary_key=True)                # 늘 1
    name: Mapped[str] = mapped_column(String(60), default="")          # 학교 이름 — 확인서의 '학교' 칸 · 대장의 '(학교)-학년-반'
    wee: Mapped[str] = mapped_column(String(10), default="Wee클래스")   # Wee클래스 | Wee센터 — 나이스 파일의 Wee설치여부
    second_term_from: Mapped[str] = mapped_column(String(5), default="09-01")   # 2학기 시작일 'MM-DD' (초·중등교육법 시행령 제44조 — 학교장이 정한다)
    periods: Mapped[str] = mapped_column(Text)                         # 교시 시작 시각 JSON ["09:00", …] — 일정 · 상담일지의 교시 버튼
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)             # 한국 시간(now_kst)

    editor: Mapped["Counselor | None"] = relationship()


class SchoolSeal(Base):
    """학교 직인 그림 (F25-q, 결정 157): 학교 공용 한 줄(id = 1). 서류 맺음 부분의 '학교장 (직인)' 자리에 넣어 인쇄할 때 쓴다(피드백 15번).
    학교가 전자이미지관인대장에 등록한 직인의 그림 파일을 올린 것이다(「국립 각급 학교 관인규칙」 제7조). 줄이 없으면 직인 그림을 쓰지 않는 학교다(처음 상태).
    바이트는 표 안에 암호로 둔다(EncryptedBytes, 그림검사 그림과 같은 방식). 백업이 DB 파일만 싸므로 표 밖 파일은 복원에 따라오지 않고, DB 파일이 밖으로 나가도 그림은 읽히지 않는다.
    같은 규칙 제7조 6항은 부정 사용을 막을 조치를 학교장에게 맡긴다. 암호로 두는 것은 그 뜻에 맞춘 이 프로그램의 설계다."""
    __tablename__ = "school_seals"

    id: Mapped[int] = mapped_column(primary_key=True)                  # 늘 1
    content_type: Mapped[str] = mapped_column(String(20))               # image/png | image/jpeg | image/webp. 파일 머리로 정한다
    size: Mapped[int] = mapped_column(Integer)                          # 바이트
    data: Mapped[bytes] = mapped_column(EncryptedBytes("school_seals.data"))   # 그림 바이트, 암호
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime)             # 한국 시간(now_kst)

    uploader: Mapped["Counselor | None"] = relationship()


class Memo(Base):
    """메모: 대시보드의 체크 목록 (P4 4-0). 상담사 개인용 — 학생 연결은 없고, 필요해지면 student_id를 더한다."""
    __tablename__ = "memos"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    content: Mapped[str] = mapped_column(EncryptedText("memos.content"))  # 자유 글 — 보호자 연락처 등이 적힐 수 있어 민감정보, 암호화(F5-1b)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)  # 비어 있으면 아직 안 함 (체크하면 시각이 들어간다)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
