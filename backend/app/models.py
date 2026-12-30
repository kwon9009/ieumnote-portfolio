"""테이블 모델. 전체 구조는 db-schema.sql에 정리해 두었다."""

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from .core.clock import age_on, now_kst
from .core.encrypted_types import EncryptedBytes, EncryptedJSON, EncryptedText, EncryptedValue
from .core.request_context import current_client_ip
from .database import Base


def _none() -> None:
    """EncryptedValue 칸의 기본값. None도 암호문으로 저장되도록 함수로 둔다."""
    return None


class Counselor(Base):
    __tablename__ = "counselors"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(50))
    role: Mapped[str] = mapped_column(String(20), default="counselor")  # counselor | admin
    # 비밀번호로 감싼 DATA_KEY. 백업 파일에 함께 넣는다
    key_wrap: Mapped[str | None] = mapped_column(String(400))
    ledger_until: Mapped[date | None] = mapped_column(Date)  # 결재를 올린 상담관리대장 기간의 끝
    neis_category: Mapped[str | None] = mapped_column(String(10))  # 전문상담 | 순회상담
    neis_affiliation: Mapped[str | None] = mapped_column(String(30))
    pin_hash: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    students: Mapped[list["Student"]] = relationship(back_populates="counselor")

    @property
    def has_pin(self) -> bool:
        return self.pin_hash is not None


class Student(Base):
    """학생. 진급해도 행을 새로 만들지 않고 학년도, 학년, 반, 번호만 갱신한다.

    지난 학년도의 자리는 StudentEnrollment에 남는다.
    """

    __tablename__ = "students"
    # 같은 학년도의 같은 자리에는 한 명만 둔다. 동명이인이 있어 이름에는 제약을 걸지 않는다
    __table_args__ = (UniqueConstraint("school_year", "grade", "class_no", "number", name="uq_students_seat"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30))
    school_year: Mapped[int] = mapped_column(Integer)  # 3월 1일 시작
    grade: Mapped[int] = mapped_column(Integer)
    class_no: Mapped[int] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    birth_date: Mapped[date | None] = mapped_column(Date)
    # 상담 동의. 만 14세 미만은 보호자(guardian)만 동의할 수 있다 (개인정보 보호법 제22조의2)
    consent_at: Mapped[date | None] = mapped_column(Date)
    consent_by: Mapped[str | None] = mapped_column(String(10))
    # 학생정서행동특성검사 결과: general(일반관리군) | priority(우선관리군)
    concern_group: Mapped[str | None] = mapped_column(EncryptedValue("students.concern_group", str), default=_none)
    suicide_risk: Mapped[bool] = mapped_column(
        EncryptedValue("students.suicide_risk", bool, nullable=False), default=False, server_default=text("0")
    )
    phone: Mapped[str | None] = mapped_column(EncryptedText("students.phone"))
    # [{"relation": "어머니", "name": ..., "phone": ...}]
    guardians: Mapped[list | None] = mapped_column(EncryptedJSON("students.guardians"))
    # [{"kind": "wee_center", "name": ..., "referred_on": "2026-10-01", ...}]
    agencies: Mapped[list | None] = mapped_column(EncryptedJSON("students.agencies"))
    gender: Mapped[str | None] = mapped_column(String(1))  # M | F
    memo: Mapped[str | None] = mapped_column(EncryptedText("students.memo"))
    # 보호자 녹음 동의일. 있어야 축어록 음성을 올릴 수 있다
    recording_consent_at: Mapped[date | None] = mapped_column(Date)
    recording_consent_note: Mapped[str | None] = mapped_column(EncryptedText("students.recording_consent_note"))
    counselor_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))  # 담당이 없으면 NULL
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    counselor: Mapped["Counselor | None"] = relationship(back_populates="students")
    cases: Mapped[list["Case"]] = relationship(back_populates="student")
    # 읽기 전용. 이력은 아래 이벤트와 services/roster.py에서 쓴다
    enrollments: Mapped[list["StudentEnrollment"]] = relationship(
        order_by="StudentEnrollment.school_year.desc()", viewonly=True
    )

    @property
    def display_code(self) -> str:
        """학년-반-번호 ('2-1-07')"""
        return f"{self.grade}-{self.class_no}-{self.number:02d}"

    @property
    def under_14(self) -> bool:
        """만 14세 미만이면 보호자 동의가 필요하다. 생년월일을 모르면 False."""
        return self.birth_date is not None and age_on(self.birth_date, now_kst().date()) < 14


