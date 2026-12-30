"""한국 시간과 학년도."""

from datetime import date, datetime, timedelta, timezone

# 서머타임이 없어 고정 오프셋으로 충분하고, zoneinfo는 Windows에서 tzdata를 따로 설치해야 한다
KST = timezone(timedelta(hours=9), "KST")


def now_kst() -> datetime:
    """현재 한국 시각 (시간대 정보 없이)."""
    return datetime.now(KST).replace(tzinfo=None, microsecond=0)


SCHOOL_YEAR_STARTS = 3


def school_year_of(day: date) -> int:
    """학년도. 1월과 2월은 전년도에 속한다."""
    return day.year if day.month >= SCHOOL_YEAR_STARTS else day.year - 1


def current_school_year() -> int:
    return school_year_of(now_kst().date())


def age_on(birth: date, on: date) -> int:
    """만 나이."""
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))
