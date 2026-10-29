"""이행 d4e5f6a7b8c9 — 옛 가명 코드를 자리(학년 · 반 · 번호)로 옮기는 길 (4-9-a).

conftest의 테스트 DB는 create_all로 만들어 이행을 거치지 않으므로, 여기서는 임시 DB에 alembic을 실제로 돌린다(개발 DB는 건드리지 않는다).
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "c1f3a2d4e5b6"  # 실명 · 자리 이행 바로 앞
THIS = "d4e5f6a7b8c9"  # 실명 · 자리 이행 (4-9-a)
HEAD = "e1f2a3b4c5d6"  # 맨 위: 학생 기록 칸 암호화 (F5-1b) — 그 아래 일정 완료 시각(d0e1f2a3b4c5, F1) · 상담 동의(c9d0e1f2a3b4, P5-6) · 일지 폐기 대기(b8c9d0e1f2a3, P5-5)
PLAIN_HEAD = "d0e1f2a3b4c5"  # 칸 암호화 바로 앞 — 평문 값을 원문 SQL로 읽어 확인하는 곳


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    """backend 폴더에서 alembic을 돌린다 — DB 주소는 환경변수로 넘긴다(env.py가 앱 설정에서 읽는다)."""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def rows(db_path: Path, sql: str) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql).fetchall()


def test_upgrade_moves_legacy_codes_into_seats_and_downgrade_puts_them_back(tmp_path):
    """옛 코드 '중2-A-07'은 2학년 1반 7번으로, 못 푸는 코드는 학년 · 0반 · 번호=id로 — 이름 칸엔 옛 코드가 남는다. 자식 표(케이스)는 그대로."""
    db = tmp_path / "mig.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.executemany("INSERT INTO students (id, display_code, grade, counselor_id) VALUES (?, ?, ?, 1)", [
            (1, "중2-A-07", 2),      # 보통 옛 코드
            (2, "중3-b-12", None),   # 소문자 · 학년 비어 있음 — 코드에서 학년을 읽는다
            (3, "2-C-03", 1),        # '중' 없는 코드 — 저장된 학년(1)보다 코드의 학년(2)
            (4, "임시-학생", None),   # 못 푸는 코드 — 학년 0 · 0반 · 번호=id, 이름=옛 코드
            (5, "중2-Z-99", 2),      # Z반 → 26반
        ])
        con.execute("INSERT INTO cases (id, student_id, status, risk_level, opened_at) VALUES (1, 1, 'open', 'crisis', '2026-05-12 00:00:00')")
        con.execute("INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (1, 1, 1, '2026-05-12 14:00:00', '첫 회기')")

    done = alembic(db, "upgrade", PLAIN_HEAD)

    assert done.returncode == 0, done.stdout + done.stderr
    assert rows(db, "SELECT id, name, grade, class_no, number, birth_date FROM students ORDER BY id") == [
        (1, "중2-A-07", 2, 1, 7, None), (2, "중3-b-12", 3, 2, 12, None), (3, "2-C-03", 2, 3, 3, None),
        (4, "임시-학생", 0, 0, 4, None), (5, "중2-Z-99", 2, 26, 99, None)]
    assert len(set(year for (year,) in rows(db, "SELECT school_year FROM students"))) == 1  # 전부 올해 학년도
    assert "display_code" not in [col[1] for col in rows(db, "PRAGMA table_info(students)")]
    assert rows(db, "SELECT concern_group, suicide_risk FROM students WHERE id = 1") == [(None, 0)]  # 관심군 이행(4-9-d): 기존 행은 해당 없음
    assert rows(db, "SELECT kind FROM session_notes WHERE id = 1") == [("student",)]  # 일지 구분 이행(4-10): 기존 일지는 학생 회기
    assert rows(db, "SELECT student_id FROM cases") == [(1,)] and rows(db, "PRAGMA foreign_key_check") == []
    with pytest.raises(sqlite3.IntegrityError):  # 같은 학년도의 같은 자리는 DB가 막는다
        with sqlite3.connect(db) as con:
            con.execute("INSERT INTO students (name, school_year, grade, class_no, number) "
                        "VALUES ('겹침', (SELECT school_year FROM students WHERE id = 1), 2, 1, 7)")

    assert alembic(db, "upgrade", "head").returncode == 0  # 칸 암호화까지 올린 뒤 되돌린다 — 되돌리기가 암호화(F5-1b)를 지나 평문으로 돌아온다
    assert alembic(db, "downgrade", BEFORE).returncode == 0  # 칸 암호화 · 관심군 이행 · 자리 이행을 차례로 되돌린다
    assert rows(db, "SELECT id, display_code FROM students ORDER BY id") == [
        (1, "중2-A-07"), (2, "중3-B-12"), (3, "중2-C-03"), (4, "중0-Z-04"), (5, "중2-Z-99")]
    assert alembic(db, "upgrade", "head").returncode == 0
    assert rows(db, "SELECT version_num FROM alembic_version") == [(HEAD,)]


def test_upgrade_refuses_legacy_codes_that_land_on_the_same_seat(tmp_path):
    """'중2-A-07'과 '2-a-07'은 둘 다 2학년 1반 7번 — 표를 건드리기 전에 멈추고 어느 코드인지 말한다."""
    db = tmp_path / "dup.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.executemany("INSERT INTO students (display_code, grade, counselor_id) VALUES (?, ?, 1)", [("중2-A-07", 2), ("2-a-07", 2)])

    result = alembic(db, "upgrade", "head")

    assert result.returncode != 0 and "2-1-07" in result.stdout + result.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(BEFORE,)]  # 아무것도 바꾸지 않았다
    assert "display_code" in [col[1] for col in rows(db, "PRAGMA table_info(students)")]


def test_downgrade_refuses_when_two_school_years_share_a_seat(tmp_path):
    """2026학년도 2-1-07과 2027학년도 2-1-07은 옛 코드가 같아진다 — 되돌리지 않고 멈춘다(임시 표도 남기지 않는다)."""
    db = tmp_path / "down.db"
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        con.executemany("INSERT INTO students (name, school_year, grade, class_no, number) VALUES (?, ?, 2, 1, 7)", [("올해", 2026), ("내년", 2027)])

    result = alembic(db, "downgrade", BEFORE)

    assert result.returncode != 0 and "중2-A-07" in result.stdout + result.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]  # 관심군 이행은 되돌아갔고, 자리 이행에서 멈췄다
    assert rows(db, "SELECT name FROM sqlite_master WHERE name LIKE '%alembic_tmp%'") == []
