"""복구하면 학생마다 무엇이 바뀌나 (F5-2c — 놓칠 학생 막기). 지금 DB(cur)와 복구할 DB(new)를 메모리에서 견준다.

복구하면 이 백업 뒤에 생긴 기록은 없어지고(복구 전 백업에만 남는다), 고친 값은 백업 때 값으로 돌아간다. 담당 상담사가 미리 보고 복구 뒤에 다시 맞출 수 있게
학생마다 한 줄로 '무엇이'만 보여 준다(화살표는 '지금 → 복구 뒤'). 복구하면 같은 줄이 담당 상담사의 홈 메모로 남는다(restores.leave_memos).
내용(일지 · 메모 · 응답 · 알림 내용)은 찍지 않는다 — 학년-반-번호 · 이름 · 이름표 · 수 · 날짜 · 시각만.
같은 줄인지는 (번호, 만든 시각)으로 — 지운 번호를 다시 쓴 줄(메모 · seed)을 같은 줄로 보지 않는다. 같은 줄이면 모든 칸을 견준다(암호 칸은 풀어서).
지금 DB가 상했으면 표마다 읽히는 것만 견준다(상한 색인을 타지 않게 NOT INDEXED). 못 읽은 표는 견주지 않고 한 줄로 알린다 —
학생 명단 · 상담사 계정 표를 못 읽으면 자리 · 이름 · 담당은 백업 때 것으로 찾는다.
"""
import hashlib
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

from .crypto import DecryptError

RISK_RANK = {"none": 0, "watch": 1, "elevated": 2, "crisis": 3}
RISK_NAME = {"none": "일반", "watch": "관찰", "elevated": "주의", "crisis": "위기"}   # 화면의 labels.ts RISK_LABEL과 같은 글
CONCERN_RANK = {None: 0, "general": 1, "priority": 2}
CONCERN_NAME = {None: "관심군 아님", "general": "일반관리군", "priority": "우선관리군"}   # labels.ts CONCERN_CHOICE_LABEL
STATUS_NAME = {"open": "진행 중", "monitoring": "모니터링", "closed": "종결"}   # labels.ts STATUS_LABEL
SCHEDULE_NAME = {"planned": "예정", "done": "완료", "cancelled": "취소"}
ENROLL_NAME = {"enrolled": "재학", "transferred": "전출", "on_leave": "휴학", "exempted": "면제", "deferred": "유예", "removed": "제적", "withdrawn": "자퇴", "expelled": "퇴학",
               "graduated": "졸업"}   # labels.ts STUDENT_STATUS_LABEL
# 알림 이름(labels.ts ALERT_LEVEL_LABEL) — 위기 문항에 답한 것은 '위기 응답', 건너뜀 등은 '확인 권장'(화면은 답을 바꾼 것도 확인 권장이지만 여기선 출처로)
ALERT_NAME = {"assessment_item": "위기 응답"}
UNREADABLE = object()   # 이 키로 풀리지 않은 값 — 견주지 않는다
SHOWN = 3               # 날짜를 이만큼까지 적고 나머지는 '외 N'
FOLD = 3                # 한 묶음에 '새로 등록'만 있는 학생이 이보다 많으면 한 줄로 접는다(명단 올리기 뒤 수백 줄이 앞을 밀어내지 않게)
SUMMED = 10             # 맨 끝 '먼저 볼 학생' 줄에 적는 이름 수
NEW_ONLY = "새로 등록(복구하면 명단에서 빠짐)"
NEW_ONLY_AFTER = "새로 등록(명단에서 빠짐)"   # 홈 메모 — 복구한 뒤에 읽는다
BACK = "다시 나타남"
# 표 이름을 상담사 말로 — 못 읽은 표를 알릴 때
TABLE_NAME = {"students": "학생 명단", "counselors": "상담사 계정", "cases": "케이스", "session_notes": "일지", "assessment_runs": "검사",
              "risk_alerts": "위기 알림", "schedule_items": "일정", "external_results": "외부 결과", "memos": "메모", "assessments": "검사 목록", "student_enrollments": "학적 이력", "school_seals": "직인 그림"}
