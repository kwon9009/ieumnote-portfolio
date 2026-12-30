"""한 DB에서 갈라진 두 DB를 합친다. 체험판에서 쓴다(visitors.py).

휴대폰 여러 대가 동시에 답하면 요청이 여러 인스턴스로 흩어져 서로 다른 DB가 생긴다.
1. 트리거가 줄마다 마지막으로 고친 시각을 row_times에 적는다.
2. 합칠 때는 줄마다 나중에 고친 쪽을 남긴다. 지운 시각도 적어 두어 지운 줄이 되살아나지 않는다.
3. 새 줄의 id는 시각으로 만든다. 인스턴스마다 1씩 늘리면 서로 다른 줄이 같은 id를 갖는다.
같은 줄을 양쪽에서 고쳤으면 나중 것만 남는다.
"""

import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

NOW = "CAST((julianday('now') - 2440587.5) * 86400000 AS INTEGER)"  # 밀리초
FAST = "PRAGMA synchronous = OFF"  # 인스턴스가 꺼지면 사라질 DB라 디스크 쓰기를 기다리지 않는다

_lock, _last = threading.Lock(), 0


def new_number() -> int:
    """새 줄의 id. 1970년부터 센 마이크로초라 자바스크립트가 정확히 다루는 정수 범위 안에 있다."""
    global _last
    with _lock:
        _last = max(_last + 1, time.time_ns() // 1000)
        return _last


def number_new_rows(session, _context, _rows) -> None:
    """새 줄이 저장되기 전에 id를 붙인다."""
    for row in session.new:
        if getattr(row, "id", "") is None:
            row.id = new_number()


def key_columns(db: sqlite3.Connection) -> dict[str, list[str]]:
    """테이블별 기본 키 칸들."""
    names = [
        name
        for (name,) in db.execute(
            "SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT IN ('row_times', 'alembic_version') AND name NOT LIKE 'sqlite%'"
        )
    ]
    return {
        name: [column[1] for column in db.execute(f'PRAGMA main.table_info("{name}")') if column[5]] for name in names
    }


def key_of(columns: list[str], row: str = "") -> str:
    """기본 키를 꺼내는 SQL. 칸이 둘이면 '7/21'처럼 잇는다."""
    return " || '/' || ".join(f'{row}"{column}"' for column in columns)


def watch_rows(file: Path) -> None:
    """줄이 바뀔 때마다 시각을 적는 트리거를 만든다."""
    with closing(sqlite3.connect(file, isolation_level=None)) as db:
        db.execute(FAST)
        db.execute("BEGIN")
        db.execute(
            "CREATE TABLE row_times (name TEXT, row_key TEXT, at INTEGER, PRIMARY KEY (name, row_key)) WITHOUT ROWID"
        )
        for name, columns in key_columns(db).items():
            for change, row in (("INSERT", "NEW."), ("UPDATE", "NEW."), ("DELETE", "OLD.")):
                key = key_of(columns, row)
                before = f"SELECT at FROM row_times WHERE name = '{name}' AND row_key = {key}"
                db.execute(f"""CREATE TRIGGER "{name}_{change}" AFTER {change} ON "{name}" BEGIN
                    INSERT OR REPLACE INTO row_times VALUES ('{name}', {key}, max({NOW}, ifnull(({before}), 0) + 1)); END""")
        db.execute("COMMIT")


def merge(mine: Path, theirs: Path) -> None:
    """theirs에서 나중에 고친 줄을 mine으로 옮긴다."""
    with closing(sqlite3.connect(mine, isolation_level=None)) as db:
        db.execute(FAST)
        db.execute("ATTACH DATABASE ? AS other", (theirs.as_posix(),))
        db.execute("BEGIN IMMEDIATE")  # 다른 요청이 쓰는 중이면 끝날 때까지 기다린다
        db.execute("""CREATE TEMP TABLE later AS SELECT o.* FROM other.row_times AS o
            LEFT JOIN main.row_times AS m USING (name, row_key) WHERE o.at > ifnull(m.at, 0)""")
        for name, columns in key_columns(db).items():
            chosen = f"WHERE {key_of(columns)} IN (SELECT row_key FROM later WHERE name = '{name}')"
            db.execute(f'DELETE FROM main."{name}" {chosen}')  # 상대가 지운 줄
            # 학년, 반, 번호처럼 겹칠 수 없는 칸이 부딪치면 들어오는 줄을 남긴다
            db.execute(f'INSERT OR REPLACE INTO main."{name}" SELECT * FROM other."{name}" {chosen}')
        # 옮기면서 트리거가 적은 시각을 원래 시각으로 되돌린다
        db.execute("INSERT OR REPLACE INTO main.row_times SELECT * FROM later")
        # 한쪽에서 지운 학생의 검사처럼 가리키는 대상이 없어진 줄
        while orphans := db.execute("PRAGMA main.foreign_key_check").fetchall():
            for name, number, *_ in orphans:
                db.execute(f'DELETE FROM main."{name}" WHERE rowid = ?', (number,))
        db.execute("COMMIT")
