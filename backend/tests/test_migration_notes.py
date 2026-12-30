import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "a7b8c9d0e1f2"
THIS = "b8c9d0e1f2a3"
PLAIN_HEAD = "d0e1f2a3b4c5"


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


def rows(db_path: Path, sql: str) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql).fetchall()


def test_upgrade_adds_discarded_at_and_downgrade_refuses_while_notes_are_discarded(tmp_path):
    db = tmp_path / "notes.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, counselor_id) VALUES (1, '강하루', 2026, 2, 1, 7, 1)"
        )
        con.execute(
            "INSERT INTO cases (id, student_id, status, risk_level, opened_at) VALUES (1, 1, 'open', 'none', '2026-05-12 00:00:00')"
        )
        con.execute(
            "INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (1, 1, 1, '2026-05-12 14:00:00', '첫 회기')"
        )

    assert alembic(db, "upgrade", PLAIN_HEAD).returncode == 0

    assert rows(db, "SELECT id, content, discarded_at FROM session_notes") == [(1, "첫 회기", None)]
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("UPDATE session_notes SET discarded_at = '2026-10-27 09:00:00' WHERE id = 1")

    refused = alembic(db, "downgrade", BEFORE)

    assert refused.returncode != 0
    assert "지운 일지가 1건 있어" in refused.stdout + refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]
    with sqlite3.connect(db) as con:
        con.execute("UPDATE session_notes SET discarded_at = NULL")

    assert alembic(db, "downgrade", BEFORE).returncode == 0

    assert "discarded_at" not in [col[1] for col in rows(db, "PRAGMA table_info(session_notes)")]
    assert rows(db, "SELECT id, content FROM session_notes") == [(1, "첫 회기")]
