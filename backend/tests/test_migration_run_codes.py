"""F6 이행(a9b8c7d6e5f4): run_codes 표 — 올리면 생기고, 다시 올려도 안전하고, 내리면 사라지며(코드는 임시 값), 다시 올라간다.
하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "a9b8c7d6e5f4"
PREVIOUS = "e8f9a0b1c2d3"
HEAD = "b8c7d6e5f4a3"   # 코드의 head(F7 class_sessions) — 새 이행을 더하면 여기도 바꾼다
COLUMNS = {"id", "run_id", "code", "key", "expires_at", "opened_at", "created_by", "created_at"}


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute("PRAGMA table_info(run_codes)")}


def test_run_codes_table_comes_and_goes(tmp_path):
    db = tmp_path / "codes.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "run_codes" not in tables_of(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert "run_codes" in tables_of(db) and columns_of(db) == COLUMNS
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        assert any(row[1] == "ix_run_codes_code" for row in con.execute("PRAGMA index_list(run_codes)"))
    assert alembic(db, "upgrade", THIS).returncode == 0 and "run_codes" in tables_of(db)  # 다시 돌려도 그대로

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "run_codes" not in tables_of(db)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "run_codes" in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]  # head는 F7 이행(class_sessions)