# 표마다 같은 줄을 가리키는 칸(만든 시각) — 계정은 이메일로 맞춘다
TABLES = {
    "counselors": ("counselors", "email"),
    "students": ("students", "created_at"),
    "cases": ("cases", "opened_at"),
    "notes": ("session_notes", "created_at"),
    "runs": ("assessment_runs", "started_at"),
    "alerts": ("risk_alerts", "created_at"),
    "schedules": ("schedule_items", "created_at"),
    "results": ("external_results", "created_at"),
    "memos": ("memos", "created_at"),
}
SECRET = {"students": ("suicide_risk", "concern_group"), "cases": ("risk_level",)}   # 위험 표시 — 이 키로 못 풀면 따로 알린다
KEPT = {"risk_alerts": ("acknowledged_by", "acknowledged_at")}   # 복구가 옮겨 주는 칸(restores.keep_acks) — 견주지 않는다
CARRIED = ("audit_logs", "memos", "sqlite_sequence")   # 복구가 옮겨 붙이거나 맞추는 표 — 확인 글자에도 넣지 않는다
# 학적 이력(F25-l)의 자리 칸은 학생의 등록과 자리 바뀜을 따라 적힌다(models의 학생 이벤트). 그 변화는 학생마다의 줄('새로 등록', '자리')이 이미 알린다.
# 그래서 이 표는 손으로 적는 값(재학이 아닌 상태, 날짜)이 있는 줄만 견주고, 달라진 학생을 그 학생의 줄에 '학적 전출 → 재학'처럼 적는다 (F25-m, 결정 153).
# {hint} 자리에는 상한 색인을 타지 않게 하는 말이 들어간다
ENROLLMENT_LINES = ("SELECT student_id, school_year, status, started_on, ended_on FROM student_enrollments {hint} "
                    "WHERE status != 'enrolled' OR started_on IS NOT NULL OR ended_on IS NOT NULL")
ENROLLED = ("enrolled", None, None)   # 손으로 적은 값이 없는 줄: 재학, 날짜 없음


@dataclass
class StudentChange:
    email: str | None   # 지금 DB에서 이 학생을 맡은 상담사(이메일) — 없으면 담당 없음
    seat: str           # 학년-반-번호
    name: str
    order: tuple
    items: list[tuple[str, bool]] = field(default_factory=list)   # (글, 먼저 볼 것인가)

    @property
    def urgent(self) -> bool:
        return any(first for _text, first in self.items)

    @property
    def new_only(self) -> bool:
        return [text for text, _first in self.items] == [NEW_ONLY]

    @property
    def back_only(self) -> bool:
        """복구하면 다시 나타나는 것뿐 — 잃는 것이 없다(되돌리기 · 지운 빈 검사)"""
        return all(text.startswith(BACK) for text, _first in self.items)

    def line(self, after: bool = False) -> str:
        texts = [NEW_ONLY_AFTER if after and text == NEW_ONLY else text for text, _first in self.items]
        return f"{self.seat} {self.name}: {', '.join(texts)}"


