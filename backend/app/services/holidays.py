"""공휴일 계산. 일정 달력에 쓴다.

날짜가 정해진 공휴일과 대체공휴일은 「관공서의 공휴일에 관한 규정」 제2조와 제3조로 계산하고,
음력 명절과 선거일, 임시공휴일은 data/holidays.json에서 읽는다. 학교 내부망에서도 보여야 해서 외부 API는 쓰지 않는다.
이름은 네이버 달력을 따른다(신정, 성탄절, 대체 휴일). 설날과 추석의 앞뒤 날은 이름을 비워 둔다.
"""
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

HOLIDAY_FILE = Path(__file__).resolve().parents[2] / "data" / "holidays.json"

# (월, 일, 이름, 대체공휴일 조건). 조건은 규정 제3조 제1항이다.
# weekend: 토요일이나 일요일과 겹칠 때, sunday: 일요일과 겹칠 때, None: 대체공휴일 없음
FIXED = (
    (1, 1, "신정", None),
    (3, 1, "삼일절", "weekend"),
    (5, 1, "노동절", "weekend"),
    (5, 5, "어린이날", "weekend"),
    (6, 6, "현충일", None),
    (7, 17, "제헌절", "weekend"),
    (8, 15, "광복절", "weekend"),
    (10, 3, "개천절", "weekend"),
    (10, 9, "한글날", "weekend"),
    (12, 25, "성탄절", "weekend"),
)
LUNAR_BLOCKS = (("seollal", "설날"), ("chuseok", "추석"))  # 전날과 다음 날도 공휴일이다
LUNAR_KEYS = ("seollal", "buddha", "chuseok")
SATURDAY, SUNDAY = 5, 6
SUBSTITUTE = "대체 휴일"


@lru_cache(maxsize=1)
def holiday_table() -> dict:
    """공휴일 파일을 읽는다."""
    with HOLIDAY_FILE.open(encoding="utf-8") as handle:
        data = json.load(handle)
    data = {key: value for key, value in data.items() if not key.startswith("_")}
    for year, days in data["lunar"].items():
        for key in LUNAR_KEYS:
            if date.fromisoformat(days[key]).year != int(year):
                raise RuntimeError(f"data/holidays.json의 {year}년 {key} 날짜가 그 해가 아닙니다: {days[key]}")
    for one in data["once"]:
        date.fromisoformat(one["date"])
    return data


@lru_cache(maxsize=None)
def holidays_of(year: int) -> dict[date, str]:
    """한 해의 공휴일({날짜: 이름}). 일요일은 넣지 않는다.

    음력 날짜가 파일에 없는 해는 비워서 돌려준다. 명절이 빠진 달력을 보여 주지 않기 위해서다.
    """
    table = holiday_table()
    lunar = table["lunar"].get(str(year))
    if lunar is None:
        return {}
    names: dict[date, list[str]] = {}  # 같은 날에 공휴일이 겹칠 수 있다
    rules: dict[date, list[tuple[str, str]]] = {}

    def put(day: date, name: str, rule: str | None, origin: str) -> None:
        names.setdefault(day, []).append(name)
        if rule is not None:
            rules.setdefault(day, []).append((rule, origin))

    # 같은 날에 겹치면 명절 이름을 앞에 적는다('추석, 개천절')
    for key, name in LUNAR_BLOCKS:
        main = date.fromisoformat(lunar[key])
        put(main - timedelta(days=1), "", "sunday", name)
        put(main, name, "sunday", name)
        put(main + timedelta(days=1), "", "sunday", name)
    put(date.fromisoformat(lunar["buddha"]), "부처님 오신 날", "weekend", "부처님 오신 날")
    for month, day_no, name, rule in FIXED:
        put(date(year, month, day_no), name, rule, name)
    # 선거일과 임시공휴일에는 대체공휴일이 없다
    once = {date.fromisoformat(one["date"]): one["name"] for one in table["once"] if one["date"].startswith(f"{year}-")}

    def is_holiday(day: date) -> bool:
        return day.weekday() == SUNDAY or day in names or day in once

    def next_free(day: date) -> date:
        day += timedelta(days=1)
        while is_holiday(day):
            day += timedelta(days=1)
        return day

    substitutes: dict[date, str] = {}
    for day in sorted(names):
        weekday = day.weekday()
        if weekday == SUNDAY:
            origins = [origin for _rule, origin in rules.get(day, [])]  # 제1호와 제2호
        elif weekday == SATURDAY:
            # 제1호. 설날과 추석은 토요일과 겹쳐도 대체공휴일이 없다
            origins = [origin for rule, origin in rules.get(day, []) if rule == "weekend"]
        else:
            # 제3호. 두 공휴일이 같은 날이면 대체공휴일은 하루만 둔다
            origins = [""] if len(names[day]) > 1 and rules.get(day) else []
        if not origins:
            continue
        target = next_free(day)
        while target.weekday() == SATURDAY or target in substitutes:  # 제2항과 제3항
            target = next_free(target)
        substitutes[target] = SUBSTITUTE

    # 이름 없는 날(명절 앞뒤 날)은 빈 글자
    found = {day: ", ".join(name for name in day_names if name) for day, day_names in names.items()}
    for day, name in once.items():
        found[day] = f"{found[day]}, {name}" if found.get(day) else name
    found.update(substitutes)
    return dict(sorted(found.items()))


def holidays_between(start: date, end: date) -> list[tuple[date, str]]:
    """start부터 end까지의 공휴일(날짜순)."""
    found: list[tuple[date, str]] = []
    for year in range(start.year, end.year + 1):
        found.extend((day, name) for day, name in holidays_of(year).items() if start <= day <= end)
    return found
