from datetime import date

from app.core.clock import school_year_of


def test_school_year_starts_on_march_first():
    assert [school_year_of(date(2026, 2, 28)), school_year_of(date(2026, 3, 1)), school_year_of(date(2027, 1, 15))] == [
        2025,
        2026,
        2026,
    ]
