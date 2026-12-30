import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "a4b5c6d7e8f9"
PREVIOUS = "f2a3b4c5d6e7"
HEAD = "a1b2c3d4e5f6"
COLUMNS = {"neis_group", "neis_type", "minutes", "headcount", "neis_line"}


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
    assert alembic(db, "upgrade", THIS).returncode == 0
    assert COLUMNS <= columns_of(db)
    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db) & COLUMNS)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