@dataclass
class Changes:
    students: list[StudentChange]
    other: list[str]            # 학생과 상관없는 것(다시 나타나는 메모 · 학생 없는 일정 · 계정 · 그 밖의 표)
    unread: list[str]           # 지금 DB에서 읽지 못해 견주지 못한 표(표 이름)
    testing: list[str]          # 오늘 시작해 아직 제출 전인 검사(지금 검사 중일 수 있다)
    names: dict[str, str]       # 이메일 → 상담사 이름
    hidden_risk: bool = False   # 위험 칸을 이 키로 풀지 못해 견주지 못했다(다른 키 DB)
    basis: list[str] = field(default_factory=list)   # 무엇을 기준으로 찾았나(학생 명단 · 상담사 계정 표를 못 읽었을 때)

    @property
    def empty(self) -> bool:
        return not (self.students or self.other or self.unread or self.testing or self.hidden_risk)

    @property
    def lost(self) -> bool:
        """복구하면 없어지거나 백업 때로 돌아가는 학생 기록이 있다(다시 나타나기만 하는 것은 빼고)"""
        return any(not change.back_only for change in self.students)

    @property
    def unread_names(self) -> list[str]:
        return [TABLE_NAME.get(table, table) for table in self.unread]

    def lines(self) -> list[str]:
        """터미널 줄: 검사 중 → 기준 → 상담사별(먼저 볼 학생부터) → 학생과 상관없는 것 → 못 읽은 표 → 맨 끝 '먼저 볼 학생' 요약(끝 줄은 늘 화면에 남는다)"""
        lines = [f"  {line}" for line in self.testing + self.basis]
        groups: dict[str | None, list[StudentChange]] = defaultdict(list)
        for change in self.students:
            groups[change.email].append(change)
        for email in sorted(groups, key=lambda email: (email is None, self.names.get(email, ""), email or "")):
            lines.append(f"  {self.names.get(email, email)} <{email}>" if email else "  담당 없음")
            members = sorted(groups[email], key=lambda change: (not change.urgent, change.order))
            folded = [change for change in members if change.new_only]
            if len(folded) <= FOLD:
                folded = []
            lines += [f"    {change.line()}" for change in members if change not in folded]
            if folded:
                lines.append(f"    새로 등록한 학생 {len(folded)}명(다른 기록 없음): 복구하면 명단에서 빠짐")
        if self.other:
            lines.append(f"  학생과 상관없는 것: {', '.join(self.other)}")
        if self.hidden_risk:
            lines.append("  위험 표시(위험도, 자살위험, 관심군)는 이 키로 풀리지 않아 견주지 못했습니다.")
        if self.unread:
            lines.append(f"  지금 DB에서 읽지 못해 견주지 못한 표: {', '.join(self.unread_names)}")
        urgent = sorted((change for change in self.students if change.urgent), key=lambda change: change.order)
        if urgent:
            names = ", ".join(f"{change.seat} {change.name}" for change in urgent[:SUMMED])
            more = f" 외 {len(urgent) - SUMMED}명" if len(urgent) > SUMMED else ""
            lines.append(f"  먼저 볼 학생 {len(urgent)}명(알림, 위험 표시, 담당, 일정 시각, 동의, 자리, 학적): {names}{more}")
        return lines


