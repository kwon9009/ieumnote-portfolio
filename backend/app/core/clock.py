"""한국 시간 — 사람이 보는 시각(검사 시작 · 제출 등)을 서버가 정할 때 쓴다.

DB엔 한국 시간을 시간대 표시 없이 넣는다 (DEV_FLOW 2026-10-13 결정 "시각은 한국 시간, 시간대 표시 없이").
"""
from datetime import date, datetime, timedelta, timezone

# 한국은 서머타임이 없어서 '+9시간 고정'으로 충분하다.
# zoneinfo("Asia/Seoul")는 윈도우에선 tzdata 패키지를 따로 깔아야 해서 쓰지 않는다
KST = timezone(timedelta(hours=9), "KST")


def now_kst() -> datetime:
    """지금 한국 시각 (초 단위까지, 시간대 표시 없음)."""
    return datetime.now(KST).replace(tzinfo=None, microsecond=0)


SCHOOL_YEAR_STARTS = 3  # 학년도는 3월 1일에 시작한다 (4-9)


def school_year_of(day: date) -> int:
    """그 날이 속한 학년도 — 1 · 2월은 전년도 학년도 (2027-02-10 → 2026학년도)."""
    return day.year if day.month >= SCHOOL_YEAR_STARTS else day.year - 1


def current_school_year() -> int:
    return school_year_of(now_kst().date())
