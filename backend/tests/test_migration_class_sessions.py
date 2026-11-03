"""F7 이행(b8c7d6e5f4a3): class_sessions 표와 assessment_runs.session_id — 올리면 생기고, 다시 올려도 안전하고, 내리면 사라지며, assessment_runs의 AUTOINCREMENT는 지켜진다.
하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "b8c7d6e5f4a3"
PREVIOUS = "a9b8c7d6e5f4"
HEAD = "d0e9f8a7b6c5"   # 코드의 head(F9-b neis_marks) — 새 이행을 더하면 여기도 바꾼다
COLUMNS = {"id", "counselor_id", "assessment_id", "school_year", "grade", "class_no", "code", "expires_at", "closed_at", "created_at"}


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def runs_autoincrement(db_path: Path) -> bool:
    with sqlite3.connect(db_path) as con:
        sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'assessment_runs'").fetchone()[0]
    return "AUTOINCREMENT" in sql.upper()


def test_class_sessions_table_and_runs_column_come_and_go(tmp_path):
    db = tmp_path / "class.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "class_sessions" not in tables_of(db) and "session_id" not in columns_of(db, "assessment_runs") and runs_autoincrement(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert "class_sessions" in tables_of(db) and columns_of(db, "class_sessions") == COLUMNS
    assert "session_id" in columns_of(db, "assessment_runs") and runs_autoincrement(db)  # ALTER로 더해 AUTOINCREMENT가 남는다
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0  # 다시 돌려도 그대로

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "class_sessions" not in tables_of(db) and "session_id" not in columns_of(db, "assessment_runs") and runs_autoincrement(db)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "class_sessions" in tables_of(db) and "session_id" in columns_of(db, "assessment_runs")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
