"""F25-i 이행(d8e9f0a1b2c3): class_session_students 표. 올리면 생기고, 다시 올려도 안전하고, 내리면 사라진다. 다른 표는 건드리지 않는다.
하위 프로세스 alembic(임시 DB와 무작위 비밀을 쓴다. 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "d8e9f0a1b2c3"
PREVIOUS = "c7d8e9f0a1b2"
HEAD = "d8e9f0a1b2c3"   # 코드의 head. 새 이행을 더하면 여기도 바꾼다
TABLE = "class_session_students"


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_class_session_students_table_comes_and_goes(tmp_path):
    db = tmp_path / "picked.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    before = tables_of(db)
    assert TABLE not in before and "class_sessions" in before

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert tables_of(db) == before | {TABLE}
    with sqlite3.connect(db) as con:
        columns = con.execute(f"PRAGMA table_info({TABLE})").fetchall()   # (순서, 이름, 형, NOT NULL, 기본값, 기본 키 안의 순서)
        assert [(row[1], row[3], row[5]) for row in columns] == [("session_id", 1, 1), ("student_id", 1, 2)]   # 두 칸이 함께 기본 키다
        assert {row[2] for row in con.execute(f"PRAGMA foreign_key_list({TABLE})")} == {"class_sessions", "students"}
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0   # 다시 돌려도 그대로

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert tables_of(db) == before
    assert alembic(db, "upgrade", "head").returncode == 0
    assert TABLE in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