class StudentEnrollment(Base):
    """학적 이력. 학생마다 학년도별로 한 줄."""

    __tablename__ = "student_enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "school_year", name="uq_student_enrollments_year"),
        Index("ix_student_enrollments_class", "school_year", "grade", "class_no"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    school_year: Mapped[int] = mapped_column(Integer)
    grade: Mapped[int] = mapped_column(Integer)
    class_no: Mapped[int] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="enrolled", server_default=text("'enrolled'"))
    started_on: Mapped[date | None] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# 학교생활기록 작성 및 관리지침 별표 7의 학적 용어
ENROLLMENT_STATUSES = (
    "enrolled",
    "transferred",
    "on_leave",
    "exempted",
    "deferred",
    "removed",
    "withdrawn",
    "expelled",
    "graduated",
)


def _current_line(column):
    """현재 학년도의 학적에서 값 하나를 읽는 서브쿼리."""
    return (
        select(column)
        .where(StudentEnrollment.student_id == Student.id, StudentEnrollment.school_year == Student.school_year)
        .correlate_except(StudentEnrollment)
        .scalar_subquery()
    )


# 값은 학적 이력에만 저장하고, 학생을 조회할 때 함께 읽는다
Student.status = column_property(func.coalesce(_current_line(StudentEnrollment.status), "enrolled"))
Student.ended_on = column_property(_current_line(StudentEnrollment.ended_on), deferred=True)


SEAT_KEYS = ("school_year", "grade", "class_no", "number")


@event.listens_for(Student, "after_insert")
def _enroll_new_student(_mapper, connection, student: Student) -> None:
    """학생이 생기면 그 학년도의 학적을 만든다."""
    connection.execute(
        StudentEnrollment.__table__.insert().values(
            student_id=student.id, **{key: getattr(student, key) for key in SEAT_KEYS}
        )
    )


@event.listens_for(Student, "after_update")
def _follow_seat_change(_mapper, connection, student: Student) -> None:
    """학년, 반, 번호가 바뀌면 그 학년도의 학적에도 반영한다."""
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
    # 진행 중인 케이스는 학생당 하나. 동시에 접수해도 DB에서 막는다
    __table_args__ = (
        Index("uq_cases_one_active_per_student", "student_id", unique=True, sqlite_where=text("status != 'closed'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | monitoring | closed
    # none | watch | elevated | crisis
    risk_level: Mapped[str] = mapped_column(EncryptedValue("cases.risk_level", str, nullable=False), default="none")
    summary: Mapped[str | None] = mapped_column(EncryptedText("cases.summary"))
    case_no: Mapped[str | None] = mapped_column(String(12), unique=True)  # '2026-001' (학년도-순번)
    # 사례개념화 {personal, route, presenting, ...}
    formulation: Mapped[dict | None] = mapped_column(EncryptedJSON("cases.formulation"))

    student: Mapped["Student"] = relationship(back_populates="cases")
    notes: Mapped[list["SessionNote"]] = relationship(
        back_populates="case",
        order_by="SessionNote.held_at.desc()",
        # 삭제한 일지는 제외한다
        primaryjoin="and_(Case.id == SessionNote.case_id, SessionNote.discarded_at.is_(None))",
    )
    discarded_notes: Mapped[list["SessionNote"]] = relationship(
        primaryjoin="and_(Case.id == SessionNote.case_id, SessionNote.discarded_at.isnot(None))",
        order_by=lambda: [SessionNote.discarded_at.desc(), SessionNote.id.desc()],
        viewonly=True,
    )  # 삭제한 일지. 복원할 수 있다


class SessionNote(Base):
    __tablename__ = "session_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"))  # 접수 전 기록이면 NULL
    # 케이스 없이 쓴 기록. 접수한 뒤에도 회기로 세지 않는다
    pre_intake: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    held_at: Mapped[datetime] = mapped_column(DateTime)
    # student | guardian | teacher | other
    kind: Mapped[str] = mapped_column(String(10), default="student", server_default=text("'student'"))
    content: Mapped[str] = mapped_column(EncryptedText("session_notes.content"))
    next_plan: Mapped[str | None] = mapped_column(EncryptedText("session_notes.next_plan"))
    # in_person | phone | online
    method: Mapped[str] = mapped_column(String(12), default="in_person", server_default=text("'in_person'"))
    minutes: Mapped[int | None] = mapped_column(Integer)  # 분
    neis_type: Mapped[str | None] = mapped_column(
        EncryptedValue("session_notes.neis_type", str, block=64), default=_none
    )
    # 비우면 내보낼 때 자동으로 채운다
    neis_line: Mapped[str | None] = mapped_column(EncryptedText("session_notes.neis_line"))
    neis_title: Mapped[str | None] = mapped_column(String(12))  # '20261029_1'
    neis_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)
    # 상담 당시의 학년도, 학년, 반. 진급해도 지난 기록이 바뀌지 않도록 따로 저장한다
    school_year: Mapped[int | None] = mapped_column(Integer)
    grade: Mapped[int | None] = mapped_column(Integer)
    class_no: Mapped[int | None] = mapped_column(Integer)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_items.id"), unique=True)
    # 삭제한 시각. 기록물 폐기 절차(공공기록물법 제27조)를 따라야 해서 DB에서 지우지는 않는다
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # backref로 바꾸면 Case.notes의 조건을 물려받아 삭제한 일지를 찾지 못한다
    case: Mapped["Case | None"] = relationship(back_populates="notes")
    student: Mapped["Student"] = relationship()
    counselor: Mapped["Counselor"] = relationship()
    schedule: Mapped["ScheduleItem | None"] = relationship(back_populates="log")
    transcript: Mapped["Transcript | None"] = relationship(back_populates="note", uselist=False, lazy="selectin")

    @property
    def transcript_status(self) -> str | None:
        """케이스 화면에 보여 줄 축어록 상태."""
        return self.transcript.status if self.transcript is not None else None


