import json
from datetime import date

import pytest

from app.services import holidays
from app.services.holidays import holiday_table, holidays_between, holidays_of

# 2026년 월력요항(우주항공청공고 제2025-0044호)의 관공서의 공휴일에,
# 이후 규정이 개정되어(대통령령 제36290호) 공휴일이 된 노동절과 제헌절을 더했다
OFFICIAL_2026 = {
    "2026-01-01": "신정",
    "2026-02-16": "",
    "2026-02-17": "설날",
    "2026-02-18": "",
    "2026-03-01": "삼일절",
    "2026-03-02": "대체 휴일",
    "2026-05-01": "노동절",
    "2026-05-05": "어린이날",
    "2026-05-24": "부처님 오신 날",
    "2026-05-25": "대체 휴일",
    "2026-06-03": "2026 지방선거",
    "2026-06-06": "현충일",
    "2026-07-17": "제헌절",
    "2026-08-15": "광복절",
    "2026-08-17": "대체 휴일",
    "2026-09-24": "",
    "2026-09-25": "추석",
    "2026-09-26": "",
    "2026-10-03": "개천절",
    "2026-10-05": "대체 휴일",
    "2026-10-09": "한글날",
    "2026-12-25": "성탄절",
}
# 2027년 월력요항(우주항공청공고 제2026-0078호)의 관공서의 공휴일
OFFICIAL_2027 = {
    "2027-01-01": "신정",
    "2027-02-06": "",
    "2027-02-07": "설날",
    "2027-02-08": "",
    "2027-02-09": "대체 휴일",
    "2027-03-01": "삼일절",
    "2027-05-01": "노동절",
    "2027-05-03": "대체 휴일",
    "2027-05-05": "어린이날",
    "2027-05-13": "부처님 오신 날",
    "2027-06-06": "현충일",
    "2027-07-17": "제헌절",
    "2027-07-19": "대체 휴일",
    "2027-08-15": "광복절",
    "2027-08-16": "대체 휴일",
    "2027-09-14": "",
    "2027-09-15": "추석",
    "2027-09-16": "",
    "2027-10-03": "개천절",
    "2027-10-04": "대체 휴일",
    "2027-10-09": "한글날",
    "2027-10-11": "대체 휴일",
    "2027-12-25": "성탄절",
    "2027-12-27": "대체 휴일",
}
OFFICIAL = {2026: OFFICIAL_2026, 2027: OFFICIAL_2027}


def named(year):
    return {day.isoformat(): name for day, name in holidays_of(year).items()}


@pytest.mark.parametrize("year", sorted(OFFICIAL))
def test_official_years_match_the_almanac(year):
    assert named(year) == OFFICIAL[year]


def test_every_year_checked_against_the_almanac_has_its_table_here():
    table = holiday_table()
    assert sorted(OFFICIAL) == list(range(min(int(year) for year in table["lunar"]), table["official_through"] + 1))
    assert not any(key.startswith("_") for key in table)


def test_weekday_overlap_gives_one_substitute_day():
    days = named(2028)
    assert days["2028-10-02"] == ""
    assert days["2028-10-04"] == ""
    assert days["2028-10-03"] == "추석, 개천절"
    assert days["2028-10-05"] == "대체 휴일"
    assert [day for day, name in days.items() if name == "대체 휴일"] == ["2028-10-05"]


def test_substitutes_on_the_same_day_take_the_next_free_day_too():
    assert {day: name for day, name in named(2036).items() if day > "2036-10-05" and day < "2036-10-09"} == {
        "2036-10-06": "대체 휴일",
        "2036-10-07": "대체 휴일",
    }
    days = named(2039)
    assert days["2039-05-02"] == "대체 휴일"
    assert days["2039-05-03"] == "대체 휴일"
    assert days["2039-10-04"] == "대체 휴일"
    assert days["2039-10-05"] == "대체 휴일"


def test_substitutes_fall_on_free_weekdays_and_no_weekend_day_holds_two_holidays():
    for year in sorted(int(key) for key in holiday_table()["lunar"]):
        days = holidays_of(year)
        assert len(days) >= 17, year
        for day, name in days.items():
            if name == "대체 휴일":
                assert day.weekday() < 5, (day, name)
            if "," in name:
                assert day.weekday() < 5, (day, name)


def test_years_outside_the_table_show_nothing():
    assert holidays_of(2025) == {}
    assert holidays_of(2041) == {}
    assert holidays_between(date(2025, 12, 1), date(2026, 1, 31)) == [(date(2026, 1, 1), "신정")]


def test_a_date_written_in_the_wrong_year_stops_the_server(tmp_path, monkeypatch):
    wrong = tmp_path / "holidays.json"
    wrong.write_text(
        json.dumps(
            {
                "official_through": 2026,
                "once": [],
                "lunar": {"2026": {"seollal": "2027-02-07", "buddha": "2026-05-24", "chuseok": "2026-09-25"}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(holidays, "HOLIDAY_FILE", wrong)
    holiday_table.cache_clear()
    holidays_of.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="그 해가 아닙니다"):
            holidays_of(2026)
    finally:
        holiday_table.cache_clear()
        holidays_of.cache_clear()


def test_holidays_api_gives_the_days_in_range(client, login_as):
    assert client.get("/api/holidays", params={"from": "2026-09-28", "to": "2026-11-08"}).status_code == 401
    me = login_as("test@school.kr")
    rows = client.get("/api/holidays", params={"from": "2026-09-28", "to": "2026-11-08"}, headers=me).json()
    assert rows == [
        {"date": "2026-10-03", "name": "개천절"},
        {"date": "2026-10-05", "name": "대체 휴일"},
        {"date": "2026-10-09", "name": "한글날"},
    ]
    edge = client.get("/api/holidays", params={"from": "2026-12-25", "to": "2026-12-25"}, headers=me).json()
    assert edge == [{"date": "2026-12-25", "name": "성탄절"}]
    seollal = client.get("/api/holidays", params={"from": "2026-02-16", "to": "2026-02-18"}, headers=me).json()
    assert seollal == [
        {"date": "2026-02-16", "name": ""},
        {"date": "2026-02-17", "name": "설날"},
        {"date": "2026-02-18", "name": ""},
    ]
    assert client.get("/api/holidays", params={"from": "2026-11-01", "to": "2026-11-30"}, headers=me).json() == []
    assert client.get("/api/holidays", params={"from": "2026-01-01", "to": "2026-12-31"}, headers=me).status_code == 422
    assert client.get("/api/holidays", params={"from": "2026-10-09", "to": "2026-10-03"}, headers=me).status_code == 422
