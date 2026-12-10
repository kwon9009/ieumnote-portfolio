"""F25-k 이행(e9f0a1b2c3d4): assessment_runs.session_id의 외래 키. 올리면 생기고, 줄과 번호와 AUTOINCREMENT는 그대로다.
지운 실시의 번호를 다시 쓰지 않는 것(sqlite_sequence)도 지켜진다. 세션을 찾을 수 없는 실시가 있으면 아무것도 바꾸지 않고 멈춘다. 내리면 외래 키만 사라진다.
하위 프로세스 alembic(임시 DB와 무작위 비밀을 쓴다. 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "e9f0a1b2c3d4"
PREVIOUS = "d8e9f0a1b2c3"
HEAD = "a1b2c3d4e5f6"   # 코드의 head. 새 이행을 더하면 여기도 바꾼다
RUN = "INSERT INTO assessment_runs (id, student_id, assessment_id, mode, crisis_flag, started_at, session_id) VALUES (?, 1, 'gad_7', ?, 0, '2026-12-01 10:00:00', ?)"


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def referred(db_path: Path) -> set[str]:
    """assessment_runs의 외래 키가 가리키는 표들."""
    with sqlite3.connect(db_path) as con:
        return {row[2] for row in con.execute("PRAGMA foreign_key_list(assessment_runs)")}


def state(db_path: Path) -> dict:
    with sqlite3.connect(db_path) as con:
        return {
            "runs": con.execute("SELECT id, mode, session_id FROM assessment_runs ORDER BY id").fetchall(),
            "alerts": con.execute("SELECT id, run_id FROM risk_alerts ORDER BY id").fetchall(),
            "given": con.execute("SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'").fetchone(),   # 지금까지 준 가장 큰 번호
            "autoincrement": "AUTOINCREMENT" in con.execute("SELECT sql FROM sqlite_master WHERE name = 'assessment_runs'").fetchone()[0].upper(),
            "version": con.execute("SELECT version_num FROM alembic_version").fetchall(),
        }


def fill(db_path: Path) -> None:
    """세션 하나, 그 세션의 실시 둘과 혼자 한 실시 하나, 실시를 가리키는 위기 알림 하나. 4번 실시는 만들었다 지운다(그 번호는 다시 쓰이면 안 된다)."""
    with sqlite3.connect(db_path) as con:   # sqlite3는 외래 키 검사를 켜지 않아 학생과 검사의 줄 없이도 넣을 수 있다
        con.execute("INSERT INTO class_sessions (id, counselor_id, assessment_id, school_year, grade, class_no, code, expires_at, created_at) VALUES (7, 1, 'gad_7', 2026, 2, 1, '123456', '2026-12-01 13:00:00', '2026-12-01 10:00:00')")
        for run_id, mode, session_id in ((1, "class", 7), (2, "paper", None), (3, "class", 7), (4, "onscreen", None)):
            con.execute(RUN, (run_id, mode, session_id))
        con.execute("DELETE FROM assessment_runs WHERE id = 4")
        con.execute("INSERT INTO risk_alerts (id, student_id, run_id, source, detail, created_at) VALUES (1, 1, 3, 'assessment_item', 'x', '2026-12-01 10:10:00')")


def test_session_fk_comes_and_goes_and_rows_and_numbers_stay(tmp_path):
    db = tmp_path / "fk.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    fill(db)
    before = state(db)
    assert referred(db) == {"students", "assessments"} and before["given"] == (4,) and before["autoincrement"]

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert referred(db) == {"students", "assessments", "class_sessions"}
    assert state(db) == {**before, "version": [(THIS,)]}   # 줄, 알림이 가리키는 번호, 지금까지 준 번호(4), AUTOINCREMENT가 모두 그대로다
    with sqlite3.connect(db) as con:
        made = con.execute("INSERT INTO assessment_runs (student_id, assessment_id, mode, crisis_flag, started_at) VALUES (1, 'gad_7', 'paper', 0, '2026-12-02 10:00:00')").lastrowid
        assert made == 5   # 지운 4번을 다시 쓰지 않는다
        con.execute(RUN, (6, "class", 99))   # 없는 세션의 번호: 검사를 켜지 않은 연결이라 들어가지만, DB 검사가 짚는다
        broken = {(row[1], row[2]) for row in con.execute("PRAGMA foreign_key_check(assessment_runs)")}   # (줄 번호, 가리키는 표)
        assert (6, "class_sessions") in broken and not any(parent == "class_sessions" and rowid != 6 for rowid, parent in broken)
        con.execute("DELETE FROM assessment_runs WHERE id IN (5, 6)")
    assert alembic(db, "upgrade", THIS).returncode == 0   # 다시 돌려도 그대로
    assert referred(db) == {"students", "assessments", "class_sessions"}

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert referred(db) == {"students", "assessments"}
    assert state(db) == {**before, "given": (6,), "version": [(PREVIOUS,)]}   # 내려도 줄은 그대로이고 준 번호는 줄지 않는다(5와 6을 주었다)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "class_sessions" in referred(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]


def test_a_run_pointing_at_a_missing_session_stops_the_upgrade(tmp_path):
    db = tmp_path / "orphan.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    fill(db)
    with sqlite3.connect(db) as con:
        con.execute(RUN, (9, "class", 99))   # 99번 세션은 없다
    before = state(db)

    stopped = alembic(db, "upgrade", THIS)

    assert stopped.returncode != 0
    assert "세션을 찾을 수 없는 실시가 1건" in stopped.stderr + stopped.stdout
    assert state(db) == before and referred(db) == {"students", "assessments"}   # 아무것도 바꾸지 않았다


def test_the_number_is_kept_even_when_every_run_was_removed(tmp_path):
    db = tmp_path / "empty.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(RUN, (3, "paper", None))
        con.execute("DELETE FROM assessment_runs")   # 실시를 만들었다 모두 지운 DB: 3번까지는 이미 준 번호다

    assert alembic(db, "upgrade", THIS).returncode == 0

    with sqlite3.connect(db) as con:
        made = con.execute("INSERT INTO assessment_runs (student_id, assessment_id, mode, crisis_flag, started_at) VALUES (1, 'gad_7', 'paper', 0, '2026-12-02 10:00:00')").lastrowid
    assert made == 4
