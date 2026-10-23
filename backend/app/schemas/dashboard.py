"""대시보드 스키마 (P4 4-1) — 로그인하면 오늘 먼저 볼 것 한 묶음."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from .memo import MemoOut
from .student import CaseSummary, StudentBrief


class LatestRunOut(BaseModel):
    """학생 표의 '최근 검사' 칸 — 가장 최근에 시작한 검사. 제출 전이면 점수가 비어 있다."""
    id: int
    assessment_name: str  # 예: "PHQ-A"
    total_score: int | None
    max_score: int
    band_label: str | None
    started_at: datetime
    finished_at: datetime | None


class DashboardStudentRow(BaseModel):
    """담당 학생 한 줄 — 위험도순. 학생 목록(1-2)과 같은 순서에 최근 검사 · 마지막 상담 · 다음 일정을 더한 것."""
    id: int
    display_code: str
    grade: int | None
    latest_case: CaseSummary | None
    latest_run: LatestRunOut | None
    last_note_at: datetime | None  # 가장 최근 상담일지의 상담 일시 (케이스 전체에서)
    next_schedule_at: datetime | None  # 앞으로 잡힌 가장 가까운 일정


class DashboardAlertOut(BaseModel):
    """알림 내역 한 줄. 상태(level)는 결과 화면과 같은 계산 (services/run_summary.alert_out)."""
    id: int
    student_id: int
    display_code: str
    run_id: int | None
    item_no: int | None
    source: str
    level: Literal["crisis", "check"]
    answer_changed: bool
    detail: str
    created_at: datetime
    acknowledged_by_name: str | None  # 확인한 상담사 이름 (아직이면 비어 있음)
    acknowledged_at: datetime | None


class CrisisBanner(BaseModel):
    """맨 위 붉은 띠: 아직 확인하지 않은 위기 알림 중 가장 최근 1건 + '외 N건'. 없으면 띠도 없다."""
    alert: DashboardAlertOut
    more: int


class ScheduleItemOut(BaseModel):
    """일정 한 건 (오늘 · 내일)."""
    id: int
    kind: str  # counseling | guardian | retest | class_test | meeting | other
    title: str | None
    student: StudentBrief | None
    assessment_name: str | None
    starts_at: datetime
    ends_at: datetime | None
    note: str | None
    status: str  # planned | done (cancelled는 보내지 않는다)
    source: str  # manual | retest_rule


class DashboardCounts(BaseModel):
    students: int  # 담당 학생
    open_cases: int  # 진행 중 케이스 (open · monitoring)
    week_sessions: int  # 이번 주(월~일) 상담 일정 (개인상담 · 보호자 상담, 취소 제외)
    retests_planned: int  # 오늘 이후 예정된 재검사
    unacked_alerts: int  # 아직 확인하지 않은 알림 전체 수 (내역의 20건 제한과 무관 — '미확인 N' 배지)
    newest_unacked_id: int | None  # 가장 최근 미확인 알림의 번호 — 폴링(/alerts/pending)과 비교해 변화를 알아챈다


class DashboardOut(BaseModel):
    today: date  # 한국 날짜 — 화면이 '오늘 · 내일'을 나누고 요일을 적는 기준
    counts: DashboardCounts
    banner: CrisisBanner | None
    students: list[DashboardStudentRow]
    alerts: list[DashboardAlertOut]  # 최근 것부터, 최대 20건
    schedule: list[ScheduleItemOut]  # 오늘 · 내일, 시각순
    memos: list[MemoOut]  # 아직 안 한 것부터(오래된 순), 그다음 끝낸 것(최근 순)
