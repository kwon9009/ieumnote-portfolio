"""관공서의 공휴일 (F25-c, 결정 144). 일정 달력이 날짜에 이름을 붙이는 데 쓴다.

날짜가 고정된 공휴일과 대체공휴일은 「관공서의 공휴일에 관한 규정」 제2조와 제3조의 규칙으로 계산한다.
규칙으로 알 수 없는 것(음력 명절의 양력 날짜, 선거일과 임시공휴일)은 data/holidays.json에서 읽는다.
바깥 달력 서비스에 묻지 않는다. 학교 망 안에서도 같게 보이고, 밖으로 나가는 요청이 생기지 않는다.

이름은 네이버 달력에 보이는 이름과 같게 적는다(요구 사항 2026-12-07: "기독탄신일 / ~전날, ~다음날 이렇게 하지말고 네이버 캘린더랑 똑같이").
네이버 검색의 달력 화면에서 2026년부터 2028년까지를 읽어 맞췄다(2026-12-07): 1월 1일은 '신정', 12월 25일은 '성탄절', 대체공휴일은 '대체 휴일',
설날과 추석은 당일에만 이름이 있고 앞뒤 날은 이름 없이 쉬는 날로만 표시한다(이름이 빈 글자다). 같은 날에 둘이 겹치면 이름을 함께 적는다('추석, 개천절').
규정의 말(대체공휴일, 기독탄신일)은 아래에서 규칙을 설명할 때만 쓴다.
"""
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

HOLIDAY_FILE = Path(__file__).resolve().parents[2] / "data" / "holidays.json"   # backend/data/holidays.json (나이스 분류 목록과 같은 자리)

# 규정 제2조에서 날짜가 고정된 공휴일: (월, 일, 이름, 대체공휴일이 생기는 조건).
# 조건은 제3조 제1항이다. "weekend": 토요일이나 일요일과 겹칠 때(제1호: 국경일, 부처님 오신 날, 노동절, 어린이날, 기독탄신일).
# "sunday": 일요일과 겹칠 때(제2호: 설날과 추석의 사흘). None: 대체공휴일이 없다(1월 1일과 현충일은 제1호와 제2호에 없다)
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
LUNAR_BLOCKS = (("seollal", "설날"), ("chuseok", "추석"))   # 전날, 당일, 다음 날이 공휴일이다 (제2조 제4호와 제9호)
LUNAR_KEYS = ("seollal", "buddha", "chuseok")
SATURDAY, SUNDAY = 5, 6   # date.weekday(): 월요일 0, 일요일 6
SUBSTITUTE = "대체 휴일"   # 대체공휴일(규정 제3조)을 화면에 적는 이름. 네이버 달력의 이름이다


