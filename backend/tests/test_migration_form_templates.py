"""F9-b-④ 이행(e1f0a9b8c7d6): form_templates 표 — 올리면 생기고(kind 유니크), 다시 올려도 안전하고, 내리면 사라진다(다른 표의 줄은 그대로).
하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "e1f0a9b8c7d6"
PREVIOUS = "d0e9f8a7b6c5"
HEAD = "d8e9f0a1b2c3"   # 코드의 head — 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def test_form_templates_table_comes_and_goes(tmp_path):
    db = tmp_path / "forms.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "form_templates" not in tables_of(db)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert columns_of(db, "form_templates") == {"id", "kind", "spec", "updated_by", "updated_at"}
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO form_templates (kind, spec, updated_by, updated_at) VALUES ('ledger', '{}', 1, '2026-11-04 09:00:00')")
        try:
            con.execute("INSERT INTO form_templates (kind, spec, updated_by, updated_at) VALUES ('ledger', '{}', 1, '2026-11-04 09:01:00')")
            raise AssertionError("문서마다 한 줄이어야 한다(kind 유니크)")
        except sqlite3.IntegrityError:
            pass
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0   # 다시 돌려도 그대로

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "form_templates" not in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM counselors").fetchall() == [("상담사",)]
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "form_templates" in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
