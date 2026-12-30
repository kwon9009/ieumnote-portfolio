import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "c6d7e8f9a0b1"
PREVIOUS = "b5c6d7e8f9a0"
COLUMNS = {"phone", "guardians", "agencies"}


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


def columns_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute("PRAGMA table_info(students)")}


def test_contact_columns_come_and_go_but_not_over_written_contacts(tmp_path):
    db = tmp_path / "contacts.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number) VALUES (1, '가', 2026, 2, 1, 7)"
        )
    assert not (columns_of(db) & COLUMNS)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT phone, guardians, agencies FROM students WHERE id = 1").fetchone() == (
            None,
            None,
            None,
        )
    assert alembic(db, "upgrade", THIS).returncode == 0
    assert COLUMNS <= columns_of(db)

    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET guardians = 'enc:v1:xxxx' WHERE id = 1")
    refused = alembic(db, "downgrade", PREVIOUS)
    assert refused.returncode != 0
    assert "연락처가 적힌 학생이 1명 있어 되돌릴 수 없습니다" in refused.stderr
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        con.execute("UPDATE students SET guardians = NULL WHERE id = 1")

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db) & COLUMNS)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM students WHERE id = 1").fetchone() == ("가",)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [("a1b2c3d4e5f6",)]
