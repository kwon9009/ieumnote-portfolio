"""학생 관련 주소가 밖으로 내보내는 데이터 스키마 정의"""
from datetime import datetime

from pydantic import BaseModel

class CaseSummary(BaseModel):
    """학생 목록에 함께 싣는 '가장 최근 케이스' 요약"""
    id: int
    status: str     # open | monitoring | closed
    risk_level: str  # crisis | elevated | watch | none
    opened_at: datetime

class StudentListItem(BaseModel):
    """학생 목록의 한 줄. 케이스가 한 번도 없던 학생은 latest_case가 null."""
    id: int
    display_code: str
    grade: int | None
    latest_case: CaseSummary | None  # 케이스가 한 번도 없던 학생은 null

class StudentBrief(BaseModel):
    """다른 모양 안에 함께 싣는 학생 기본 정보 (케이스 상세 등)."""
    id: int
    display_code: str
    grade: int | None
