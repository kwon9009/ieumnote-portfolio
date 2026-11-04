"""F9-b-②b 이행(d0e9f8a7b6c5): 일정의 평문 나이스 글자를 공식 가이드 글자로 — 올리면 바뀌고, 다시 올려도 그대로, 내리면 돌아간다(집단상담 '성격/대인관계'는 '대인관계'로).
하위 프로세스 alembic(임시 DB · 무작위 비밀 — 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THIS = "d0e9f8a7b6c5"
PREVIOUS = "c9d8e7f6a5b4"
HEAD = "f2a1b0c9d8e7"   # 코드의 head — 새 이행을 더하면 여기도 바꾼다


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def pairs(db_path: Path) -> list[tuple]:
    with sqlite3.connect(db_path) as con:
        return con.execute("SELECT id, neis_group, neis_type FROM schedule_items ORDER BY id").fetchall()


def test_schedule_neis_words_follow_the_guide(tmp_path):
    db = tmp_path / "names.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        rows = [(1, "프로그램운영", "사회성발달"), (2, "심리검사", "집단심리검사"), (3, "교내외의뢰", "외부전문가에게 상담의뢰"), (4, "집단상담", "대인관계"),
                (5, "집단상담", "성격"), (6, "직무계발", "상담 연간계획서작성"), (7, "연수", "교직원 상담연수"), (8, "개인상담", "대인관계"), (9, None, None)]
        con.executemany("INSERT INTO schedule_items (id, counselor_id, kind, starts_at, status, source, neis_group, neis_type) VALUES (?, 1, 'admin', '2026-11-02 10:00:00', 'done', 'manual', ?, ?)", rows)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert pairs(db) == [(1, "프로그램 운영", "사회성발달"), (2, "심리검사", "집단 심리검사"), (3, "교내외 의뢰", "외부 전문가 상담의뢰"), (4, "집단상담", "성격/대인관계"),
                         (5, "집단상담", "성격/대인관계"), (6, "직무 계발", "상담 연간계획서 작성"), (7, "연수", "교직원 상담연수"), (8, "개인상담", "대인관계"), (9, None, None)]
    assert alembic(db, "upgrade", THIS).returncode == 0 and pairs(db)[3] == (4, "집단상담", "성격/대인관계")   # 다시 돌려도 그대로

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert pairs(db)[:6] == [(1, "프로그램운영", "사회성발달"), (2, "심리검사", "집단심리검사"), (3, "교내외의뢰", "외부전문가에게 상담의뢰"), (4, "집단상담", "대인관계"),
                             (5, "집단상담", "대인관계"), (6, "직무계발", "상담 연간계획서작성")]   # '성격'은 '대인관계'로 돌아온다(둘이 하나로 합쳐졌으므로)
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
