"""F9-a 이행(f2a3b4c5d6e7): 일지의 나이스 칸 — 있던 일지는 방법 '대면' · 상담구분 '없음'을 암호문으로 · 그날의 자리는 같은 학년도일 때만 채운다. 내리면 칸이 사라진다.

칸 암호화 이행(e1f2a3b4c5d6)까지 올린 DB를 하위 프로세스 alembic으로 올리고 내린다(conftest의 무작위 DATA_KEY를 물려받는다).
"""
import os
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path

from app import check_encryption
from app.core import crypto

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "e1f2a3b4c5d6"   # 칸 암호화 (F5-1b)
THIS = "f2a3b4c5d6e7"     # 나이스 칸 (F9-a)
HEAD = "e8f9a0b1c2d3"     # 코드의 head(F9-a2-② 학생 연락처 묶음) — 서버 시작 검사의 문구가 가리키는 단계


def alembic(db_path: Path, *args: str, data_key: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    if data_key is not None:
        env["DATA_KEY"] = data_key   # 다른 키 시험만
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def rows(db_path: Path, sql: str, *params) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql, params).fetchall()


def encrypted_db(tmp_path: Path) -> Path:
    """칸 암호화까지 올린 DB — 학생 둘(올해 2학년 1반 · 작년에 1학년이었던 학생도 지금 자리는 올해), 일지 셋: 올해 상담 둘 · 지난 학년도 상담 하나"""
    db = tmp_path / "notes.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number, concern_group, suicide_risk, counselor_id) VALUES (1, '강하루', 2026, 2, 1, 7, ?, ?, 1)",
                    (crypto.encrypt(crypto.pack(None, 16), "students.concern_group"), crypto.encrypt(crypto.pack(False, 16), "students.suicide_risk")))
        con.execute("INSERT INTO cases (id, student_id, status, risk_level, opened_at) VALUES (1, 1, 'open', ?, '2025-05-12 00:00:00')",
                    (crypto.encrypt(crypto.pack("watch", 16), "cases.risk_level"),))
        con.executemany("INSERT INTO session_notes (id, case_id, counselor_id, held_at, content) VALUES (?, 1, 1, ?, ?)",
                        [(1, "2026-05-12 14:00:00", crypto.encrypt(b"first", "session_notes.content")),
                         (2, "2027-02-10 10:00:00", crypto.encrypt(b"same school year, next calendar year", "session_notes.content")),   # 2월은 아직 2026학년도
                         (3, "2025-11-03 14:00:00", crypto.encrypt(b"last school year", "session_notes.content"))])
    return db


def test_upgrade_fills_the_new_columns_and_downgrade_removes_them(tmp_path):
    db = encrypted_db(tmp_path)
    done = alembic(db, "upgrade", "head")
    assert done.returncode == 0, done.stdout + done.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(HEAD,)]   # head까지 올라간다(F9-a2-①a · ①b · ②의 이행이 뒤에 있다)
    for note_id, method, minutes, neis_type, neis_line, year, grade, class_no in rows(db, "SELECT id, method, minutes, neis_type, neis_line, school_year, grade, class_no FROM session_notes ORDER BY id"):
        assert (method, minutes, neis_line) == ("in_person", None, None), note_id
        assert crypto.is_token(neis_type), note_id   # 값 칸: '없음'도 암호문(서버 시작 검사가 NULL을 '암호화 안 됨'으로 본다)
        assert (year, grade, class_no) == ((2026, 2, 1) if note_id in (1, 2) else (2025, None, None)), note_id   # 학년도는 일시에서, 지난 학년도의 학년 · 반은 모른다
    types = {f"{table}.{column}": column_type for table, column, column_type in check_encryption.encrypted_columns()}
    assert [types["session_notes.neis_type"].process_result_value(value, None) for (value,) in rows(db, "SELECT neis_type FROM session_notes")] == [None, None, None]
    tokens = [value for (value,) in rows(db, "SELECT neis_type FROM session_notes")]
    assert len(set(tokens)) == 3   # 같은 '없음'도 줄마다 다른 암호문
    checked = alembic(db, "check")
    assert checked.returncode == 0 and "No new upgrade operations detected" in checked.stdout + checked.stderr   # 모델과 같다(암호 칸 타입은 비교에서 뺀다)

    back = alembic(db, "downgrade", BEFORE)
    assert back.returncode == 0, back.stdout + back.stderr
    columns = {column[1] for column in rows(db, "PRAGMA table_info(session_notes)")}
    assert not columns & {"method", "minutes", "neis_type", "neis_line", "school_year", "grade", "class_no"}
    assert rows(db, "SELECT count(*) FROM session_notes") == [(3,)]
    assert alembic(db, "upgrade", "head").returncode == 0   # 다시 올리기도 된다


def test_upgrade_resumes_after_a_stop_and_refuses_another_key(tmp_path):
    """칸을 더한 뒤 채우다 멈춘 DB(칸은 있고 상담구분은 NULL)에서 같은 명령이 이어진다 — duplicate column으로 막히지 않는다.
    다른 DATA_KEY로 돌리면 아무것도 바꾸기 전에 멈춘다(그 키로 쓴 '없음'이 섞이면 서버가 '손상'이라고 할 뿐 길을 못 찾는다)"""
    db = encrypted_db(tmp_path)
    other = alembic(db, "upgrade", "head", data_key=secrets.token_urlsafe(32))
    assert other.returncode != 0 and "풀 수 없는 암호문" in other.stderr and "아무것도 바꾸지 않았습니다" in other.stderr
    columns = {column[1] for column in rows(db, "PRAGMA table_info(session_notes)")}
    assert "neis_type" not in columns and rows(db, "SELECT version_num FROM alembic_version") == [(BEFORE,)]
    with sqlite3.connect(db) as con:   # 멈춘 자리: 칸 셋은 생겼고 아무 줄도 채우지 못함
        for sql in ("ALTER TABLE session_notes ADD COLUMN method VARCHAR(12) NOT NULL DEFAULT 'in_person'", "ALTER TABLE session_notes ADD COLUMN minutes INTEGER",
                    "ALTER TABLE session_notes ADD COLUMN neis_type TEXT"):
            con.execute(sql)
    done = alembic(db, "upgrade", "head")
    assert done.returncode == 0, done.stdout + done.stderr
    assert all(crypto.is_token(value) for (value,) in rows(db, "SELECT neis_type FROM session_notes"))
    assert rows(db, "SELECT school_year, grade FROM session_notes WHERE id = 1") == [(2026, 2)]


def test_server_asks_for_the_migration_on_a_db_before_it(tmp_path):
    """새 코드로 이행 전 DB를 열면 '없는 칸' 오류가 아니라 이행 단계 문장(check_encryption.startup_check)"""
    from app.database import make_engine

    db = encrypted_db(tmp_path)
    engine = make_engine(f"sqlite:///{db}")
    try:
        with engine.connect() as connection:
            try:
                check_encryption.startup_check(connection)
            except RuntimeError as error:
                assert f"이행 단계({BEFORE})가 지금 코드({HEAD})보다 낮습니다" in str(error) and "alembic upgrade head" in str(error)
            else:
                raise AssertionError("이행 전 DB인데 시작 검사가 통과했다")
    finally:
        engine.dispose()
