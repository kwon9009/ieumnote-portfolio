"""접속기록 월간 점검 (P5-4, 안전성 확보조치 기준 제8조 ② — 월 1회 이상 점검). 읽기만 한다.

    python -m app.audit_report            # 지난달
    python -m app.audit_report 2026-10    # 그 달

한국 시간 1일 0시부터 다음 달 1일 0시 전까지. DB의 created_at은 UTC라 9시간을 뺀 범위로 찾는다.
"""
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from .core.clock import now_kst
from .database import SessionLocal
from .models import AuditLog, Counselor

LOGIN_ACTIONS = ("login", "login_failed", "logout")
SYSTEM_ACTIONS = ("backup", "check_backup", "restore_check", "restore_db", "reindex_db")   # 누구가 비면 서버 · 명령이 한 일(F5-2) — '(없는 계정)'이 아니다
CARRIED = "복구 전 기록"   # 복구로 옮겨 붙인 줄의 detail 머리(F5-2c, core/restores.MARK) — 대상 번호는 복구 전 DB 기준
WORK_HOURS = range(7, 21)  # 07:00~20:59 — 그 밖의 로그인은 따로 보여 준다
KST_OFFSET = timedelta(hours=9)


def month_range(month: str) -> tuple[datetime, datetime]:
    """'2026-10' → DB(UTC) 기준 [시작, 끝)."""
    year, mon = int(month[:4]), int(month[5:7])
    start = datetime(year, mon, 1)
    end = datetime(year + 1, 1, 1) if mon == 12 else datetime(year, mon + 1, 1)
    return start - KST_OFFSET, end - KST_OFFSET


def last_month() -> str:
    before_first = now_kst().date().replace(day=1) - timedelta(days=1)
    return f"{before_first.year}-{before_first.month:02d}"


def report(db: Session, month: str) -> str:
    start, end = (edge.strftime("%Y-%m-%d %H:%M:%S") for edge in month_range(month))
    # 글자로 비교한다 — DB가 찍은 시각('… 15:00:00')과 SQLAlchemy가 넣은 시각('… 15:00:00.000000')이 섞여 있어, datetime으로 비교하면 경계의 줄이 전달로 밀린다(검토)
    rows = (db.query(AuditLog).filter(text("audit_logs.created_at >= :start AND audit_logs.created_at < :end")).params(start=start, end=end)
            .order_by(AuditLog.created_at, AuditLog.id).all())
    names = {c.id: f"{c.name} <{c.email}>" for c in db.query(Counselor).all()}

    def who(row: AuditLog) -> str:
        if row.counselor_id is None and (row.detail or "").startswith(CARRIED) and "계정 " in re.split(r" · |: ", row.detail or "")[0]:   # text-ok: F18-e 전 줄은 ' · '
            return "(복구 전 계정)"   # 백업 뒤에 만든 계정이라 복구한 DB엔 없다 — 이메일은 detail 머리에. 그 계정이 누른 '지금 백업'도(자동 · 명령보다 먼저 본다)
        if row.counselor_id is None and row.action in SYSTEM_ACTIONS:
            return "(자동, 명령)"   # 명령이 남긴 줄은 덧붙임에 이 PC의 OS 계정이 있다
        return names.get(row.counselor_id, "(없는 계정)")

    lines = [f"접속기록 점검 {month} (한국 시간 1일 0시 ~ 말일 24시), {len(rows)}건", "", "[로그인, 로그아웃, 실패]"]
    logins: dict[str, Counter] = defaultdict(Counter)
    places: dict[str, Counter] = defaultdict(Counter)
    works: dict[str, Counter] = defaultdict(Counter)
    flagged = []
    seals = []   # 직인 그림을 넣어 인쇄한 일 (F25-q, 결정 157): 학교의 관인인쇄용지 관리대장에 옮겨 적을 수 있게 줄마다 보여 준다
    for row in rows:
        local = row.created_at + KST_OFFSET
        if row.action in LOGIN_ACTIONS:
            logins[who(row)][row.action] += 1
            places[who(row)][row.ip or "-"] += 1
        else:
            works[who(row)][row.action] += 1
        if row.action == "login_failed":
            flagged.append(f"  로그인 실패 {local:%m-%d %H:%M} {row.detail or '-'} → {who(row)}, 접속지 {row.ip or '-'}")
        elif row.action == "restore_check":
            flagged.append(f"  복구 미리 보기 {local:%m-%d %H:%M} {row.detail}, 접속지 {row.ip or '-'}")   # 모든 상담사 학생의 이름 · 위험 표시가 찍힌다
        elif row.action == "restore_db":
            flagged.append(f"  DB 복구 {local:%m-%d %H:%M} {row.detail}")   # 백업 뒤의 기록이 사라진 날 — 담당자가 본다
        elif row.action == "reindex_db":
            flagged.append(f"  DB 색인 다시 만듦 {local:%m-%d %H:%M} {row.detail}")   # DB가 상했던 날 — 담당자가 본다
        elif row.action == "check_backup" and "실패" in (row.detail or ""):
            flagged.append(f"  백업 풀어 보기 실패 {local:%m-%d %H:%M} {row.detail}")   # 백업이 있어도 열 수 없다는 뜻 — 담당자가 본다
        elif row.action == "print_seal":
            seals.append(f"  {local:%m-%d %H:%M} {who(row)}: {row.detail or '-'}")   # 덧붙임은 서류 이름
        elif row.action == "login" and local.hour not in WORK_HOURS:
            flagged.append(f"  업무 시간 밖 로그인 {local:%m-%d %H:%M} {who(row)}, 접속지 {row.ip or '-'}")
    for name, counts in logins.items():
        where = ", ".join(f"{ip}({n})" for ip, n in places[name].most_common())
        lines.append(f"  {name}: 로그인 {counts['login']}, 로그아웃 {counts['logout']}, 실패 {counts['login_failed']}  접속지 {where}")
    if not logins:
        lines.append("  없음")
    lines += ["", "[열람, 처리]"]
    for name, counts in works.items():
        lines.append(f"  {name}: " + ", ".join(f"{action} {n}" for action, n in counts.most_common()))
    if not works:
        lines.append("  없음")
    if seals:   # 직인 그림을 쓰지 않는 학교의 점검 글은 전과 같다
        lines += ["", "[직인을 넣은 인쇄]"] + seals
    carried = sum(1 for row in rows if (row.detail or "").startswith(CARRIED))
    if carried:
        flagged.append(f"  복구로 옮겨 붙인 줄 {carried}건, 덧붙임이 '{CARRIED}'으로 시작, 대상 번호는 복구 전 DB 기준")
    lines += ["", "[눈여겨볼 것]"] + (flagged or ["  없음"])
    return "\n".join(lines)


def valid_month(text: str) -> bool:
    return len(text) == 7 and text[4] == "-" and text[:4].isdigit() and text[5:].isdigit() and 1 <= int(text[5:]) <= 12


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # 결과를 파일로 돌려도(윈도 cp949) 멈추지 않게 — 이름의 그 밖 글자는 '?'
    month = argv[1] if len(argv) > 1 else last_month()
    if not valid_month(month):
        print("쓰는 법: python -m app.audit_report [YYYY-MM]", file=sys.stderr)
        return 2
    with SessionLocal() as db:
        print(report(db, month))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