def describe(cur: sqlite3.Connection, new: sqlite3.Connection, today: date) -> Changes:
    """복구하면 바뀌는 것 — 지금 DB(cur)는 상했을 수 있다(못 읽은 표는 견주지 않는다), 복구할 DB(new)는 검사를 통과한 것"""
    now, unread = _load(cur)
    then, _ = _load(new)
    hidden = any(row.get(column) is UNREADABLE for key in SECRET for row in now[key].values() for column in SECRET[key])
    names = {row["email"]: row["name"] for db in (then, now) for row in db["counselors"].values()}
    basis = []
    if "counselors" in unread:   # 계정 번호는 복구해도 그대로다(계정을 지우는 길이 없다) — 백업의 계정 표로 이메일을 찾는다
        now["counselors"] = then["counselors"]
        basis.append("상담사 계정 표를 읽지 못해 담당은 백업 때 계정 번호로 찾았습니다.")
    roster = now["students"]
    if "students" in unread:
        roster = then["students"]
        basis.append("학생 명단 표를 읽지 못해 자리, 이름, 담당은 백업 때 것입니다(백업 뒤에 등록한 학생은 번호로만).")
    found: dict[int, list[tuple[str, bool]]] = defaultdict(list)
    other: list[str] = []

    def readable(key: str) -> bool:   # 지금 DB에서 읽힌 표만 견준다
        return TABLES[key][0] not in unread

    def same(key: str, number: int) -> bool:   # 복구할 DB에도 같은 줄이 있나(번호와 만든 시각이 같다)
        return number in then[key] and then[key][number]["at"] == now[key][number]["at"]

    def same_student(number: int) -> bool:
        return number in roster and number in then["students"] and roster[number]["at"] == then["students"][number]["at"]

    email_now = {number: row["email"] for number, row in now["counselors"].items()}
    email_then = {number: row["email"] for number, row in then["counselors"].items()}

    if readable("students"):
        for number, student in now["students"].items():
            if not same("students", number):
                found[number].append((NEW_ONLY, False))
                if student["suicide_risk"] is True:
                    found[number].append(("자살위험 표시(백업 뒤 넣음)", True))
                if student["concern_group"] in ("general", "priority"):
                    found[number].append((f"{CONCERN_NAME[student['concern_group']]}(백업 뒤 넣음)", True))
                if student["consent_at"] is not None:
                    found[number].append(("상담 동의 기록", False))
                continue
            old = then["students"][number]
            changed = _differs(student, old)
            mine, before = email_now.get(student["counselor_id"]), email_then.get(old["counselor_id"])
            if mine != before:
                found[number].append(("담당 풀림" if before is None else f"담당 → {names.get(before, before)}", True))
            if "suicide_risk" in changed:
                found[number].append(("자살위험 표시 사라짐", True) if student["suicide_risk"] else ("자살위험 표시 다시 생김", False))
            if "concern_group" in changed and student["concern_group"] in CONCERN_RANK and old["concern_group"] in CONCERN_RANK:
                lower = CONCERN_RANK[student["concern_group"]] > CONCERN_RANK[old["concern_group"]]
                found[number].append((f"관심군 {CONCERN_NAME[student['concern_group']]} → {CONCERN_NAME[old['concern_group']]}", lower))
            if changed & {"school_year", "grade", "class_no", "number"}:
                found[number].append((f"자리 {_place(student)} → {_place(old)}", True))
            if changed & {"consent_at", "consent_by"}:
                found[number].append((f"상담 동의 → {'기록 없음' if old['consent_at'] is None else '고치기 전으로'}", True))
            if changed & {"name", "birth_date"}:
                found[number].append(("이름, 생년월일 → 고치기 전으로", False))
            if changed - {"counselor_id", "suicide_risk", "concern_group", "school_year", "grade", "class_no", "number", "consent_at", "consent_by",
                          "name", "birth_date"}:
                found[number].append(("학생 정보 → 고치기 전으로", False))
        back = [number for number in then["students"] if not same_student(number)]
        if back:
            other.append(f"다시 나타나는 학생 {len(back)}")

    # 학적 (F25-m, 결정 153): 손으로 적은 값(재학이 아닌 상태, 날짜)이 백업 때와 다른 학생. 새로 등록한 학생과 다시 나타나는 학생은 위의 줄이 이미 알린다.
    # 상태가 달라지면 먼저 볼 것이다: 복구하면 전출한 학생이 반 명단에 다시 나오거나, 돌아온 학생이 평소 목록에서 빠진다
    lines_now, lines_then = _enrollment_lines(cur, "NOT INDEXED"), _enrollment_lines(new, "") or {}
    if lines_now is None:
        unread.append("student_enrollments")
    else:
        for number in sorted(set(lines_now) | set(lines_then)):
            mine, old = lines_now.get(number, {}), lines_then.get(number, {})
            if mine == old or not same_student(number):
                continue
            state = mine.get(roster[number]["school_year"], ENROLLED)[0]
            before = old.get(then["students"][number]["school_year"], ENROLLED)[0]
            if state != before:
                found[number].append((f"학적 {ENROLL_NAME.get(state, '?')} → {ENROLL_NAME.get(before, '?')}", True))
            else:
                found[number].append(("학적의 날짜 → 고치기 전으로", False))

    case_student = {number: case["student_id"] for number, case in (now if readable("cases") else then)["cases"].items()}
    if readable("cases"):
        for number, case in now["cases"].items():
            whose = case["student_id"]
            if not same("cases", number):
                risk = case["risk_level"]
                shown = f"(위험도 {RISK_NAME[risk]})" if risk in RISK_NAME and risk != "none" else ""
                found[whose].append((f"케이스 접수{shown}", risk in ("crisis", "elevated")))
                continue
            old = then["cases"][number]
            changed = _differs(case, old)
            if "risk_level" in changed and case["risk_level"] in RISK_RANK and old["risk_level"] in RISK_RANK:
                lower = RISK_RANK[case["risk_level"]] > RISK_RANK[old["risk_level"]]
                found[whose].append((f"위험도 {RISK_NAME[case['risk_level']]} → {RISK_NAME[old['risk_level']]}", lower))
            if "status" in changed:
                found[whose].append((f"케이스 {STATUS_NAME.get(case['status'], '?')} → {STATUS_NAME.get(old['status'], '?')}", False))
            if "summary" in changed:
                found[whose].append(("케이스 요약 → 고치기 전으로", False))
            if changed - {"risk_level", "status", "summary"} - ({"closed_at"} if "status" in changed else set()):
                found[whose].append(("케이스 → 고치기 전으로", False))

    if readable("alerts"):
        added = defaultdict(list)
        for number, alert in now["alerts"].items():
            if not same("alerts", number):
                added[(alert["student_id"], ALERT_NAME.get(alert["source"], "확인 권장"))].append(alert["at"])
            elif _differs(alert, then["alerts"][number], KEPT["risk_alerts"]):
                found[alert["student_id"]].append(("알림 → 고치기 전으로", False))
        for (whose, name), times in sorted(added.items(), key=lambda item: item[0][1] != "위기 응답"):
            newest = _clock(max(times))   # 알림 시각은 한국 시각으로 들어 있다(routers/runs.py)
            found[whose].append((f"{name} 알림 {len(times)}({'가장 최근 ' if len(times) > 1 else ''}{newest})", True))

    testing = []
    if readable("runs"):
        added, submitted, answered = defaultdict(int), defaultdict(int), defaultdict(int)
        for number, run in now["runs"].items():
            whose = run["student_id"]
            started = _when(run["at"])
            if run["finished_at"] is None and started and started.date() == today and whose in roster:
                testing.append(f"오늘 시작해 제출 전인 검사: {_seat(roster[whose])} {roster[whose]['name']}({started:%H:%M} 시작). 검사 중이면 끝난 뒤에 복구하세요.")
            if not same("runs", number):
                added[whose] += 1
                continue
            old = then["runs"][number]
            if run["finished_at"] is not None and old["finished_at"] is None:
                submitted[whose] += 1
            elif _differs(run, old):
                answered[whose] += 1
        for whose, count in added.items():
            found[whose].append((f"검사 {count}", False))
        for whose, count in submitted.items():
            found[whose].append((f"제출이 풀리는 검사 {count}", False))
        for whose, count in answered.items():
            found[whose].append((f"검사 응답 → 백업 때로 {count}", False))

    if readable("notes"):
        added, edited, revived, hidden_again, unknown = defaultdict(list), defaultdict(int), defaultdict(int), defaultdict(int), 0
        for number, note in now["notes"].items():
            whose = case_student.get(note["case_id"])
            if whose is None:   # 케이스 표를 못 읽었고 백업에도 없는 케이스
                unknown += not same("notes", number)
                continue
            if not same("notes", number):
                added[whose].append(note["held_at"])   # 상담한 날(한국 시각) — 만든 시각(UTC)이 아니라
                continue
            old = then["notes"][number]
            if note["discarded_at"] is not None and old["discarded_at"] is None:
                revived[whose] += 1
            elif note["discarded_at"] is None and old["discarded_at"] is not None:
                hidden_again[whose] += 1
            if _differs(note, old, ("discarded_at", "school_year", "grade", "class_no")):   # 그날의 자리는 앱이 쓸 때만 채운다 — 손으로 고친 것이 아니다
                edited[whose] += 1
        for whose, days in added.items():
            found[whose].append((f"일지 {len(days)}({_days(days)})", False))
        for whose, count in edited.items():
            found[whose].append((f"고친 일지 {count} → 고치기 전으로", False))
        for whose, count in revived.items():
            found[whose].append((f"지운 일지 {count} 되살아남", False))
        for whose, count in hidden_again.items():
            found[whose].append((f"되살린 일지 {count} → 다시 지움", False))
        if unknown:
            other.append(f"어느 학생 것인지 모르는 일지 {unknown}")

    if readable("schedules"):
        added, moved, states, edited = defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(int)
        loose_new = loose_changed = 0
        for number, item in now["schedules"].items():
            whose = item["student_id"]
            if not same("schedules", number):
                if whose is None:
                    loose_new += 1
                else:
                    added[whose].append(item["starts_at"])
                continue
            old = then["schedules"][number]
            changed = _differs(item, old)
            if not changed:
                continue
            if whose is None:
                loose_changed += 1
                continue
            if changed & {"starts_at", "ends_at"}:
                moved[whose].append((item["starts_at"], old["starts_at"]))
            if "status" in changed:
                states[(whose, item["status"], old["status"])] += 1
            if changed - {"starts_at", "ends_at", "status", "done_at"}:
                edited[whose] += 1
        for whose, times in added.items():
            found[whose].append((f"일정 {_clocks(times)}", False))
        for whose, pairs in moved.items():
            for at, before in sorted(pairs):
                found[whose].append((f"일정 시각 {_clock(at)} → {_clock(before)}", True))
        for (whose, state, before), count in states.items():
            found[whose].append((f"일정 {count}건 {SCHEDULE_NAME.get(state, '?')} → {SCHEDULE_NAME.get(before, '?')}", False))
        for whose, count in edited.items():
            found[whose].append((f"일정 메모, 내용 → 고치기 전으로 {count}", False))
        if loose_new:
            other.append(f"학생 없는 일정 {loose_new}")
        if loose_changed:
            other.append(f"학생 없는 일정 바뀜 {loose_changed}")

    if readable("results"):
        added, edited = defaultdict(int), defaultdict(int)
        for number, result in now["results"].items():
            if not same("results", number):
                added[result["student_id"]] += 1
            elif _differs(result, then["results"][number]):
                edited[result["student_id"]] += 1
        for whose, count in added.items():
            found[whose].append((f"외부 결과 {count}", False))
        for whose, count in edited.items():
            found[whose].append((f"외부 결과 → 고치기 전으로 {count}", False))

    # 복구하면 다시 나타나는 줄 — 지운 빈 검사(delete_run), 되돌리기(복구 전 파일로 다시 복구)라면 앞선 복구가 없앤 기록
    back_items: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    then_case_student = {number: case["student_id"] for number, case in then["cases"].items()}
    for key, label in (("cases", "케이스"), ("alerts", "알림"), ("runs", "검사"), ("notes", "일지"), ("schedules", "일정"), ("results", "외부 결과")):
        if not readable(key):
            continue
        for number, row in then[key].items():
            if number in now[key] and now[key][number]["at"] == row["at"]:
                continue
            whose = then_case_student.get(row["case_id"]) if key == "notes" else row["student_id"]
            if whose is not None and same_student(whose):
                back_items[whose][label] += 1
    for whose, counts in back_items.items():
        found[whose].append((f"{BACK}(" + ", ".join(f"{label} {count}" for label, count in counts.items()) + ")", False))

    if readable("memos"):   # 백업 뒤에 쓰거나 고친 메모는 복구해도 그대로(restores.keep_memos) — 지운 메모만 다시 나타난다
        memos_back = sum(1 for number, memo in then["memos"].items() if number not in now["memos"] or now["memos"][number]["at"] != memo["at"])
        if memos_back:
            other.append(f"지운 메모 다시 나타남 {memos_back}")

    if readable("counselors"):
        by_email = {row["email"]: row for row in then["counselors"].values()}
        for row in now["counselors"].values():
            old = by_email.get(row["email"])
            if old is None:
                other.append(f"새 계정 {row['email']}")
            elif old["password_hash"] != row["password_hash"]:
                other.append(f"비밀번호가 백업 때 것으로 돌아가는 계정 {row['email']}")
            elif _differs(row, old):
                other.append(f"계정 정보가 백업 때로 돌아가는 계정 {row['email']}")

    other += [f"{TABLE_NAME.get(table, table)} 바뀜" for table in _other_tables(cur, new, unread)]

    students = []
    for number, items in found.items():
        if not items:
            continue
        student = roster.get(number)
        if student is None:   # 학생 명단 표를 못 읽었고 백업에도 없는 학생
            students.append(StudentChange(None, "?", f"학생 #{number}(백업 뒤 등록, 이름을 읽지 못함)", (99, 99, 99, str(number)), items))
            continue
        students.append(StudentChange(email_now.get(student["counselor_id"]), _seat(student), student["name"],
                                      (student["grade"], student["class_no"], student["number"], student["name"]), items))
    return Changes(students, other, unread, testing, names, hidden, basis)


