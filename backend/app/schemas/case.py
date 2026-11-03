"""케이스 스키마"""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from .note import NoteOut
from .student import StudentBrief

# 한 줄 요약(접수 사유 · 종결 요약): 앞뒤 공백을 지우고 500자까지
Summary = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class Formulation(BaseModel):
    """사례개념화 (결정 65, 다른 상담 도구의 아홉 칸). 비워 둬도 되고 채운 칸만 남긴다."""
    personal: Long | None = None     # 인적사항
    route: Long | None = None        # 상담 신청경위
    presenting: Long | None = None   # 주 호소 문제
    prior: Long | None = None        # 이전 상담 경험
    family: Long | None = None       # 가족관계
    impression: Long | None = None   # 인상 및 행동특성
    tests: Long | None = None        # 심리검사 주요해석
    strengths: Long | None = None    # 내담자 강점 및 자원
    goals: Long | None = None        # 상담목표와 전략
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class Formulation(BaseModel):
    """사례개념화 (결정 65, 다른 상담 도구의 아홉 칸). 비워 둬도 되고 채운 칸만 남긴다."""
    personal: Long | None = None     # 인적사항
    route: Long | None = None        # 상담 신청경위
    presenting: Long | None = None   # 주 호소 문제
    prior: Long | None = None        # 이전 상담 경험
    family: Long | None = None       # 가족관계
    impression: Long | None = None   # 인상 및 행동특성
    tests: Long | None = None        # 심리검사 주요해석
    strengths: Long | None = None    # 내담자 강점 및 자원
    goals: Long | None = None        # 상담목표와 전략


class CaseCreate(BaseModel):
    """접수(새 케이스)할 때 받는 모양 (4-5). 학생은 주소에서, 상담사는 토큰에서, 접수 시각은 서버가 정한다."""
    summary: Summary | None = None  # 접수 사유 · 메모 (선택)


class CaseUpdate(BaseModel):
    """케이스 고치기 (4-5): 위험도 · 상태 · 요약. 전부 선택 — 보낸 칸만 바뀐다. 상태를 closed로 보내면 종결(종결 시각은 서버가 찍는다)."""
    risk_level: Literal["none", "watch", "elevated", "crisis"] | None = None
    status: Literal["open", "monitoring", "closed"] | None = None
    summary: Summary | None = None  # null은 '안 바꿈', 비우려면 ""
    formulation: Formulation | None = None  # 사례개념화 — 보낸 칸 묶음을 통째로 저장(빈 칸은 뺀다)
    formulation: Formulation | None = None  # 사례개념화 — 보낸 칸 묶음을 통째로 저장(빈 칸은 뺀다)

class CaseDetail(BaseModel):
    """케이스 상세: 케이스 정보 + 학생 + 상담일지 목록(최신순)."""
    id: int
    status: str     # open | monitoring | closed
    risk_level: str  # crisis | elevated | watch | none
    opened_at: datetime
    closed_at: datetime | None
    summary: str | None
    case_no: str | None = None  # 고유번호 (결정 65)
    formulation: Formulation | None = None  # 사례개념화
    student: StudentBrief
    notes: list[NoteOut]  # 최근 회기가 맨 위로 오도록 정렬 — 살아 있는 일지만
    discarded_notes: list[NoteOut]  # 지운 일지(폐기 대기, P5-5) — 최근에 지운 것이 위. 되살릴 수 있다