@event.listens_for(SessionNote, "before_insert")
def _fill_student_from_case(_mapper, connection, note: SessionNote) -> None:
    """case_id만 주고 만들면 케이스의 학생을 채운다."""
    if note.student_id is None and note.case_id is not None:
        note.student_id = connection.execute(select(Case.student_id).where(Case.id == note.case_id)).scalar_one()


class Transcript(Base):
    """축어록. 상담일지마다 하나."""

    __tablename__ = "transcripts"

    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[int] = mapped_column(ForeignKey("session_notes.id"), unique=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    source: Mapped[str] = mapped_column(String(8))  # audio | typed
    status: Mapped[str] = mapped_column(String(10))
    # 파일 이름에 학생 이름이 들어가기 쉬워 암호화한다
    file_name: Mapped[str | None] = mapped_column(EncryptedText("transcripts.file_name"))
    audio_path: Mapped[str | None] = mapped_column(String(255))  # AUDIO_DIR 안의 암호화한 음성 파일
    audio_seconds: Mapped[int | None] = mapped_column(Integer)
    audio_deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    progress: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))  # 0~100
    error: Mapped[str | None] = mapped_column(String(200))
    # [{no, start, end, speaker, text, flag, done}]
    segments: Mapped[list | None] = mapped_column(EncryptedJSON("transcripts.segments"))
    language: Mapped[str] = mapped_column(String(8), default="ko", server_default=text("'ko'"))
    model_name: Mapped[str | None] = mapped_column(String(60))
    transcribed_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    note: Mapped["SessionNote"] = relationship(back_populates="transcript")