def fingerprint(db: sqlite3.Connection | None) -> str:
    """지금 DB의 업무 기록(접속기록 · 메모 · 순번 · 알림 확인 칸 빼고 모든 표의 모든 줄) 해시 — 확인 글자에 넣는다.
    미리 보기 뒤에 무엇이든 바뀌면(목록에 찍히지 않는 칸도) --yes가 바꾸지 않게. 못 읽는 표는 '못 읽음'으로 센다"""
    if db is None:
        return ""
    digest = hashlib.sha256()
    tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name") if name not in CARRIED]
    for table in tables:
        digest.update(f"\0{table}\0".encode())
        try:
            columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})") if row[1] not in KEPT.get(table, ())]
            for row in db.execute(f"SELECT {', '.join(columns)} FROM {table} NOT INDEXED ORDER BY rowid"):
                digest.update(repr(row).encode())
        except sqlite3.DatabaseError:
            digest.update(b"unread")
    return digest.hexdigest()


def _load(db: sqlite3.Connection) -> tuple[dict[str, dict[int, dict]], list[str]]:
    """표마다 번호 → 줄(모든 칸, 'at' = 같은 줄을 가리키는 칸) — 못 읽은 표의 이름 목록과 함께. 암호 칸은 이 키로 풀어 둔다(못 풀면 UNREADABLE)"""
    from ..check_encryption import encrypted_columns   # 모델의 암호 칸 — 늦게 불러 순환을 피한다

    types: dict[str, dict] = defaultdict(dict)
    for table, column, column_type in encrypted_columns():
        types[table][column] = column_type
    loaded, unread = {}, []
    for key, (table, at) in TABLES.items():
        rows = {}
        try:
            cursor = db.execute(f"SELECT * FROM {table} NOT INDEXED")
            names = [column[0] for column in cursor.description]
            for values in cursor:
                row = dict(zip(names, values))
                for column, column_type in types[table].items():
                    if column in row:
                        row[column] = _plain(column_type, row[column])
                row["at"] = row[at]
                rows[row["id"]] = row
        except sqlite3.DatabaseError:   # 상한 페이지 · 없는 표(옛 이행 단계) — 견주지 않는다
            rows = {}
            unread.append(table)
        loaded[key] = rows
    return loaded, unread


