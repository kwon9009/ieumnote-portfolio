from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from .note import NoteOut
from .student import StudentBrief

Summary = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class Formulation(BaseModel):
    """사례개념화. 채운 칸만 저장한다."""

    personal: Long | None = None  # 인적사항
    route: Long | None = None  # 상담 신청경위
    presenting: Long | None = None  # 주 호소 문제
    prior: Long | None = None  # 이전 상담 경험
    family: Long | None = None  # 가족관계
    impression: Long | None = None  # 인상 및 행동특성
    tests: Long | None = None  # 심리검사 주요해석
    strengths: Long | None = None  # 내담자 강점 및 자원
    goals: Long | None = None  # 상담목표와 전략


class CaseCreate(BaseModel):
    summary: Summary | None = None  # 접수 사유


class CaseUpdate(BaseModel):
    """보낸 칸만 바뀐다. status를 closed로 보내면 종결한다."""

    risk_level: Literal["none", "watch", "elevated", "crisis"] | None = None
    status: Literal["open", "monitoring", "closed"] | None = None
    summary: Summary | None = None  # null이면 그대로 두고, ""이면 비운다
    formulation: Formulation | None = None


class CaseDetail(BaseModel):
    id: int
    status: str  # open | monitoring | closed
    risk_level: str  # crisis | elevated | watch | none
    opened_at: datetime
    closed_at: datetime | None
    summary: str | None
    case_no: str | None = None
    formulation: Formulation | None = None
    student: StudentBrief
    notes: list[NoteOut]
    discarded_notes: list[NoteOut]  # 지운 일지(폐기 대기)
