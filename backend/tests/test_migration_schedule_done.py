"""이행 d0e1f2a3b4c5 — 일정에 완료한 시각(done_at) 칸 (F1). 임시 DB에 alembic을 실제로 돌린다(개발 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "c9d0e1f2a3b4"  # 상담 동의 이행 (P5-6) — 바로 앞


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def rows(db_path: Path, sql: str) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql).fetchall()


def test_upgrade_adds_done_at_and_downgrade_keeps_the_items(tmp_path):
    """기존 일정은 그대로(완료한 것도 done_at은 비어 있다), 되돌리면 칸만 빠지고 일정 · 상태는 남는다."""
    db = tmp_path / "schedule.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.execute("INSERT INTO schedule_items (id, counselor_id, kind, title, starts_at, status, source) "
                    "VALUES (1, 1, 'meeting', '연계 회의', '2026-10-20 10:00:00', 'done', 'manual')")

    assert alembic(db, "upgrade", "head").returncode == 0

    assert rows(db, "SELECT id, status, done_at FROM schedule_items") == [(1, "done", None)]

    assert alembic(db, "downgrade", BEFORE).returncode == 0

    assert "done_at" not in [col[1] for col in rows(db, "PRAGMA table_info(schedule_items)")]
    assert rows(db, "SELECT id, title, status FROM schedule_items") == [(1, "연계 회의", "done")]
