import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "d7e8f9a0b1c2"
PREVIOUS = "c6d7e8f9a0b1"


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


def test_kinds_fold_into_four_types_and_logs_find_their_schedule(tmp_path):
    db = tmp_path / "types.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, name, password_hash, role) VALUES (1, 'a@b.kr', '가', 'x', 'counselor')"
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number) VALUES (1, '가', 2026, 2, 1, 7)"
        )
        con.execute(
            "INSERT INTO cases (id, student_id, risk_level, status, opened_at) VALUES (1, 1, 'none', 'open', '2026-05-01 10:00:00')"
        )
        rows = [
            (1, 1, "counseling", None, "2026-10-20 10:00:00", "done"),
            (2, 1, "guardian", None, "2026-10-21 16:00:00", "planned"),
            (3, 1, "retest", "phq_a", "2026-10-22 13:00:00", "planned"),
            (4, None, "class_test", "gad_7", "2026-10-23 11:00:00", "planned"),
            (5, None, "meeting", None, "2026-10-24 15:00:00", "planned"),
            (6, None, "admin", None, "2026-10-25 15:00:00", "planned"),
            (7, None, "other", None, "2026-10-26 09:00:00", "planned"),
            (8, 1, "counseling", None, "2026-10-27 10:00:00", "done"),
            (9, 1, "counseling", None, "2026-10-27 10:00:00", "done"),
        ]
        for sid, student, kind, assessment, when, status_ in rows:
            con.execute(
                "INSERT INTO schedule_items (id, counselor_id, student_id, kind, assessment_id, starts_at, status, source) VALUES (?, 1, ?, ?, ?, ?, ?, 'manual')",
                (sid, student, kind, assessment, when, status_),
            )
        con.execute("UPDATE schedule_items SET neis_group = '교내외의뢰' WHERE id = 5")
        # 1번 일정과 같은 시각, 일정이 둘인 시각(8번과 9번), 일정이 없는 시각
        for nid, when in ((1, "2026-10-20 10:00:00"), (2, "2026-10-27 10:00:00"), (3, "2026-09-01 10:00:00")):
            con.execute(
                "INSERT INTO session_notes (id, student_id, case_id, counselor_id, held_at, kind, content, method) VALUES (?, 1, 1, 1, ?, 'student', 'x', 'in_person')",
                (nid, when),
            )
    assert "relation" not in columns_of(db, "schedule_items")
    assert "schedule_id" not in columns_of(db, "session_notes")

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    with sqlite3.connect(db) as con:
        kinds = dict(
            con.execute("SELECT id, kind || '/' || COALESCE(relation, '-') FROM schedule_items ORDER BY id").fetchall()
        )
        assert kinds == {
            1: "student/student",
            2: "student/guardian",
            3: "student/student",
            4: "program/-",
            5: "admin/-",
            6: "admin/-",
            7: "other/-",
            8: "student/student",
            9: "student/student",
        }
        assert con.execute("SELECT assessment_id FROM schedule_items WHERE id = 3").fetchone() == ("phq_a",)
        assert con.execute("SELECT neis_group FROM schedule_items WHERE id = 5").fetchone() == ("교내외의뢰",)
        assert con.execute("SELECT id, schedule_id FROM session_notes ORDER BY id").fetchall() == [
            (1, 1),
            (2, None),
            (3, None),
        ]
    assert alembic(db, "upgrade", THIS).returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT schedule_id FROM session_notes WHERE id = 1").fetchone() == (1,)

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "relation" not in columns_of(db, "schedule_items")
    assert "schedule_id" not in columns_of(db, "session_notes")
    with sqlite3.connect(db) as con:
        kinds = dict(con.execute("SELECT id, kind FROM schedule_items ORDER BY id").fetchall())
        assert kinds == {
            1: "counseling",
            2: "guardian",
            3: "retest",
            4: "class_test",
            5: "meeting",
            6: "admin",
            7: "other",
            8: "counseling",
            9: "counseling",
        }
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [("a1b2c3d4e5f6",)]
