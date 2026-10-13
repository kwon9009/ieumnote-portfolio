"""케이스 스키마"""
from datetime import datetime

from pydantic import BaseModel

from .note import NoteOut
from .student import StudentBrief

class CaseDetail(BaseModel):
    """케이스 상세: 케이스 정보 + 학생 + 상담일지 목록(최신순)."""
    id: int
    status: str     # open | monitoring | closed
    risk_level: str  # crisis | elevated | watch | none
    opened_at: datetime
    closed_at: datetime | None
    summary: str | None
    student: StudentBrief
    notes: list[NoteOut]  # 최근 회기가 맨 위로 오도록 정렬
