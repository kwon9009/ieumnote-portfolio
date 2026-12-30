"""한 DB에서 갈라져 저마다 고쳐진 두 DB를 합친다 (체험판. visitors.py가 쓴다).

휴대폰 여러 대가 함께 답하면 요청이 여러 서버로 흩어져, 서버마다 다른 휴대폰의 답이 든 DB가 생긴다. 하나를 고르면 나머지의 답이 사라지므로 합친다.
1. 줄마다 마지막으로 고친 때를 row_times 표에 적는다. DB의 트리거가 적으므로 앱의 코드는 이 일을 모른다.
2. 두 DB를 줄마다 견주어 나중에 고친 쪽을 남긴다. 지운 때도 적혀 있어, 지운 줄이 옛 자료에서 되살아나지 않는다.
3. 새 줄의 번호는 시각으로 만든다. DB가 차례로 매기는 번호를 쓰면, 두 서버에서 만든 서로 다른 줄이 같은 번호를 갖는다.
같은 줄을 양쪽에서 고쳤으면 먼저 고친 것은 사라진다. 휴대폰은 저마다 제 검사의 줄만 고치므로 답끼리는 부딪치지 않는다.
"""
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

NOW = "CAST((julianday('now') - 2440587.5) * 86400000 AS INTEGER)"   # 지금(1970년부터 센 밀리초)
FAST = "PRAGMA synchronous = OFF"   # 서버가 꺼지면 함께 사라질 DB라, 디스크에 닿기를 기다리지 않는다

_lock, _last = threading.Lock(), 0


def new_number() -> int:
    """새 줄의 번호: 지금 시각(1970년부터 센 백만분의 1초). 같은 때에 여러 줄을 만들면 하나씩 올린다.
    16자리라, 화면의 자바스크립트가 틀리지 않고 다루는 정수(약 9007조까지) 안에 든다"""
    global _last
    with _lock:
        _last = max(_last + 1, time.time_ns() // 1000)
        return _last


def number_new_rows(session, _context, _rows) -> None:
    """세션이 새 줄을 DB에 넣기 바로 전에 번호를 붙인다. 번호가 이미 있거나 번호 칸이 없는 줄은 그대로 둔다"""
    for row in session.new:
        if getattr(row, "id", "") is None:
            row.id = new_number()


def key_columns(db: sqlite3.Connection) -> dict[str, list[str]]:
    """표마다 줄 하나를 가리키는 칸들. 거의 모두 id 하나다"""
    names = [name for (name,) in db.execute("SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT IN ('row_times', 'alembic_version') AND name NOT LIKE 'sqlite%'")]
    return {name: [column[1] for column in db.execute(f'PRAGMA main.table_info("{name}")') if column[5]] for name in names}


def key_of(columns: list[str], row: str = "") -> str:
    """줄을 가리키는 값을 꺼내는 SQL. 칸이 둘이면 '7/21'처럼 잇는다"""
    return " || '/' || ".join(f'{row}"{column}"' for column in columns)


def watch_rows(file: Path) -> None:
    """이 DB에서 줄이 생기거나 바뀌거나 지워질 때마다 그때를 적게 한다.
    한 줄의 때는 늘 앞의 때보다 크게 적는다: 서버끼리 시계가 조금 어긋나도, 이어서 고친 것이 앞의 것에 밀리지 않는다"""
    with closing(sqlite3.connect(file, isolation_level=None)) as db:
        db.execute(FAST)
        db.execute("BEGIN")
        db.execute("CREATE TABLE row_times (name TEXT, row_key TEXT, at INTEGER, PRIMARY KEY (name, row_key)) WITHOUT ROWID")
        for name, columns in key_columns(db).items():
            for change, row in (("INSERT", "NEW."), ("UPDATE", "NEW."), ("DELETE", "OLD.")):
                key = key_of(columns, row)
                before = f"SELECT at FROM row_times WHERE name = '{name}' AND row_key = {key}"
                db.execute(f"""CREATE TRIGGER "{name}_{change}" AFTER {change} ON "{name}" BEGIN
                    INSERT OR REPLACE INTO row_times VALUES ('{name}', {key}, max({NOW}, ifnull(({before}), 0) + 1)); END""")
        db.execute("COMMIT")


def merge(mine: Path, theirs: Path) -> None:
    """theirs에서 나중에 고친 줄을 mine으로 옮긴다. theirs는 그대로 둔다"""
    with closing(sqlite3.connect(mine, isolation_level=None)) as db:
        db.execute(FAST)
        db.execute("ATTACH DATABASE ? AS other", (theirs.as_posix(),))
        db.execute("BEGIN IMMEDIATE")   # 이 서버에서 다른 요청이 적는 중이면 다 적을 때까지 기다린다
        db.execute("""CREATE TEMP TABLE later AS SELECT o.* FROM other.row_times AS o
            LEFT JOIN main.row_times AS m USING (name, row_key) WHERE o.at > ifnull(m.at, 0)""")
        for name, columns in key_columns(db).items():
            chosen = f"WHERE {key_of(columns)} IN (SELECT row_key FROM later WHERE name = '{name}')"
            db.execute(f'DELETE FROM main."{name}" {chosen}')   # 저쪽에서 지운 줄은 여기서 끝난다
            db.execute(f'INSERT OR REPLACE INTO main."{name}" SELECT * FROM other."{name}" {chosen}')   # 학년, 반, 번호처럼 겹치면 안 되는 칸이 여기 줄과 부딪치면 들어오는 줄만 남는다
        db.execute("INSERT OR REPLACE INTO main.row_times SELECT * FROM later")   # 옮기는 동안 트리거가 적은 때를 원래 고친 때로 되돌린다
        while orphans := db.execute("PRAGMA main.foreign_key_check").fetchall():   # 한쪽에서 지운 학생의 검사에 다른 쪽에서 답한 것처럼, 가리키는 곳이 사라진 줄
            for name, number, *_ in orphans:
                db.execute(f'DELETE FROM main."{name}" WHERE rowid = ?', (number,))
        db.execute("COMMIT")
