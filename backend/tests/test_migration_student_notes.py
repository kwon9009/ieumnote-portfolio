"""F9-a2-①b 이행(b5c6d7e8f9a0): 일지에 student_id(케이스에서 채움) · pre_intake, case_id는 비울 수 있게. 올리면 옛 일지의 학생이 채워지고 케이스 없는 기록을 넣을 수 있다.
케이스 없는 기록이 있는 채로는 내리지 못하고(기록은 앱이 지우지 않는다), 없으면 내려가고 다시 올라간다. 케이스를 찾을 수 없는 일지가 있으면 올리기 전에 멈춘다.
test_migration_schedule_neis와 같이 하위 프로세스 alembic으로(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "b5c6d7e8f9a0"
PREVIOUS = "a4b5c6d7e8f9"
HEAD = "d5e6f7a8b9c0"   # 코드의 head(F7 class_sessions) — 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def notnull_of(db_path: Path) -> dict[str, int]:
    """칸 이름 → NOT NULL 여부(1/0)"""
    with sqlite3.connect(db_path) as con:
        return {row[1]: row[3] for row in con.execute("PRAGMA table_info(session_notes)")}


def seed_before(db_path: Path) -> None:
    """이행 전 모양(PREVIOUS)의 DB에 상담사 하나 · 학생 둘 · 케이스 둘(하나는 종결) · 케이스에 쓴 일지 둘 — 원문 SQL로(암호 칸은 쓰지 않는다)"""
    with sqlite3.connect(db_path) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@b.kr', 'x', 'n', 'counselor')")
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number) VALUES (1, '가', 2026, 2, 1, 7), (2, '나', 2026, 2, 3, 11)")
        con.execute("INSERT INTO cases (id, student_id, status, risk_level) VALUES (10, 1, 'open', 'none'), (11, 2, 'closed', 'none')")
        con.execute("INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (100, 10, 1, '2026-09-01 10:00:00', 'c1'), (101, 11, 1, '2026-09-02 10:00:00', 'c2')")


def test_student_id_is_filled_from_the_case_and_case_id_becomes_optional(tmp_path):
    db = tmp_path / "notes.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    seed_before(db)
    assert notnull_of(db)["case_id"] == 1 and "student_id" not in notnull_of(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT id, case_id, student_id, pre_intake FROM session_notes ORDER BY id").fetchall() == [(100, 10, 1, 0), (101, 11, 2, 0)]   # 학생은 케이스에서
        fks = {(row[2], row[3]) for row in con.execute("PRAGMA foreign_key_list(session_notes)")}   # (참조 표, 칸)
        assert {("students", "student_id"), ("cases", "case_id"), ("counselors", "counselor_id")} <= fks
    info = notnull_of(db)
    assert info["case_id"] == 0 and info["student_id"] == 1 and info["pre_intake"] == 1
    with sqlite3.connect(db) as con:   # 케이스 없는 기록을 넣을 수 있다 — 학생은 꼭 있어야 한다
        con.execute("INSERT INTO session_notes (id, case_id, student_id, pre_intake, counselor_id, held_at, content) VALUES (102, NULL, 2, 1, 1, '2026-09-03 10:00:00', 'quick')")
        try:
            con.execute("INSERT INTO session_notes (id, case_id, student_id, counselor_id, held_at, content) VALUES (103, NULL, NULL, 1, '2026-09-03 10:00:00', 'no student')")
            assert False, "학생 없는 일지가 들어갔다"
        except sqlite3.IntegrityError:
            pass
    assert alembic(db, "upgrade", THIS).returncode == 0   # 다시 돌려도 그대로
    assert notnull_of(db)["student_id"] == 1

    # 케이스 없는 기록이 있으면 내리지 못한다 — 그대로 남는다
    refused = alembic(db, "downgrade", PREVIOUS)
    assert refused.returncode != 0 and "케이스 없이 적은 기록이 1건 있어 되돌릴 수 없습니다" in refused.stderr
    assert {"student_id", "pre_intake"} <= set(notnull_of(db))
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        con.execute("DELETE FROM session_notes WHERE id = 102")   # 시험에서만 — 앱엔 지우는 길이 없다(접수해 붙이는 길뿐)

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    info = notnull_of(db)
    assert "student_id" not in info and "pre_intake" not in info and info["case_id"] == 1
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT id, case_id FROM session_notes ORDER BY id").fetchall() == [(100, 10), (101, 11)]   # 일지는 그대로
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
        assert con.execute("SELECT student_id FROM session_notes ORDER BY id").fetchall() == [(1,), (2,)]


def test_upgrade_stops_before_changing_anything_when_a_note_has_no_case(tmp_path):
    """cases에 없는 case_id를 가진 일지(깨진 참조)가 있으면 학생을 채울 수 없다 — 칸을 더하기 전에 멈추고, 단계도 그대로"""
    db = tmp_path / "broken.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    seed_before(db)
    with sqlite3.connect(db) as con:
        con.execute("PRAGMA foreign_keys = OFF")
        con.execute("INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (109, 99, 1, '2026-09-09 10:00:00', 'orphan')")

    failed = alembic(db, "upgrade", THIS)

    assert failed.returncode != 0 and "케이스를 찾을 수 없는 일지가 1건 있습니다" in failed.stderr
    assert "student_id" not in notnull_of(db) and "pre_intake" not in notnull_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(PREVIOUS,)]
