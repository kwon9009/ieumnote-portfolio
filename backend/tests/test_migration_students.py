import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "c1f3a2d4e5b6"
THIS = "d4e5f6a7b8c9"
HEAD = "a1b2c3d4e5f6"
PLAIN_HEAD = "d0e1f2a3b4c5"


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    """backend 폴더에서 alembic을 실행한다."""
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


def test_upgrade_moves_legacy_codes_into_seats_and_downgrade_puts_them_back(tmp_path):
    db = tmp_path / "mig.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.executemany(
            "INSERT INTO students (id, display_code, grade, counselor_id) VALUES (?, ?, ?, 1)",
            [
                (1, "중2-A-07", 2),
                (2, "중3-b-12", None),
                (3, "2-C-03", 1),
                (4, "임시-학생", None),
                (5, "중2-Z-99", 2),
            ],
        )
        con.execute(
            "INSERT INTO cases (id, student_id, status, risk_level, opened_at) VALUES (1, 1, 'open', 'crisis', '2026-05-12 00:00:00')"
        )
        con.execute(
            "INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (1, 1, 1, '2026-05-12 14:00:00', '첫 회기')"
        )

    done = alembic(db, "upgrade", PLAIN_HEAD)

    assert done.returncode == 0, done.stdout + done.stderr
    assert rows(db, "SELECT id, name, grade, class_no, number, birth_date FROM students ORDER BY id") == [
        (1, "중2-A-07", 2, 1, 7, None),
        (2, "중3-b-12", 3, 2, 12, None),
        (3, "2-C-03", 2, 3, 3, None),
        (4, "임시-학생", 0, 0, 4, None),
        (5, "중2-Z-99", 2, 26, 99, None),
    ]
    assert len(set(year for (year,) in rows(db, "SELECT school_year FROM students"))) == 1
    assert "display_code" not in [col[1] for col in rows(db, "PRAGMA table_info(students)")]
    assert rows(db, "SELECT concern_group, suicide_risk FROM students WHERE id = 1") == [(None, 0)]
    assert rows(db, "SELECT kind FROM session_notes WHERE id = 1") == [("student",)]
    assert rows(db, "SELECT student_id FROM cases") == [(1,)]
    assert rows(db, "PRAGMA foreign_key_check") == []
    with pytest.raises(sqlite3.IntegrityError):
        with sqlite3.connect(db) as con:
            con.execute(
                "INSERT INTO students (name, school_year, grade, class_no, number) "
                "VALUES ('겹침', (SELECT school_year FROM students WHERE id = 1), 2, 1, 7)"
            )

    assert alembic(db, "upgrade", "head").returncode == 0
    assert alembic(db, "downgrade", BEFORE).returncode == 0
    assert rows(db, "SELECT id, display_code FROM students ORDER BY id") == [
        (1, "중2-A-07"),
        (2, "중3-B-12"),
        (3, "중2-C-03"),
        (4, "중0-Z-04"),
        (5, "중2-Z-99"),
    ]
    assert alembic(db, "upgrade", "head").returncode == 0
    assert rows(db, "SELECT version_num FROM alembic_version") == [(HEAD,)]


def test_upgrade_refuses_legacy_codes_that_land_on_the_same_seat(tmp_path):
    db = tmp_path / "dup.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.executemany(
            "INSERT INTO students (display_code, grade, counselor_id) VALUES (?, ?, 1)",
            [("중2-A-07", 2), ("2-a-07", 2)],
        )

    result = alembic(db, "upgrade", "head")

    assert result.returncode != 0
    assert "2-1-07" in result.stdout + result.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(BEFORE,)]
    assert "display_code" in [col[1] for col in rows(db, "PRAGMA table_info(students)")]


def test_downgrade_refuses_when_two_school_years_share_a_seat(tmp_path):
    db = tmp_path / "down.db"
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        con.executemany(
            "INSERT INTO students (name, school_year, grade, class_no, number) VALUES (?, ?, 2, 1, 7)",
            [("올해", 2026), ("내년", 2027)],
        )

    result = alembic(db, "downgrade", BEFORE)

    assert result.returncode != 0
    assert "중2-A-07" in result.stdout + result.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]
    assert rows(db, "SELECT name FROM sqlite_master WHERE name LIKE '%alembic_tmp%'") == []
