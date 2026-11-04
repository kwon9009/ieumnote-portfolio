"""결정 65 이행(e8f9a0b1c2d3): cases에 고유번호와 사례개념화, students에 성별과 메모. 옛 케이스는 시작 시각 순으로 학년도-순번을 받고(2월은 전 학년도),
다시 올려도 번호가 그대로이며, 사례개념화나 메모가 적힌 줄이 있으면 내리지 못한다. 하위 프로세스 alembic(임시 DB · 시험용 비밀)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "e8f9a0b1c2d3"
PREVIOUS = "d7e8f9a0b1c2"
HEAD = "f2a1b0c9d8e7"   # 코드의 head(F7 class_sessions) — 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def columns_of(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def test_case_numbers_are_assigned_by_start_time_within_each_school_year(tmp_path):
    db = tmp_path / "cases.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, name, password_hash, role) VALUES (1, 'a@b.kr', '가', 'x', 'counselor')")
        for sid in (1, 2, 3):
            con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number) VALUES (?, ?, 2026, 2, 1, ?)", (sid, f"학생{sid}", sid))
        # 2026학년도 둘(순서는 시작 시각), 2025학년도 하나(2026-02-10은 2025학년도), 같은 학생의 종결 상담도 번호를 받는다
        rows = [(1, 1, '2026-05-12 10:00:00', 'open'), (2, 2, '2026-04-02 09:00:00', 'closed'), (3, 3, '2026-02-10 11:00:00', 'closed'), (4, 2, '2026-06-01 10:00:00', 'open')]
        for cid, sid, opened, status_ in rows:
            con.execute("INSERT INTO cases (id, student_id, opened_at, status, risk_level) VALUES (?, ?, ?, ?, 'none')", (cid, sid, opened, status_))
    assert "case_no" not in columns_of(db, "cases") and "memo" not in columns_of(db, "students")

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert {"case_no", "formulation"} <= columns_of(db, "cases") and {"gender", "memo"} <= columns_of(db, "students")
    with sqlite3.connect(db) as con:
        numbers = dict(con.execute("SELECT id, case_no FROM cases ORDER BY id").fetchall())
    assert numbers == {1: "2026-002", 2: "2026-001", 3: "2025-001", 4: "2026-003"}
    assert alembic(db, "upgrade", THIS).returncode == 0
    with sqlite3.connect(db) as con:
        assert dict(con.execute("SELECT id, case_no FROM cases ORDER BY id").fetchall()) == numbers   # 다시 돌려도 번호 그대로
        con.execute("UPDATE students SET memo = 'enc:v1:xxxx' WHERE id = 1")
    refused = alembic(db, "downgrade", PREVIOUS)
    assert refused.returncode != 0 and "되돌릴 수 없습니다" in refused.stderr
    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET memo = NULL WHERE id = 1")
    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "case_no" not in columns_of(db, "cases") and "gender" not in columns_of(db, "students")
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]   # head는 F7 이행(class_sessions)
