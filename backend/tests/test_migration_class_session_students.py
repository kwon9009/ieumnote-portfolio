import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "d8e9f0a1b2c3"
PREVIOUS = "c7d8e9f0a1b2"
HEAD = "a1b2c3d4e5f6"
TABLE = "class_session_students"


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "JWT_SECRET": "test-only-secret-" + "0" * 24,
        "PYTHONUTF8": "1",
    }
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_class_session_students_table_comes_and_goes(tmp_path):
    db = tmp_path / "picked.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    before = tables_of(db)
    assert TABLE not in before
    assert "class_sessions" in before

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert tables_of(db) == before | {TABLE}
    with sqlite3.connect(db) as con:
        columns = con.execute(f"PRAGMA table_info({TABLE})").fetchall()
        assert [(row[1], row[3], row[5]) for row in columns] == [("session_id", 1, 1), ("student_id", 1, 2)]
        assert {row[2] for row in con.execute(f"PRAGMA foreign_key_list({TABLE})")} == {"class_sessions", "students"}
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert tables_of(db) == before
    assert alembic(db, "upgrade", "head").returncode == 0
    assert TABLE in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
