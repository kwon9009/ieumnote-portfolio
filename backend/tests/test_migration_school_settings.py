"""F14-a 이행(f2a1b0c9d8e7): school_settings 표와 counselors의 나이스 값 두 칸 — 올리면 생기고(기존 상담사 줄은 그대로, 새 칸은 NULL), 다시 올려도 안전하고,
내리면 사라진다(상담사 줄 · 다른 칸은 그대로). 하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "f2a1b0c9d8e7"
PREVIOUS = "e1f0a9b8c7d6"
HEAD = "a1b2c3d4e5f6"   # F20-b: counselors.pin_hash (잠금 해제 PIN)   # 코드의 head — 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def test_school_settings_and_counselor_columns_come_and_go(tmp_path):
    db = tmp_path / "settings.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "school_settings" not in tables_of(db) and "neis_category" not in columns_of(db, "counselors")
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role, ledger_until) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor', '2026-08-31')")

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert columns_of(db, "school_settings") == {"id", "name", "wee", "second_term_from", "periods", "updated_by", "updated_at"}
    assert {"neis_category", "neis_affiliation"} <= columns_of(db, "counselors")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name, ledger_until, neis_category, neis_affiliation FROM counselors").fetchall() == [("상담사", "2026-08-31", None, None)]   # 있던 줄은 그대로, 새 칸은 비어 있다
        con.execute("INSERT INTO school_settings (id, name, wee, second_term_from, periods, updated_by, updated_at) VALUES (1, '이음중학교', 'Wee클래스', '09-01', '[\"09:00\"]', 1, '2026-11-05 09:00:00')")
        con.execute("UPDATE counselors SET neis_category = '순회상담', neis_affiliation = '전문상담사' WHERE id = 1")
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0   # 다시 돌려도 그대로

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "school_settings" not in tables_of(db) and "neis_category" not in columns_of(db, "counselors") and "neis_affiliation" not in columns_of(db, "counselors")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name, ledger_until FROM counselors").fetchall() == [("상담사", "2026-08-31")]
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "school_settings" in tables_of(db) and "neis_affiliation" in columns_of(db, "counselors")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
