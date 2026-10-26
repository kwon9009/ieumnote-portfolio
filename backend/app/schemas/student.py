"""학생 관련 주소가 밖으로 내보내는 데이터 스키마 정의"""
from datetime import datetime

from pydantic import BaseModel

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


class StudentWithCase(StudentBrief):
    """결과 화면 머리의 학생: 가장 최근 케이스 번호를 같이 — 학생 코드를 누르면 케이스로 (없으면 학생 화면으로) (4-4)."""
    case_id: int | None
