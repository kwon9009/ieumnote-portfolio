"""F9-a2-①a 이행(a4b5c6d7e8f9): 학생 없는 일정의 나이스 칸 다섯 — 올리면 칸이 생기고(값은 전부 비어 있음), 내리면 사라지고, 다시 올려도 안전하다.
test_migration_neis와 같이 하위 프로세스 alembic으로(conftest의 무작위 DATA_KEY · 임시 DB — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "a4b5c6d7e8f9"
PREVIOUS = "f2a3b4c5d6e7"
HEAD = "d5e6f7a8b9c0"   # 코드의 head(F7 class_sessions) — 새 이행을 더하면 여기도 바꾼다
COLUMNS = {"neis_group", "neis_type", "minutes", "headcount", "neis_line"}


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def columns_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute("PRAGMA table_info(schedule_items)")}


def test_schedule_neis_columns_come_and_go(tmp_path):
    db = tmp_path / "schedule.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db) & COLUMNS)
    done = alembic(db, "upgrade", THIS)
    assert done.returncode == 0, done.stderr
    assert COLUMNS <= columns_of(db)
    assert alembic(db, "upgrade", THIS).returncode == 0 and COLUMNS <= columns_of(db)   # 다시 돌려도 그대로
    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db) & COLUMNS)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
