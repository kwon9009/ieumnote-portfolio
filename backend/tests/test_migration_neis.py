import os
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path

from app import check_encryption
from app.core import crypto

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "e1f2a3b4c5d6"
THIS = "f2a3b4c5d6e7"
HEAD = "a1b2c3d4e5f6"


def alembic(db_path: Path, *args: str, data_key: str | None = None) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "JWT_SECRET": "test-only-secret-" + "0" * 24,
        "PYTHONUTF8": "1",
    }
    if data_key is not None:
        env["DATA_KEY"] = data_key
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def rows(db_path: Path, sql: str, *params) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql, params).fetchall()


def encrypted_db(tmp_path: Path) -> Path:
    """칸을 암호화한 단계의 DB."""
    db = tmp_path / "notes.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, concern_group, suicide_risk, counselor_id) VALUES (1, '강하루', 2026, 2, 1, 7, ?, ?, 1)",
            (
                crypto.encrypt(crypto.pack(None, 16), "students.concern_group"),
                crypto.encrypt(crypto.pack(False, 16), "students.suicide_risk"),
            ),
        )
        con.execute(
            "INSERT INTO cases (id, student_id, status, risk_level, opened_at) VALUES (1, 1, 'open', ?, '2025-05-12 00:00:00')",
            (crypto.encrypt(crypto.pack("watch", 16), "cases.risk_level"),),
        )
        con.executemany(
            "INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (?, 1, 1, ?, ?)",
            [
                (1, "2026-05-12 14:00:00", crypto.encrypt(b"first", "session_notes.content")),
                (
                    2,
                    "2027-02-10 10:00:00",
                    crypto.encrypt(b"same school year, next calendar year", "session_notes.content"),
                ),
                (3, "2025-11-03 14:00:00", crypto.encrypt(b"last school year", "session_notes.content")),
            ],
        )
    return db


def test_upgrade_fills_the_new_columns_and_downgrade_removes_them(tmp_path):
    db = encrypted_db(tmp_path)
    done = alembic(db, "upgrade", "head")
    assert done.returncode == 0, done.stdout + done.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    for note_id, method, minutes, neis_type, neis_line, year, grade, class_no in rows(
        db,
        "SELECT id, method, minutes, neis_type, neis_line, school_year, grade, class_no FROM session_notes ORDER BY id",
    ):
        assert (method, minutes, neis_line) == ("in_person", None, None), note_id
        assert crypto.is_token(neis_type), note_id
        assert (year, grade, class_no) == ((2026, 2, 1) if note_id in (1, 2) else (2025, None, None)), note_id
    types = {f"{table}.{column}": column_type for table, column, column_type in check_encryption.encrypted_columns()}
    assert [
        types["session_notes.neis_type"].process_result_value(value, None)
        for (value,) in rows(db, "SELECT neis_type FROM session_notes")
    ] == [None, None, None]
    tokens = [value for (value,) in rows(db, "SELECT neis_type FROM session_notes")]
    assert len(set(tokens)) == 3
    checked = alembic(db, "check")
    assert checked.returncode == 0
    assert "No new upgrade operations detected" in checked.stdout + checked.stderr

    back = alembic(db, "downgrade", BEFORE)
    assert back.returncode == 0, back.stdout + back.stderr
    columns = {column[1] for column in rows(db, "PRAGMA table_info(session_notes)")}
    assert not columns & {"method", "minutes", "neis_type", "neis_line", "school_year", "grade", "class_no"}
    assert rows(db, "SELECT count(*) FROM session_notes") == [(3,)]
    assert alembic(db, "upgrade", "head").returncode == 0


def test_upgrade_resumes_after_a_stop_and_refuses_another_key(tmp_path):
    db = encrypted_db(tmp_path)
    other = alembic(db, "upgrade", "head", data_key=secrets.token_urlsafe(32))
    assert other.returncode != 0
    assert "풀 수 없는 암호문" in other.stderr
    assert "아무것도 바꾸지 않았습니다" in other.stderr
    columns = {column[1] for column in rows(db, "PRAGMA table_info(session_notes)")}
    assert "neis_type" not in columns
    assert rows(db, "SELECT version_num FROM alembic_version") == [(BEFORE,)]
    with sqlite3.connect(db) as con:
        for sql in (
            "ALTER TABLE session_notes ADD COLUMN method VARCHAR(12) NOT NULL DEFAULT 'in_person'",
            "ALTER TABLE session_notes ADD COLUMN minutes INTEGER",
            "ALTER TABLE session_notes ADD COLUMN neis_type TEXT",
        ):
            con.execute(sql)
    done = alembic(db, "upgrade", "head")
    assert done.returncode == 0, done.stdout + done.stderr
    assert all(crypto.is_token(value) for (value,) in rows(db, "SELECT neis_type FROM session_notes"))
    assert rows(db, "SELECT school_year, grade FROM session_notes WHERE id = 1") == [(2026, 2)]


def test_server_asks_for_the_migration_on_a_db_before_it(tmp_path):
    from app.database import make_engine

    db = encrypted_db(tmp_path)
    engine = make_engine(f"sqlite:///{db}")
    try:
        with engine.connect() as connection:
            try:
                check_encryption.startup_check(connection)
            except RuntimeError as error:
                assert f"마이그레이션 단계({BEFORE})가 지금 코드({HEAD})보다 낮습니다" in str(error)
                assert "alembic upgrade head" in str(error)
            else:
                raise AssertionError("마이그레이션 전 DB인데 시작 검사가 통과했다")
    finally:
        engine.dispose()