class AuditLog(Base):
    """접속기록 (개인정보의 안전성 확보조치 기준 제8조). 추가만 하고 수정하거나 삭제하지 않는다."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    action: Mapped[str] = mapped_column(String(30))  # 예: view_case, view_run
    target_type: Mapped[str] = mapped_column(String(30))  # case | run | student | note | counselor | db
    target_id: Mapped[int | None] = mapped_column(Integer)
    ip: Mapped[str | None] = mapped_column(String(45), default=current_client_ip)
    detail: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Assessment(Base):
    """검사 정의.

    owner_id가 없으면 기본 제공 검사(data/assessments/*.json), 있으면 상담사가 등록한 검사다.
    """

    __tablename__ = "assessments"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # 예: "phq_a", "gad_7"
    name: Mapped[str] = mapped_column(String(100))
    definition: Mapped[dict] = mapped_column(JSON)
    version: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    visibility: Mapped[str] = mapped_column(String(20), default="builtin")  # builtin | private | shared
    status: Mapped[str] = mapped_column(String(20), default="active")  # draft | active | retired
    license_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    license_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AssessmentRun(Base):
    """검사 실시 한 번. 제출하면 점수와 위기 여부가 채워진다."""

    __tablename__ = "assessment_runs"
    # 접속기록이 번호로 가리키므로 삭제한 번호를 다시 쓰지 않는다
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessments.id"))
    mode: Mapped[str] = mapped_column(String(20))  # paper | onscreen | class
    battery_run_id: Mapped[int | None] = mapped_column(Integer)  # 검사 묶음용. 아직 쓰지 않는다
    # [{"no": 1, "value": 2, "at": "2026-10-21T10:27:10", ...}]
    responses: Mapped[list | None] = mapped_column(EncryptedJSON("assessment_runs.responses"))
    # 산출할 수 없으면 NULL
    total_score: Mapped[int | None] = mapped_column(EncryptedValue("assessment_runs.total_score", int), default=_none)
    # 예: "중간 수준"
    band_label: Mapped[str | None] = mapped_column(
        EncryptedValue("assessment_runs.band_label", str, block=160, grow=True), default=_none
    )
    crisis_flag: Mapped[bool] = mapped_column(
        EncryptedValue("assessment_runs.crisis_flag", bool, nullable=False), default=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    # 학급 실시로 만든 검사일 때만
    session_id: Mapped[int | None] = mapped_column(ForeignKey("class_sessions.id"))

    student: Mapped["Student"] = relationship()
    assessment: Mapped["Assessment"] = relationship()


class RunCode(Base):
    """다른 기기에서 실시할 때 쓰는 1회용 6자리 코드."""

    __tablename__ = "run_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("assessment_runs.id"), unique=True)
    code: Mapped[str] = mapped_column(String(6), index=True)
    # 토큰에 넣는 무작위 값. 코드를 다시 만들면 이전 토큰이 무효가 된다
    key: Mapped[str] = mapped_column(String(32))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    run: Mapped["AssessmentRun"] = relationship()


class ClassSession(Base):
    """학급 실시. 학생은 세션 코드와 출석번호로 참여한다."""

    __tablename__ = "class_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessments.id"))
    school_year: Mapped[int] = mapped_column(Integer)
    grade: Mapped[int] = mapped_column(Integer)
    class_no: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(6), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    assessment: Mapped["Assessment"] = relationship()


class ClassSessionStudent(Base):
    """학급의 일부만 참여할 때 그 학생들. 전체가 참여하면 비어 있다."""

    __tablename__ = "class_session_students"

    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), primary_key=True)


class RiskAlert(Base):
    """위기 알림."""

    __tablename__ = "risk_alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("assessment_runs.id"))
    item_no: Mapped[int | None] = mapped_column(Integer)  # 실시와 문항마다 하나
    source: Mapped[str] = mapped_column(String(30))
    # 예: "PHQ-A 9번 문항 며칠 동안(1점)"
    detail: Mapped[str] = mapped_column(EncryptedValue("risk_alerts.detail", str, block=512, nullable=False, grow=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)  # 확인 전이면 NULL

    student: Mapped["Student"] = relationship()
    run: Mapped["AssessmentRun | None"] = relationship()


class ExternalResult(Base):
    """외부에서 실시한 검사의 결과. MMPI처럼 문항을 옮길 수 없는 검사에 쓴다."""

    __tablename__ = "external_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    test_name: Mapped[str] = mapped_column(String(100))
    administered_at: Mapped[datetime] = mapped_column(DateTime)
    administered_by: Mapped[str | None] = mapped_column(String(100))
    # [{"scale": "D", "t": 71}, ...]
    scores: Mapped[list | None] = mapped_column(EncryptedJSON("external_results.scores"))
    summary: Mapped[str | None] = mapped_column(EncryptedText("external_results.summary"))
    attachment_path: Mapped[str | None] = mapped_column(String(255))
    recorded_by: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DrawingRecord(Base):
    """그림검사(HTP, KFD) 기록. 채점하지 않고 관찰 내용과 그림을 남긴다."""

    __tablename__ = "drawing_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    kind: Mapped[str] = mapped_column(String(4))  # htp | kfd
    tested_on: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int | None] = mapped_column(Integer)
    layout: Mapped[str] = mapped_column(String(10))  # combined | separate | single
    # {"house": "...", "tree": "...", ...}
    inquiry: Mapped[dict | None] = mapped_column(EncryptedJSON("drawing_records.inquiry"))
    # 그린 순서, 지운 곳, 머뭇거린 곳 등
    observation: Mapped[str | None] = mapped_column(EncryptedText("drawing_records.observation"))
    opinion: Mapped[str | None] = mapped_column(EncryptedText("drawing_records.opinion"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)

    images: Mapped[list["DrawingImage"]] = relationship(
        back_populates="record", cascade="all, delete-orphan", order_by="DrawingImage.id"
    )


class DrawingImage(Base):
    """그림검사에 첨부한 그림."""

    __tablename__ = "drawing_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("drawing_records.id"), index=True)
    part: Mapped[str] = mapped_column(String(10))
    content_type: Mapped[str] = mapped_column(String(20))  # image/jpeg | image/png | image/webp
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(EncryptedBytes("drawing_images.data"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    record: Mapped["DrawingRecord"] = relationship(back_populates="images")


class ScheduleItem(Base):
    """상담 일정."""

    __tablename__ = "schedule_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    # 학급 검사, 회의처럼 학생이 없는 일정이면 NULL
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"))
    kind: Mapped[str] = mapped_column(String(20))  # student | program | admin | other
    relation: Mapped[str | None] = mapped_column(String(10))  # student | guardian | teacher | other
    title: Mapped[str | None] = mapped_column(EncryptedText("schedule_items.title"))
    assessment_id: Mapped[str | None] = mapped_column(ForeignKey("assessments.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(EncryptedText("schedule_items.note"))
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned | done | cancelled
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    # 학생 없는 일정을 나이스에 올릴 때 쓰는 칸
    neis_group: Mapped[str | None] = mapped_column(String(20))
    neis_type: Mapped[str | None] = mapped_column(String(64))
    minutes: Mapped[int | None] = mapped_column(Integer)
    headcount: Mapped[int | None] = mapped_column(Integer)
    neis_line: Mapped[str | None] = mapped_column(EncryptedText("schedule_items.neis_line"))
    neis_title: Mapped[str | None] = mapped_column(String(12))
    neis_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | retest_rule
    source_run_id: Mapped[int | None] = mapped_column(ForeignKey("assessment_runs.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    student: Mapped["Student | None"] = relationship()
    assessment: Mapped["Assessment | None"] = relationship()
    log: Mapped["SessionNote | None"] = relationship(back_populates="schedule", uselist=False)


class FormTemplate(Base):
    """상담사가 고친 문서 양식."""

    __tablename__ = "form_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), unique=True)  # ledger | record | certificate
    spec: Mapped[str] = mapped_column(Text)  # 제목, 칸, 문구를 담은 JSON
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)

    editor: Mapped["Counselor | None"] = relationship()


class SchoolSetting(Base):
    """학교 설정. 한 줄만 둔다(id = 1)."""

    __tablename__ = "school_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), default="")
    wee: Mapped[str] = mapped_column(String(10), default="Wee클래스")  # Wee클래스 | Wee센터
    second_term_from: Mapped[str] = mapped_column(String(5), default="09-01")  # 'MM-DD'
    periods: Mapped[str] = mapped_column(Text)  # ["09:00", ...]
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)

    editor: Mapped["Counselor | None"] = relationship()


class SchoolSeal(Base):
    """학교 직인 그림. 한 줄만 둔다(id = 1)."""

    __tablename__ = "school_seals"

    id: Mapped[int] = mapped_column(primary_key=True)
    content_type: Mapped[str] = mapped_column(String(20))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(EncryptedBytes("school_seals.data"))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime)

    uploader: Mapped["Counselor | None"] = relationship()


class Memo(Base):
    """대시보드의 메모."""

    __tablename__ = "memos"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    content: Mapped[str] = mapped_column(EncryptedText("memos.content"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
