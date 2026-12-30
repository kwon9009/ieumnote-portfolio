import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "e9f0a1b2c3d4"
PREVIOUS = "d8e9f0a1b2c3"
HEAD = "a1b2c3d4e5f6"
RUN = "INSERT INTO assessment_runs (id, student_id, assessment_id, mode, crisis_flag, started_at, session_id) VALUES (?, 1, 'gad_7', ?, 0, '2026-12-01 10:00:00', ?)"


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


def referred(db_path: Path) -> set[str]:
    """assessment_runs의 외래 키가 가리키는 테이블."""
    with sqlite3.connect(db_path) as con:
        return {row[2] for row in con.execute("PRAGMA foreign_key_list(assessment_runs)")}


def state(db_path: Path) -> dict:
    with sqlite3.connect(db_path) as con:
        return {
            "runs": con.execute("SELECT id, mode, session_id FROM assessment_runs ORDER BY id").fetchall(),
            "alerts": con.execute("SELECT id, run_id FROM risk_alerts ORDER BY id").fetchall(),
            "given": con.execute("SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'").fetchone(),
            "autoincrement": "AUTOINCREMENT"
            in con.execute("SELECT sql FROM sqlite_master WHERE name = 'assessment_runs'").fetchone()[0].upper(),
            "version": con.execute("SELECT version_num FROM alembic_version").fetchall(),
        }


def fill(db_path: Path) -> None:
    """세션 하나, 실시 세 건, 알림 하나. 4번 실시는 만들었다 지운다(번호를 다시 쓰면 안 된다)."""
    with sqlite3.connect(db_path) as con:
        con.execute(
            "INSERT INTO class_sessions (id, counselor_id, assessment_id, school_year, grade, class_no, code, expires_at, created_at) VALUES (7, 1, 'gad_7', 2026, 2, 1, '123456', '2026-12-01 13:00:00', '2026-12-01 10:00:00')"
        )
        for run_id, mode, session_id in ((1, "class", 7), (2, "paper", None), (3, "class", 7), (4, "onscreen", None)):
            con.execute(RUN, (run_id, mode, session_id))
        con.execute("DELETE FROM assessment_runs WHERE id = 4")
        con.execute(
            "INSERT INTO risk_alerts (id, student_id, run_id, source, detail, created_at) VALUES (1, 1, 3, 'assessment_item', 'x', '2026-12-01 10:10:00')"
        )


def test_session_fk_comes_and_goes_and_rows_and_numbers_stay(tmp_path):
    db = tmp_path / "fk.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    fill(db)
    before = state(db)
    assert referred(db) == {"students", "assessments"}
    assert before["given"] == (4,)
    assert before["autoincrement"]

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert referred(db) == {"students", "assessments", "class_sessions"}
    assert state(db) == {**before, "version": [(THIS,)]}
    with sqlite3.connect(db) as con:
        made = con.execute(
            "INSERT INTO assessment_runs (student_id, assessment_id, mode, crisis_flag, started_at) VALUES (1, 'gad_7', 'paper', 0, '2026-12-02 10:00:00')"
        ).lastrowid
        assert made == 5
        con.execute(RUN, (6, "class", 99))
        broken = {(row[1], row[2]) for row in con.execute("PRAGMA foreign_key_check(assessment_runs)")}
        assert (6, "class_sessions") in broken
        assert not any(parent == "class_sessions" and rowid != 6 for rowid, parent in broken)
        con.execute("DELETE FROM assessment_runs WHERE id IN (5, 6)")
    assert alembic(db, "upgrade", THIS).returncode == 0
    assert referred(db) == {"students", "assessments", "class_sessions"}

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert referred(db) == {"students", "assessments"}
    assert state(db) == {**before, "given": (6,), "version": [(PREVIOUS,)]}
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "class_sessions" in referred(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]


def test_a_run_pointing_at_a_missing_session_stops_the_upgrade(tmp_path):
    db = tmp_path / "orphan.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    fill(db)
    with sqlite3.connect(db) as con:
        con.execute(RUN, (9, "class", 99))
    before = state(db)

    stopped = alembic(db, "upgrade", THIS)

    assert stopped.returncode != 0
    assert "세션을 찾을 수 없는 실시가 1건" in stopped.stderr + stopped.stdout
    assert state(db) == before
    assert referred(db) == {"students", "assessments"}


def test_the_number_is_kept_even_when_every_run_was_removed(tmp_path):
    db = tmp_path / "empty.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(RUN, (3, "paper", None))
        con.execute("DELETE FROM assessment_runs")

    assert alembic(db, "upgrade", THIS).returncode == 0

    with sqlite3.connect(db) as con:
        made = con.execute(
            "INSERT INTO assessment_runs (student_id, assessment_id, mode, crisis_flag, started_at) VALUES (1, 'gad_7', 'paper', 0, '2026-12-02 10:00:00')"
        ).lastrowid
    assert made == 4
