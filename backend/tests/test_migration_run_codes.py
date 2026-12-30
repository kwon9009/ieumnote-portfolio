import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "a9b8c7d6e5f4"
PREVIOUS = "e8f9a0b1c2d3"
HEAD = "a1b2c3d4e5f6"
COLUMNS = {"id", "run_id", "code", "key", "expires_at", "opened_at", "created_by", "created_at"}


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


def columns_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute("PRAGMA table_info(run_codes)")}


def test_run_codes_table_comes_and_goes(tmp_path):
    db = tmp_path / "codes.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "run_codes" not in tables_of(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert "run_codes" in tables_of(db)
    assert columns_of(db) == COLUMNS
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        assert any(row[1] == "ix_run_codes_code" for row in con.execute("PRAGMA index_list(run_codes)"))
    assert alembic(db, "upgrade", THIS).returncode == 0
    assert "run_codes" in tables_of(db)

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "run_codes" not in tables_of(db)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "run_codes" in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
