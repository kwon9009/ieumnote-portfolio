import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "d5e6f7a8b9c0"
PREVIOUS = "f2a1b0c9d8e7"
HEAD = "a1b2c3d4e5f6"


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


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def test_transcripts_table_and_consent_columns_come_and_go(tmp_path):
    db = tmp_path / "transcripts.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "transcripts" not in tables_of(db)
    assert "recording_consent_at" not in columns_of(db, "students")
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, counselor_id, suicide_risk) VALUES (1, '강하루', 2026, 2, 1, 7, 1, 'enc:v1:x')"
        )

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert columns_of(db, "transcripts") == {
        "id",
        "note_id",
        "counselor_id",
        "source",
        "status",
        "file_name",
        "audio_path",
        "audio_seconds",
        "audio_deleted_at",
        "progress",
        "error",
        "segments",
        "language",
        "model_name",
        "transcribed_at",
        "confirmed_at",
        "confirmed_by",
        "created_at",
    }
    assert {"recording_consent_at", "recording_consent_note"} <= columns_of(db, "students")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name, recording_consent_at, recording_consent_note FROM students").fetchall() == [
            ("강하루", None, None)
        ]
        con.execute(
            "INSERT INTO session_notes (id, student_id, counselor_id, held_at, content, kind, method, pre_intake) VALUES (1, 1, 1, '2026-08-12 14:00', 'enc:v1:x', 'student', 'in_person', 0)"
        )
        con.execute(
            "INSERT INTO transcripts (id, note_id, counselor_id, source, status, segments) VALUES (1, 1, 1, 'typed', 'done', 'enc:v1:y')"
        )
        assert con.execute("SELECT progress, language FROM transcripts").fetchall() == [(0, "ko")]
        con.execute("UPDATE students SET recording_consent_at = '2026-08-07' WHERE id = 1")
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("PRAGMA index_list(transcripts)").fetchall()
        try:
            con.execute(
                "INSERT INTO transcripts (id, note_id, counselor_id, source, status) VALUES (2, 1, 1, 'typed', 'done')"
            )
            assert False, "한 회기에 축어록 둘이 들어갔다"
        except sqlite3.IntegrityError:
            pass

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "transcripts" not in tables_of(db)
    assert "recording_consent_at" not in columns_of(db, "students")
    assert "recording_consent_note" not in columns_of(db, "students")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name, suicide_risk FROM students").fetchall() == [("강하루", "enc:v1:x")]
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "transcripts" in tables_of(db)
    assert "recording_consent_note" in columns_of(db, "students")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
