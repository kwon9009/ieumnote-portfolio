"""테이블 모델 — backend/db-schema.sql의 P1 범위(상담사·학생·케이스·상담일지)를 코드로 옮긴 것.

원칙 두 가지가 코드에 그대로 박혀 있다:
  1) students에는 실명이 없다. display_code(가명)만 있다.
  2) 위험 수준(risk_level)은 케이스에 붙는다 — 학생이라는 사람이 아니라 '지금 이 시기'의 상태.
검사 관련 표(검사 정의 · 실시 기록 · 위기 알림 · 외부 검사 결과)는 P2 2-1에서 더함.

"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Counselor(Base):
    __tablename__ = "counselors"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))  # 비밀번호 원문은 어디에도 저장하지 않는다
    name: Mapped[str] = mapped_column(String(50))
    role: Mapped[str] = mapped_column(String(20), default="counselor")  # counselor | admin
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    students: Mapped[list["Student"]] = relationship(back_populates="counselor")


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_code: Mapped[str] = mapped_column(String(30), unique=True)  # 예: "중2-A-07"
    grade: Mapped[int | None] = mapped_column(Integer)
    counselor_id: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))       # 비어 있으면 "담당 없음"
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    counselor: Mapped["Counselor | None"] = relationship(back_populates="students")
    cases: Mapped[list["Case"]] = relationship(back_populates="student")


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)  # NULL = 진행 중
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | monitoring | closed
    risk_level: Mapped[str] = mapped_column(String(20), default="none")  # none | watch | elevated | crisis
    summary: Mapped[str | None] = mapped_column(Text)

    student: Mapped["Student"] = relationship(back_populates="cases")
    notes: Mapped[list["SessionNote"]] = relationship(
        back_populates="case", order_by="SessionNote.held_at.desc()"
    )  # 최근 회기가 맨 위로 오도록 정렬


class SessionNote(Base):
    __tablename__ = "session_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    held_at: Mapped[datetime] = mapped_column(DateTime)  # 상담한 날짜·시각
    content: Mapped[str] = mapped_column(Text)  # 회기 내용 — 민감정보, 실서비스에선 암호화 대상
    next_plan: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    case: Mapped["Case"] = relationship(back_populates="notes")

class AuditLog(Base):
    """민감정보 열람 기록 - 누가, 언제, 무엇을 봤는가 (backend/db-schema.sql의 audit_logs 테이블)
    설계 원칙 "사람의 확인 행위를 데이터로 남긴다"의 첫 구현. 남기기만 하고, 고치거나 지우는 주소는 일부러 만들지 않는다.
    """
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))  # 누가
    action: Mapped[str] = mapped_column(String(30))  # 무엇을 했나: view_case | view_run(검사 결과, 2-4 ③) — 나중에 export 등
    target_type: Mapped[str] = mapped_column(String(30))  # 무엇에: case | run
    target_id: Mapped[int] = mapped_column(Integer)  # 어느 것에: 케이스 번호 · 검사 실시 번호
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())  # 언제 - DB가 채운다 (SQLite는 UTC)s

    
# ----- P2 검사 모듈 --------------------------
class Assessment(Base):
    """검사 정의 - 2계층 구조.
    
    기본 제공(owner_id 없음): 사용 조건을 확인한 공개 검사. data/assessments/*.json에서 불러온다(2-3).
    등록 검사(owner_id 있음): 자격, 사용권을 가진 상담사가 직접 등록한다 (나중에)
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

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessments.id"))
    mode: Mapped[str] = mapped_column(String(20))   # paper(A 종이 후 입력) | onscreen(B 1:1 화면) | class(C 학급) - 결정 5
    battery_run_id: Mapped[int | None] = mapped_column(Integer)     # 여러 검사를 묶어 실시할 때의 묶음 번호. 현재는 비워둠 (결정 6)
    responses: Mapped[list | None] = mapped_column(JSON)    # 문항마다 저장(2-4 ②). [{"no": 1, "value": 2, "at": "2026-10-21T10:27:10", "note": "...", "history": [{"value": 3, "at": "..."}]}, {"no": 9, "skipped": true, "at": "..."}] — history는 바뀌기 전 답
    total_score: Mapped[int | None] = mapped_column(Integer)  # 제출하면 채점 엔진이 채운다. 건너뛴 문항이 있으면 비어 있음(산출 불가)
    band_label: Mapped[str | None] = mapped_column(String(50))  # "중간 수준" 등. 총점이 없으면 비어 있음
    crisis_flag: Mapped[bool] = mapped_column(Boolean, default=False)   # 위기 규칙이 걸렸는가
    started_at: Mapped[datetime] = mapped_column(DateTime)  # 한국 시간 - 주소(API)에서 채운다
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)  # 비어 있으면 아직 제출 전

    student: Mapped["Student"] = relationship()  # 누구의 검사인가 — '내 학생의 검사인가' 확인에 쓴다
    assessment: Mapped["Assessment"] = relationship()  # 무슨 검사인가 — 문항 · 채점 규칙을 여기서 읽는다

class RiskAlert(Base):
    """위기 알림. "알림이 갔는가"(created_at)와 "사람이 확인했는가(acknowledged_*)를 따로 남긴다 - 확인 처리는 P4 4-2."""
    __tablename__ = "risk_alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("assessment_runs.id"))    # 어느 검사 실시에서 나왔나 (검사 밖의 신호면 비움)
    item_no: Mapped[int | None] = mapped_column(Integer)  # 어느 문항에서 나왔나 — 같은 실시의 같은 문항은 알림 한 번 (2-4 ②)
    source: Mapped[str] = mapped_column(String(30))  # "assessment_item"(위기 응답) | "crisis_item_skipped"(위기 문항 건너뜀) | "keyword_gate" | "classifier"
    detail: Mapped[str] = mapped_column(Text)   # 무엇이 걸렸나 (예: "PHQ-A 9번 문항 2점")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())  # 알림이 생성된 시각
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("counselors.id"))  # 누가 확인했나
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)  # 비어 있으면 아직 아무도 확인 안 함

class ExternalResult(Base):
    """밖에서 실시한 검사의 결과만 기록한다 (MMPI처럼 문항 전산 입력이 금지된 검사). 검사지 · 문항은 저장하지 않는다."""
    __tablename__ = "external_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    test_name: Mapped[str] = mapped_column(String(100))  # 'MMPI-A' 등
    administered_at: Mapped[datetime] = mapped_column(DateTime)  # 실시일
    administered_by: Mapped[str | None] = mapped_column(String(100))  # 실시 기관 · 플랫폼
    scores: Mapped[list | None] = mapped_column(JSON)  # [{"scale": "D", "t": 71}, ...]
    summary: Mapped[str | None] = mapped_column(Text)  # 해석 요약 — 민감정보, 실서비스에선 암호화 대상
    attachment_path: Mapped[str | None] = mapped_column(String(255))  # 결과지 파일 위치 (나중에, 암호화 저장)
    recorded_by: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
