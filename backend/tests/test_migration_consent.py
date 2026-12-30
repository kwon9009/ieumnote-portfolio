import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "b8c9d0e1f2a3"
THIS = "c9d0e1f2a3b4"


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


def test_upgrade_adds_consent_columns_and_downgrade_refuses_while_consent_is_recorded(tmp_path):
    db = tmp_path / "consent.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, counselor_id) VALUES (1, '강하루', 2026, 2, 1, 7, 1)"
        )

    assert alembic(db, "upgrade", "head").returncode == 0

    assert rows(db, "SELECT name, consent_at, consent_by FROM students") == [("강하루", None, None)]
    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET consent_at = '2026-03-04', consent_by = 'guardian' WHERE id = 1")

    refused = alembic(db, "downgrade", BEFORE)

    assert refused.returncode != 0
    assert "상담 동의가 적힌 학생이 1명 있어" in refused.stdout + refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]
    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET consent_at = NULL, consent_by = NULL")

    assert alembic(db, "downgrade", BEFORE).returncode == 0

    cols = [col[1] for col in rows(db, "PRAGMA table_info(students)")]
    assert "consent_at" not in cols
    assert "consent_by" not in cols
    assert rows(db, "SELECT name, birth_date FROM students") == [("강하루", None)]
