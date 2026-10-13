"""테이블 모델 — backend/db-schema.sql의 P1 범위(상담사·학생·케이스·상담일지)를 코드로 옮긴 것.

원칙 두 가지가 코드에 그대로 박혀 있다:
  1) students에는 실명이 없다. display_code(가명)만 있다.
  2) 위험 수준(risk_level)은 케이스에 붙는다 — 학생이라는 사람이 아니라 '지금 이 시기'의 상태.
검사 관련 테이블(assessments 등)은 P2에서 추가한다.
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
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
    counselor_id: Mapped[int] = mapped_column(ForeignKey("counselors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    counselor: Mapped["Counselor"] = relationship(back_populates="students")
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
