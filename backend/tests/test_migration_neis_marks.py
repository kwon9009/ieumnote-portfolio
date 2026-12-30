import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "c9d8e7f6a5b4"
PREVIOUS = "b8c7d6e5f4a3"
HEAD = "a1b2c3d4e5f6"
ADDED = {
    "session_notes": {"neis_title", "neis_uploaded_at"},
    "schedule_items": {"neis_title", "neis_uploaded_at"},
    "counselors": {"ledger_until"},
}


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


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def has_added(db_path: Path) -> bool:
    return all(names <= columns_of(db_path, table) for table, names in ADDED.items())


def has_none(db_path: Path) -> bool:
    return all(not (names & columns_of(db_path, table)) for table, names in ADDED.items())


def test_neis_mark_columns_come_and_go(tmp_path):
    db = tmp_path / "marks.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert has_none(db)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, suicide_risk) VALUES (1, '학생', 2026, 2, 1, 7, '0')"
        )
        con.execute(
            "INSERT INTO session_notes (id, student_id, counselor_id, held_at, content) VALUES (1, 1, 1, '2026-10-29 14:00:00', 'c')"
        )

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert has_added(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT neis_title, neis_uploaded_at FROM session_notes").fetchall() == [(None, None)]
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert has_none(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT content FROM session_notes").fetchall() == [("c",)]
    assert alembic(db, "upgrade", "head").returncode == 0
    assert has_added(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
