"""마이그레이션 테스트에 함께 쓰는 함수."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def alembic(db_path: Path, *args: str, data_key: str | None = None, cp949: bool = False) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "JWT_SECRET": "test-only-secret-" + "0" * 24,
        "PYTHONUTF8": "1",
    }
    if data_key is not None:
        env["DATA_KEY"] = data_key
    if cp949:
        env.update(PYTHONUTF8="0", PYTHONIOENCODING="cp949")
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="cp949" if cp949 else "utf-8",
        errors="replace",
    )


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def rows(db_path: Path, sql: str, *params) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql, params).fetchall()
