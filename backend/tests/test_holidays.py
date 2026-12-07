# test_holidays.py : 달력의 공휴일 (F25-c, 결정 144)
import json
from datetime import date

import pytest

from app.services import holidays
from app.services.holidays import holiday_table, holidays_between, holidays_of

# 2026년 월력요항(우주항공청공고 제2025-0044호, 2025년 06월 30일)의 '관공서의 공휴일' 표의 스무 날에,
# 그 뒤 「관공서의 공휴일에 관한 규정」 개정(대통령령 제36290호, 2026. 4. 30.)으로 공휴일이 된 노동절과 제헌절을 더했다.
# 날짜는 그 표 그대로이고 이름은 화면에 적는 이름이다. 이름은 네이버 달력과 같게 적는다(요구 사항 2026-12-07): 신정, 성탄절, 대체 휴일,
# 설날과 추석의 앞뒤 날은 이름이 빈 글자. 아래 두 해의 날짜와 이름은 2026-12-07에 네이버 검색의 달력 화면에서 읽은 것과 하나씩 같다
OFFICIAL_2026 = {
    "2026-01-01": "신정",
    "2026-02-16": "", "2026-02-17": "설날", "2026-02-18": "",
    "2026-03-01": "삼일절", "2026-03-02": "대체 휴일",
    "2026-05-01": "노동절",
    "2026-05-05": "어린이날",
    "2026-05-24": "부처님 오신 날", "2026-05-25": "대체 휴일",
    "2026-06-03": "2026 지방선거",
    "2026-06-06": "현충일",
    "2026-07-17": "제헌절",
    "2026-08-15": "광복절", "2026-08-17": "대체 휴일",
    "2026-09-24": "", "2026-09-25": "추석", "2026-09-26": "",
    "2026-10-03": "개천절", "2026-10-05": "대체 휴일",
    "2026-10-09": "한글날",
    "2026-12-25": "성탄절",
}
# 2027년 월력요항(우주항공청공고 제2026-0078호, 2026년 06월 29일)의 '관공서의 공휴일' 표 그대로(스물네 날)
OFFICIAL_2027 = {
    "2027-01-01": "신정",
    "2027-02-06": "", "2027-02-07": "설날", "2027-02-08": "", "2027-02-09": "대체 휴일",
    "2027-03-01": "삼일절",
    "2027-05-01": "노동절", "2027-05-03": "대체 휴일",
    "2027-05-05": "어린이날",
    "2027-05-13": "부처님 오신 날",
    "2027-06-06": "현충일",
    "2027-07-17": "제헌절", "2027-07-19": "대체 휴일",
    "2027-08-15": "광복절", "2027-08-16": "대체 휴일",
    "2027-09-14": "", "2027-09-15": "추석", "2027-09-16": "",
    "2027-10-03": "개천절", "2027-10-04": "대체 휴일",
    "2027-10-09": "한글날", "2027-10-11": "대체 휴일",
    "2027-12-25": "성탄절", "2027-12-27": "대체 휴일",
}
OFFICIAL = {2026: OFFICIAL_2026, 2027: OFFICIAL_2027}


def named(year):
    return {day.isoformat(): name for day, name in holidays_of(year).items()}


@pytest.mark.parametrize("year", sorted(OFFICIAL))
def test_official_years_match_the_almanac(year):
    """월력요항이 나온 해는 계산한 표가 그 표와 날짜 하나까지 같다. 토요일의 현충일과 추석 다음 날에 대체공휴일이 없는 것,
    일요일의 설날에 대체공휴일이 하루 붙는 것도 이 표에 들어 있다"""
    assert named(year) == OFFICIAL[year]


def test_every_year_checked_against_the_almanac_has_its_table_here():
    """자료 파일의 official_through까지는 이 파일에 월력요항의 표가 있어야 한다. 값만 올리고 대조를 건너뛰지 않게"""
    table = holiday_table()
    assert sorted(OFFICIAL) == list(range(min(int(year) for year in table["lunar"]), table["official_through"] + 1))
    assert not any(key.startswith("_") for key in table)


def test_weekday_overlap_gives_one_substitute_day():
    """평일에 두 공휴일이 겹치면(제3조 제1항 제3호) 그 연휴 다음의 첫 번째 비공휴일 하루가 대체공휴일이다.
    2028년: 추석(10월 3일 화요일)이 개천절과 겹친다. 연휴가 10월 4일까지라 10월 5일"""
    days = named(2028)
    assert days["2028-10-02"] == "" and days["2028-10-04"] == ""   # 추석의 앞뒤 날은 이름 없는 공휴일
    assert days["2028-10-03"] == "추석, 개천절"                      # 네이버 달력도 이 날에 두 이름을 이 순서로 적는다
    assert days["2028-10-05"] == "대체 휴일"
    assert [day for day, name in days.items() if name == "대체 휴일"] == ["2028-10-05"]


