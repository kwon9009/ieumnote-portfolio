"""이행 c9d0e1f2a3b4 — 학생에 상담 동의 칸(동의일 · 동의자) (P5-6). 임시 DB에 alembic을 실제로 돌린다(개발 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "b8c9d0e1f2a3"  # 일지 폐기 대기 이행 (P5-5) — 바로 앞
THIS = "c9d0e1f2a3b4"


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def rows(db_path: Path, sql: str) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql).fetchall()


def test_upgrade_adds_consent_columns_and_downgrade_refuses_while_consent_is_recorded(tmp_path):
    """기존 학생은 '확인 전'(둘 다 NULL). 적힌 동의가 있으면 되돌리지 않고, 비운 뒤엔 옛 모양으로."""
    db = tmp_path / "consent.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number, counselor_id) VALUES (1, '강하루', 2026, 2, 1, 7, 1)")

    assert alembic(db, "upgrade", "head").returncode == 0

    assert rows(db, "SELECT name, consent_at, consent_by FROM students") == [("강하루", None, None)]
    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET consent_at = '2026-03-04', consent_by = 'guardian' WHERE id = 1")

    refused = alembic(db, "downgrade", BEFORE)

    assert refused.returncode != 0 and "동의 기록" in refused.stdout + refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]  # 이 이행은 아무것도 바꾸지 않았다 — 위의 이행 되돌리기(칸 암호화 · 일정 완료 시각)는 이미 끝났다
    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET consent_at = NULL, consent_by = NULL")

    assert alembic(db, "downgrade", BEFORE).returncode == 0

    cols = [col[1] for col in rows(db, "PRAGMA table_info(students)")]
    assert "consent_at" not in cols and "consent_by" not in cols
    assert rows(db, "SELECT name, birth_date FROM students") == [("강하루", None)]
