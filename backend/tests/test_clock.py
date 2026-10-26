"""한국 시간 도우미 — 학년도 경계 (4-9)."""
from datetime import date

from app.core.clock import school_year_of


def test_school_year_starts_on_march_first():
    """학년도는 3월 1일에 바뀐다 — 2월까지는 전년도."""
    assert [school_year_of(date(2026, 2, 28)), school_year_of(date(2026, 3, 1)), school_year_of(date(2027, 1, 15))] == [2025, 2026, 2026]