def _enrollment_lines(db: sqlite3.Connection, hint: str) -> dict[int, dict[int, tuple]] | None:
    """학적 이력에서 손으로 적은 값이 있는 줄: 학생 번호 → 학년도 → (상태, 시작한 날, 끝난 날). 표를 읽지 못하면 None (F25-m)"""
    found: dict[int, dict[int, tuple]] = defaultdict(dict)
    try:
        for student_id, school_year, *values in db.execute(ENROLLMENT_LINES.format(hint=hint)):
            found[student_id][school_year] = tuple(values)
    except sqlite3.DatabaseError:
        return None
    return dict(found)


def _other_tables(cur: sqlite3.Connection, new: sqlite3.Connection, unread: list[str]) -> list[str]:
    """위에서 견주지 않은 표(검사 목록 등) 가운데 줄이 다른 표 — 학생별 줄이 없어도 '없음'이라고 단정하지 않게. 이행 단계 표는 빼고.
    학적 이력은 위에서 학생마다 견주었다(describe의 학적 묶음)"""
    known = {table for table, _at in TABLES.values()} | set(CARRIED) | {"alembic_version", "student_enrollments"}
    differ = []
    for (table,) in new.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
        if table in known:
            continue
        try:
            mine = cur.execute(f"SELECT * FROM {table} NOT INDEXED ORDER BY rowid").fetchall()
        except sqlite3.DatabaseError:
            unread.append(table)
            continue
        if mine != new.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall():
            differ.append(table)
    return differ


