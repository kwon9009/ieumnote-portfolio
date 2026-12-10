"""F25-q 이행(a1b2c3d4e5f6): school_seals 표. 올리면 빈 표가 생기고(있던 줄은 그대로), 다시 올려도 안전하고, 내리면 사라진다(다른 표는 그대로).
하위 프로세스 alembic(임시 DB와 무작위 비밀. 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "a1b2c3d4e5f6"
PREVIOUS = "f0a1b2c3d4e5"
HEAD = "a1b2c3d4e5f6"   # 코드의 head. 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> list[tuple]:
    with sqlite3.connect(db_path) as con:
        return [(row[1], row[2], row[3]) for row in con.execute(f"PRAGMA table_info({table})")]   # 이름, 타입, NOT NULL


def test_seal_table_comes_and_goes(tmp_path):
    db = tmp_path / "seals.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "school_seals" not in tables_of(db)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.execute("INSERT INTO school_settings (id, name, wee, second_term_from, periods, updated_at) VALUES (1, '이음중학교', 'Wee클래스', '09-01', '[\"09:00\"]', '2026-12-09 21:00:00')")
    before = tables_of(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert tables_of(db) == before | {"school_seals"}
    assert columns_of(db, "school_seals") == [("id", "INTEGER", 1), ("content_type", "VARCHAR(20)", 1), ("size", "INTEGER", 1), ("data", "TEXT", 1),
                                               ("uploaded_by", "INTEGER", 0), ("uploaded_at", "DATETIME", 1)]
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM school_seals").fetchone() == (0,)   # 처음에는 직인 그림이 없다
        assert con.execute("SELECT name FROM school_settings").fetchall() == [("이음중학교",)]   # 있던 줄은 그대로
        assert con.execute("PRAGMA foreign_key_list(school_seals)").fetchall()[0][2:5] == ("counselors", "uploaded_by", "id")
        con.execute("INSERT INTO school_seals (id, content_type, size, data, uploaded_by, uploaded_at) VALUES (1, 'image/png', 3, 'enc:v1:x', 1, '2026-12-09 21:00:00')")
    assert alembic(db, "upgrade", "head").returncode == 0   # 다시 올려도 안전
    assert alembic(db, "current").stdout.strip().startswith(HEAD)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT content_type, data FROM school_seals").fetchall() == [("image/png", "enc:v1:x")]

    back = alembic(db, "downgrade", PREVIOUS)

    assert back.returncode == 0, back.stderr
    assert tables_of(db) == before
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM school_settings").fetchall() == [("이음중학교",)]
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(PREVIOUS,)]
