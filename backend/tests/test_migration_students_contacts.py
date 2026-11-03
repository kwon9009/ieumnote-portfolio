"""F9-a2-② 이행(c6d7e8f9a0b1): students에 연락처 묶음 세 칸(phone · guardians · agencies) — 올리면 생기고(값은 비어 있음), 다시 올려도 안전하고,
연락처가 적힌 학생이 있으면 내리지 못하며, 없으면 내려가고 다시 올라간다. 하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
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
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def columns_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute("PRAGMA table_info(students)")}


def test_contact_columns_come_and_go_but_not_over_written_contacts(tmp_path):
    db = tmp_path / "contacts.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number) VALUES (1, '가', 2026, 2, 1, 7)")
    assert not (columns_of(db) & COLUMNS)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT phone, guardians, agencies FROM students WHERE id = 1").fetchone() == (None, None, None)   # 옛 학생은 비어 있다
    assert alembic(db, "upgrade", THIS).returncode == 0 and COLUMNS <= columns_of(db)   # 다시 돌려도 그대로

    with sqlite3.connect(db) as con:   # 연락처가 적힌 학생(암호문 자리엔 아무 글자나) — 내리기 거절
        con.execute("UPDATE students SET guardians = 'enc:v1:xxxx' WHERE id = 1")
    refused = alembic(db, "downgrade", PREVIOUS)
    assert refused.returncode != 0 and "연락처가 적힌 학생이 1명 있어 되돌릴 수 없습니다" in refused.stderr
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        con.execute("UPDATE students SET guardians = NULL WHERE id = 1")   # 시험에서만 — 앱에선 학생 정보 창에서 비운다

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db) & COLUMNS)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM students WHERE id = 1").fetchone() == ("가",)   # 학생은 그대로
    assert alembic(db, "upgrade", "head").returncode == 0
    assert COLUMNS <= columns_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [("d0e9f8a7b6c5",)]   # 코드의 head(F9-b-②b neis_official_names) — 새 이행을 더하면 여기도 바꾼다