def _differs(now: dict, then: dict, ignore=()) -> set[str]:
    """같은 줄에서 값이 다른 칸 — 못 푼 값은 견주지 않는다"""
    return {column for column, value in now.items()
            if column not in ("id", "at", *ignore) and value is not UNREADABLE and then.get(column) is not UNREADABLE and value != then.get(column)}


def _plain(column_type, value):
    try:
        return column_type.process_result_value(value, None)
    except DecryptError:
        return UNREADABLE


def _seat(student: dict) -> str:
    return f"{student['grade']}-{student['class_no']}-{student['number']:02d}"


def _place(student: dict) -> str:
    return f"{student['school_year']}학년도 {_seat(student)}"


def _when(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text)[:19])
    except ValueError:
        return None


def _clock(text) -> str:
    at = _when(text)
    return f"{at:%m-%d %H:%M}" if at else "?"


def _days(texts: list) -> str:
    days = sorted({f"{at:%m-%d}" for at in map(_when, texts) if at})
    return ", ".join(days[:SHOWN]) + (f" 외 {len(days) - SHOWN}" if len(days) > SHOWN else "")


def _clocks(texts: list) -> str:
    times = sorted(_clock(text) for text in texts)
    return ", ".join(times[:SHOWN]) + (f" 외 {len(times) - SHOWN}" if len(times) > SHOWN else "")