@lru_cache(maxsize=1)
def holiday_table() -> dict:
    """파일 그대로. 서버가 도는 동안 한 번만 읽는다(파일을 바꾸면 서버를 다시 켠다). 설명 칸('_'로 시작)은 뺀다.
    날짜가 그 해가 아니거나 날짜 꼴이 아니면 여기서 멈춘다(달력에 틀린 날이 조용히 찍히지 않게)"""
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
    """그 해의 공휴일: 날짜 → 이름, 날짜순. 일요일은 넣지 않는다(달력이 요일로 안다).
    이름이 빈 글자인 날은 이름 없이 쉬는 날로만 표시하는 날이다(설날과 추석의 앞뒤 날).
    음력 날짜가 표에 없는 해는 비어 있다. 날짜가 고정된 날만 주면 명절이 빠진 틀린 달력이 된다"""
    table = holiday_table()
    lunar = table["lunar"].get(str(year))
    if lunar is None:
        return {}
    names: dict[date, list[str]] = {}               # 제2조 제2호부터 제10호까지의 공휴일. 같은 날에 둘이 겹칠 수 있다
    rules: dict[date, list[tuple[str, str]]] = {}   # 그 날에 걸린 대체공휴일 조건과, 대체공휴일 이름의 괄호에 적을 이름

    def put(day: date, name: str, rule: str | None, origin: str) -> None:
        names.setdefault(day, []).append(name)
        if rule is not None:
            rules.setdefault(day, []).append((rule, origin))

    # 음력 명절을 먼저 넣는다: 같은 날에 겹치면 네이버 달력처럼 명절의 이름이 앞에 온다('추석, 개천절')
    for key, name in LUNAR_BLOCKS:
        main = date.fromisoformat(lunar[key])
        put(main - timedelta(days=1), "", "sunday", name)   # 앞뒤 날은 공휴일이지만 이름을 적지 않는다
        put(main, name, "sunday", name)
        put(main + timedelta(days=1), "", "sunday", name)
    put(date.fromisoformat(lunar["buddha"]), "부처님 오신 날", "weekend", "부처님 오신 날")
    for month, day_no, name, rule in FIXED:
        put(date(year, month, day_no), name, rule, name)
    # 선거일과 임시공휴일 (제2조 제10호의2와 제11호). 대체공휴일은 생기지 않지만, 대체공휴일을 놓을 '비공휴일'은 아니다
    once = {date.fromisoformat(one["date"]): one["name"] for one in table["once"] if one["date"].startswith(f"{year}-")}

    def is_holiday(day: date) -> bool:   # 제2조 각 호의 공휴일인가. 일요일도 공휴일이다(제1호)
        return day.weekday() == SUNDAY or day in names or day in once

    def next_free(day: date) -> date:    # 그 날 다음의 첫 번째 비공휴일 (제3조 제1항)
        day += timedelta(days=1)
        while is_holiday(day):
            day += timedelta(days=1)
        return day

    substitutes: dict[date, str] = {}
    for day in sorted(names):
        weekday = day.weekday()
        if weekday == SUNDAY:
            origins = [origin for _rule, origin in rules.get(day, [])]                         # 제1호와 제2호
        elif weekday == SATURDAY:
            origins = [origin for rule, origin in rules.get(day, []) if rule == "weekend"]     # 제1호만. 설날과 추석의 토요일은 대체공휴일이 없다
        else:
            # 제3호: 평일에 다른 공휴일과 겹칠 때. 두 공휴일이 하루에 겹치면 잃는 휴일이 하루이므로 대체공휴일도 하루로 센다(규정에 없는 해석).
            # 2040년까지의 표에서 이 경우는 추석 연휴와 개천절이 겹치는 2028년, 2036년, 2039년뿐이고, 모두 월력요항이 아직 나오지 않은 해다.
            # 네이버 달력도 2028년에는 10월 5일 하루만 대체 휴일로 적는다(2026-12-07에 화면에서 읽음. 공식 자료는 아니다)
            origins = [""] if len(names[day]) > 1 and rules.get(day) else []
        if not origins:
            continue
        target = next_free(day)
        while target.weekday() == SATURDAY or target in substitutes:   # 제3항(토요일이면 그 다음 비공휴일), 제2항(대체공휴일끼리 겹치면 그 다음 비공휴일까지)
            target = next_free(target)
        substitutes[target] = SUBSTITUTE

    found = {day: ", ".join(name for name in day_names if name) for day, day_names in names.items()}   # 이름 없는 날(명절의 앞뒤 날)은 빈 글자
    for day, name in once.items():
        found[day] = f"{found[day]}, {name}" if found.get(day) else name
    found.update(substitutes)   # 대체공휴일은 비공휴일에만 놓이므로 위의 날과 겹치지 않는다
    return dict(sorted(found.items()))


def holidays_between(start: date, end: date) -> list[tuple[date, str]]:
    """start부터 end까지(양 끝 포함)의 공휴일을 날짜순으로"""
    found: list[tuple[date, str]] = []
    for year in range(start.year, end.year + 1):
        found.extend((day, name) for day, name in holidays_of(year).items() if start <= day <= end)
    return found
