"""대시보드 스키마 (P4 4-1) — 로그인하면 오늘 먼저 볼 것 한 묶음."""
from datetime import date

from pydantic import BaseModel

from .alert import AlertRowOut  # 알림 한 줄 — 머리말 알림 창(F2)과 같은 모양
from .memo import MemoOut
from .schedule import ScheduleItemOut  # 일정 한 건 — 일정 주소와 같은 모양 (4-6)
from .student import StudentBrief, StudentListItem


class DashboardStudentRow(StudentListItem):
    """담당 학생 한 줄 — 학생 목록과 같은 줄(services/student_rows): 최근 케이스 · 최근 검사 · 최근 상담 · 다음 일정, 위험도순 (4-4)."""


class CrisisBanner(BaseModel):
    """맨 위 붉은 띠: 아직 확인하지 않은 위기 알림 중 가장 최근 1건 + '외 N건'. 없으면 띠도 없다."""
    alert: AlertRowOut
    more: int


class DashboardCounts(BaseModel):
    """홈의 수 — 표 위 관심군 수 넷(F4-3)과 머리말 알림 폴링용 둘. 머리의 담당 수 · 진행 중 케이스 · 이번 주 상담 · 재검사 예정은 F4-3 사용자 리뷰에서 뺐다."""
    suicide_outside: int  # 진행 중 케이스가 없는 내 학생 중 자살위험 — 표에서 진행 중 바로 뒤로 앞당긴 줄 (F4-2)
    priority_outside: int  # 같은 자리의 우선관리군(자살위험이 아닌)
    unassigned_suicide: int  # 담당 없는 학생 중 자살위험 — 학생 목록 '담당 없음' 칩과 같은 계산(count_free), 누구인지 없이 수만 (F4-3)
    unassigned_priority: int  # 담당 없는 학생 중 우선관리군(자살위험이 아닌) — 둘째 묶음의 '우선관리군'과 같은 뜻
    unacked_alerts: int  # 아직 확인하지 않은 알림 전체 수 (내역의 20건 제한과 무관 — '미확인 N' 배지)
    newest_unacked_id: int | None  # 가장 최근 미확인 알림의 번호 — 폴링(/alerts/pending)과 비교해 변화를 알아챈다


class DashboardOut(BaseModel):
    today: date  # 한국 날짜 — 화면이 '오늘 · 내일'을 나누고 요일을 적는 기준
    counts: DashboardCounts
    banner: CrisisBanner | None
    students: list[DashboardStudentRow]
    alerts: list[AlertRowOut]  # 최근 것부터, 최대 20건 — 전체는 머리말 알림 창(F2)
    overdue: list[ScheduleItemOut]  # 지난 일정 — 학생 일정, 오늘 0시 전 · 2주 안, 아직 예정(4-7) + 오늘 완료한 것(status done — 홈에서 흐리게 남는다, F1)
    schedule: list[ScheduleItemOut]  # 오늘 · 내일, 시각순 — 홈은 오늘만 줄로, 내일은 수만 센다 (F1)
    later: list[ScheduleItemOut]  # 모레부터 앞으로 잡힌 것 전부(취소 빼고), 시각순 — 홈은 '이번 주 남은 일정' 수만 센다 (F1)
    memos: list[MemoOut]  # 아직 안 한 것부터(오래된 순), 그다음 끝낸 것(최근 순)
