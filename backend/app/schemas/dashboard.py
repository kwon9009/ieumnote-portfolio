from datetime import date

from pydantic import BaseModel

from .alert import AlertRowOut
from .memo import MemoOut
from .schedule import ScheduleItemOut
from .student import StudentListItem


class DashboardStudentRow(StudentListItem):
    pass


class CrisisBanner(BaseModel):
    """확인하지 않은 위기 알림 가운데 가장 최근 것과 나머지 수."""

    alert: AlertRowOut
    more: int


class DashboardCounts(BaseModel):
    suicide_outside: int  # 진행 중인 케이스가 없는 자살위험 학생
    priority_outside: int  # 진행 중인 케이스가 없는 우선관리군 학생
    unacked_alerts: int
    newest_unacked_id: int | None  # 폴링한 값과 비교한다


class DashboardOut(BaseModel):
    today: date
    counts: DashboardCounts
    banner: CrisisBanner | None
    students: list[DashboardStudentRow]
    alerts: list[AlertRowOut]  # 최근 20건
    overdue: list[ScheduleItemOut]  # 지났는데 아직 예정인 일정과 오늘 완료한 일정
    schedule: list[ScheduleItemOut]  # 오늘과 내일
    later: list[ScheduleItemOut]  # 모레부터
    memos: list[MemoOut]