def test_substitutes_on_the_same_day_take_the_next_free_day_too():
    """대체공휴일끼리 같은 날에 겹치면 그 다음 비공휴일까지 대체공휴일이다(제3조 제2항).
    2036년: 10월 3일 금요일(개천절과 추석 전날이 겹침)과 10월 5일 일요일(추석 다음 날)이 모두 10월 6일로 가서 6일과 7일.
    2039년: 4월 30일 토요일(부처님 오신 날)과 5월 1일 일요일(노동절)이 모두 5월 2일로 가서 2일과 3일"""
    assert {day: name for day, name in named(2036).items() if day > "2036-10-05" and day < "2036-10-09"} == {
        "2036-10-06": "대체 휴일", "2036-10-07": "대체 휴일"}
    days = named(2039)
    assert days["2039-05-02"] == "대체 휴일" and days["2039-05-03"] == "대체 휴일"
    assert days["2039-10-04"] == "대체 휴일" and days["2039-10-05"] == "대체 휴일"


def test_substitutes_fall_on_free_weekdays_and_no_weekend_day_holds_two_holidays():
    """표의 모든 해에서: 대체공휴일은 월요일부터 금요일 사이의, 다른 공휴일이 아닌 날이다.
    토요일이나 일요일 하루에 공휴일 둘이 겹치는 해는 표에 없다. 생기면(표를 늘리다가) 대체공휴일이 하루인지 이틀인지 월력요항으로 확인해야 한다"""
    for year in sorted(int(key) for key in holiday_table()["lunar"]):
        days = holidays_of(year)
        assert len(days) >= 17, year
        for day, name in days.items():
            if name == "대체 휴일":
                assert day.weekday() < 5, (day, name)
            if "," in name:
                assert day.weekday() < 5, (day, name)


def test_years_outside_the_table_show_nothing():
    """음력 날짜가 표에 없는 해는 공휴일을 주지 않는다. 날짜가 고정된 날만 주면 명절이 빠진 틀린 달력이 된다"""
    assert holidays_of(2025) == {} and holidays_of(2041) == {}
    assert holidays_between(date(2025, 12, 1), date(2026, 1, 31)) == [(date(2026, 1, 1), "신정")]


def test_a_date_written_in_the_wrong_year_stops_the_server(tmp_path, monkeypatch):
    """자료 파일의 음력 날짜가 그 해가 아니면 읽을 때 멈춘다(달력에 틀린 날이 조용히 찍히지 않게)"""
    wrong = tmp_path / "holidays.json"
    wrong.write_text(json.dumps({"official_through": 2026, "once": [],
                                 "lunar": {"2026": {"seollal": "2027-02-07", "buddha": "2026-05-24", "chuseok": "2026-09-25"}}}), encoding="utf-8")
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
    """GET /api/holidays: 로그인한 상담사에게 그 기간의 공휴일을 날짜순으로(양 끝 포함). 기간은 일정 조회처럼 두 달 안"""
    assert client.get("/api/holidays", params={"from": "2026-09-28", "to": "2026-11-08"}).status_code == 401
    me = login_as("test@school.kr")
    rows = client.get("/api/holidays", params={"from": "2026-09-28", "to": "2026-11-08"}, headers=me).json()
    assert rows == [{"date": "2026-10-03", "name": "개천절"}, {"date": "2026-10-05", "name": "대체 휴일"}, {"date": "2026-10-09", "name": "한글날"}]
    edge = client.get("/api/holidays", params={"from": "2026-12-25", "to": "2026-12-25"}, headers=me).json()
    assert edge == [{"date": "2026-12-25", "name": "성탄절"}]
    seollal = client.get("/api/holidays", params={"from": "2026-02-16", "to": "2026-02-18"}, headers=me).json()
    assert seollal == [{"date": "2026-02-16", "name": ""}, {"date": "2026-02-17", "name": "설날"}, {"date": "2026-02-18", "name": ""}]   # 앞뒤 날은 이름이 빈 글자
    assert client.get("/api/holidays", params={"from": "2026-11-01", "to": "2026-11-30"}, headers=me).json() == []
    assert client.get("/api/holidays", params={"from": "2026-01-01", "to": "2026-12-31"}, headers=me).status_code == 422
    assert client.get("/api/holidays", params={"from": "2026-10-09", "to": "2026-10-03"}, headers=me).status_code == 422
