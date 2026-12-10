"""F18-d 이행(b1c2d3e4f5a6): drawing_records · drawing_images 두 표 — 올리면 생기고(기존 줄은 그대로), 다시 올려도 안전하고, 내리면 사라진다(다른 표는 그대로).
하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "b1c2d3e4f5a6"
PREVIOUS = "54c99dcf8262"
HEAD = "f0a1b2c3d4e5"   # 코드의 head — 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> list[str]:
    with sqlite3.connect(db_path) as con:
        return [row[1] for row in con.execute(f"PRAGMA table_info({table})")]


def test_drawing_tables_come_and_go(tmp_path):
    db = tmp_path / "drawings.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert not {"drawing_records", "drawing_images"} & tables_of(db)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number, counselor_id, suicide_risk) VALUES (1, '강하루', 2026, 2, 1, 7, 1, 'enc:v1:x')")

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert {"drawing_records", "drawing_images"} <= tables_of(db)
    assert columns_of(db, "drawing_records") == ["id", "student_id", "counselor_id", "kind", "tested_on", "minutes", "layout", "inquiry", "observation", "opinion", "created_at", "updated_at"]
    assert columns_of(db, "drawing_images") == ["id", "record_id", "part", "content_type", "size", "data", "created_at"]
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM students").fetchall() == [("강하루",)]   # 기존 줄은 그대로
        con.execute("INSERT INTO drawing_records (id, student_id, counselor_id, kind, tested_on, layout) VALUES (1, 1, 1, 'htp', '2026-11-02', 'separate')")
        con.execute("INSERT INTO drawing_images (record_id, part, content_type, size, data) VALUES (1, 'house', 'image/png', 3, 'enc:v1:x')")
        assert con.execute("SELECT created_at FROM drawing_records").fetchone()[0] is not None   # 기본값이 채운다
        indexes = {row[1] for row in con.execute("PRAGMA index_list(drawing_images)")}
        assert "ix_drawing_images_record_id" in indexes
    assert alembic(db, "upgrade", "head").returncode == 0   # 다시 올려도 안전
    assert alembic(db, "current").stdout.strip().startswith(HEAD)

    back = alembic(db, "downgrade", PREVIOUS)

    assert back.returncode == 0, back.stderr
    assert not {"drawing_records", "drawing_images"} & tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM students").fetchall() == [("강하루",)]
