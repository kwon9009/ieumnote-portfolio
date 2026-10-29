"""이행 b8c9d0e1f2a3 — 상담일지에 지운 시각(폐기 대기) 칸 (P5-5). 임시 DB에 alembic을 실제로 돌린다(개발 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "a7b8c9d0e1f2"  # 접속기록 이행 (P5-4) — 바로 앞
THIS = "b8c9d0e1f2a3"
PLAIN_HEAD = "d0e1f2a3b4c5"  # 칸 암호화(F5-1b) 바로 앞 — 일지 내용을 평문으로 읽어 확인하는 곳


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def rows(db_path: Path, sql: str) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql).fetchall()


def test_upgrade_adds_discarded_at_and_downgrade_refuses_while_notes_are_discarded(tmp_path):
    """기존 일지는 살아 있는 채로(NULL). 지운 일지가 있으면 되돌리지 않고, 되살린 뒤엔 옛 모양으로."""
    db = tmp_path / "notes.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number, counselor_id) VALUES (1, '강하루', 2026, 2, 1, 7, 1)")
        con.execute("INSERT INTO cases (id, student_id, status, risk_level, opened_at) VALUES (1, 1, 'open', 'none', '2026-05-12 00:00:00')")
        con.execute("INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (1, 1, 1, '2026-05-12 14:00:00', '첫 회기')")

    assert alembic(db, "upgrade", PLAIN_HEAD).returncode == 0

    assert rows(db, "SELECT id, content, discarded_at FROM session_notes") == [(1, "첫 회기", None)]
    assert alembic(db, "upgrade", "head").returncode == 0  # 칸 암호화까지 — 아래 되돌리기가 암호화를 먼저 풀고 지나간다
    with sqlite3.connect(db) as con:
        con.execute("UPDATE session_notes SET discarded_at = '2026-10-27 09:00:00' WHERE id = 1")

    refused = alembic(db, "downgrade", BEFORE)

    assert refused.returncode != 0 and "폐기 대기" in refused.stdout + refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]  # 이 이행은 아무것도 바꾸지 않았다 — 위의 이행 되돌리기(칸 암호화 · 일정 완료 시각 · 동의)는 이미 끝났다
    with sqlite3.connect(db) as con:
        con.execute("UPDATE session_notes SET discarded_at = NULL")

    assert alembic(db, "downgrade", BEFORE).returncode == 0

    assert "discarded_at" not in [col[1] for col in rows(db, "PRAGMA table_info(session_notes)")]
    assert rows(db, "SELECT id, content FROM session_notes") == [(1, "첫 회기")]
