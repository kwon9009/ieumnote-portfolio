"""이행 e1f2a3b4c5d6 — 학생 기록 칸 16개를 평문에서 암호문으로 (F5-1b). 임시 DB에 alembic을 실제로 돌린다(개발 DB는 건드리지 않는다).

키: alembic 하위 프로세스는 conftest가 넣은 무작위 DATA_KEY를 물려받는다(alembic()이 os.environ을 그대로 넘긴다) — 이 시험 안에서 푸는 키와 같다.
"""
import json
import os
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path

from app import check_encryption
from app.core import crypto

BACKEND = Path(__file__).resolve().parents[1]
PLAIN_HEAD = "d0e1f2a3b4c5"   # 칸 암호화 바로 앞
THIS = "e1f2a3b4c5d6"         # 칸 암호화 (F5-1b)
KOREAN = "학생이 털어놓은 이야기"
RESPONSES = json.dumps([{"no": 1, "value": 2, "at": "2026-10-29T10:00:00", "note": "RESP-MARK " + KOREAN}])   # 옛 JSON 칸의 모양(한글은 \uXXXX)


def alembic(db_path: Path, *args: str, data_key: str | None = None, cp949: bool = False) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    if data_key is not None:
        env["DATA_KEY"] = data_key   # 다른 키 · 빈 키 시험만
    if cp949:   # 출력을 파일로 돌린 윈도 창처럼(한국어 기본 인코딩) — 이행의 출력 줄이 이 인코딩에 없는 글자로 멈추지 않는지
        env.update(PYTHONUTF8="0", PYTHONIOENCODING="cp949")
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, encoding="cp949" if cp949 else "utf-8", errors="replace")


def rows(db_path: Path, sql: str, *params) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql, params).fetchall()


LATER = {"session_notes.neis_type", "session_notes.neis_line", "schedule_items.neis_line", "students.phone", "students.guardians", "students.agencies", "cases.formulation", "students.memo",
         "students.recording_consent_note", "transcripts.file_name", "transcripts.segments",
         "drawing_records.inquiry", "drawing_records.observation", "drawing_records.opinion", "drawing_images.data", "school_seals.data"}   # 칸 암호화 뒤의 이행(f2a3b4c5d6e7, F9-a / d5e6f7a8b9c0 / b1c2d3e4f5a6)이 더한 암호 칸 — 이 시험은 칸 암호화 이행만 본다


def snapshot(db_path: Path) -> dict:
    """16칸의 DB 그대로의 값(타입까지) — 칸마다 (id, 값) 목록"""
    return {f"{table}.{column}": rows(db_path, f"SELECT id, {column} FROM {table} ORDER BY id")
            for table, column, _type in check_encryption.encrypted_columns() if f"{table}.{column}" not in LATER}


def plain_db(tmp_path: Path, name: str = "plain.db") -> Path:
    """칸 암호화 바로 앞(PLAIN_HEAD)의 DB에 16칸의 모든 경우를 원문 SQL로 — NULL · JSON 'null' 글자 · 0/1 · 정수 · 한글 글자 · JSON"""
    db = tmp_path / name
    assert alembic(db, "upgrade", PLAIN_HEAD).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')")
        con.executemany("INSERT INTO students (id, name, school_year, grade, class_no, number, concern_group, suicide_risk, counselor_id) VALUES (?, ?, 2026, 2, ?, 7, ?, ?, 1)",
                        [(1, "강하루", 1, "priority", 1), (2, "서도담", 2, None, 0)])
        con.execute("INSERT INTO students (id, name, school_year, grade, class_no, number, concern_group) VALUES (3, '임시우', 2026, 2, 3, 7, 'general')")   # 자살위험은 DB 기본값 0
        con.executemany("INSERT INTO cases (id, student_id, status, risk_level, summary, opened_at) VALUES (?, ?, 'open', ?, ?, '2026-05-12 00:00:00')",
                        [(1, 1, "crisis", "SUMMARY-MARK 접수 사유"), (2, 2, "none", None)])
        con.executemany("INSERT INTO session_notes (id, case_id, counselor_id, held_at, content, next_plan) VALUES (?, 1, 1, '2026-05-12 14:00:00', ?, ?)",
                        [(1, "NOTE-MARK " + KOREAN, "PLAN-MARK 다음 계획"), (2, "두 번째 회기", None)])
        con.execute("INSERT INTO assessments (id, name, definition, version, visibility, status, license_confirmed) VALUES ('phq_a', 'PHQ-A', '{}', '1', 'builtin', 'active', 1)")
        con.executemany("INSERT INTO assessment_runs (id, student_id, assessment_id, mode, responses, total_score, band_label, crisis_flag, started_at) "
                        "VALUES (?, 1, 'phq_a', 'onscreen', ?, ?, ?, ?, '2026-10-29 10:00:00')",
                        [(1, RESPONSES, 27, "다소 심한 수준", 1), (2, None, None, None, 0), (3, "null", None, None, 0)])   # 2: 시작만 한 실시 · 3: JSON 'null' 글자
        con.execute("INSERT INTO risk_alerts (id, student_id, run_id, item_no, source, detail) VALUES (1, 1, 1, 9, 'assessment_item', 'PHQ-A 9번 문항 · 1주일 이상 (2점)')")
        con.execute("INSERT INTO memos (id, counselor_id, content) VALUES (1, 1, 'MEMO-MARK 보호자 연락')")
        con.executemany("INSERT INTO schedule_items (id, counselor_id, student_id, kind, title, note, starts_at, status, source) VALUES (?, 1, ?, ?, ?, ?, '2026-11-02 10:00:00', 'planned', 'manual')",
                        [(1, None, "meeting", "TITLE-MARK 연계 회의", "SNOTE-MARK 회의실"), (2, 1, "counseling", None, None)])
        con.executemany("INSERT INTO external_results (id, student_id, test_name, administered_at, scores, summary, recorded_by) VALUES (?, 1, 'MMPI-A', '2026-09-01 00:00:00', ?, ?, 1)",
                        [(1, json.dumps([{"scale": "D", "t": 71}]), "EXT-MARK 해석"), (2, None, None)])
    return db


def leave_deleted_fragments(db: Path) -> None:
    """secure_delete를 끈 연결로 큰 메모를 지워 파일 빈 곳에 옛 글을 남긴다 — seed를 여러 번 돌린 개발 DB처럼"""
    con = sqlite3.connect(db)
    con.execute("PRAGMA secure_delete=OFF")
    con.executemany("INSERT INTO memos (counselor_id, content) VALUES (1, ?)", [("FREE-MARK " * 300,)] * 5)
    con.commit()
    con.execute("DELETE FROM memos WHERE content LIKE 'FREE-MARK%'")
    con.commit()
    con.close()


def test_upgrade_encrypts_every_column_and_downgrade_restores_the_same_bytes(tmp_path):
    db = plain_db(tmp_path)
    leave_deleted_fragments(db)
    before = snapshot(db)
    schema = rows(db, "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_autoindex%' ORDER BY name")
    sequence = rows(db, "SELECT name, seq FROM sqlite_sequence ORDER BY name")
    assert b"FREE-MARK" in db.read_bytes() and b"RESP-MARK" in db.read_bytes()   # 대조: 시험이 옛 조각 · JSON 칸의 평문을 볼 수 있다

    done = alembic(db, "upgrade", THIS)   # 칸 암호화 이행까지만 — 그 뒤 이행(나이스 칸)은 맨 끝에서 head로

    assert done.returncode == 0, done.stdout + done.stderr
    assert str(db.resolve()) in done.stdout and "암호화한 값 29개 (칸 16개)" in done.stdout   # 학생 6 · 케이스 3 · 일지 3 · 검사 11 · 알림 1 · 메모 1 · 일정 2 · 외부 검사 2
    after = snapshot(db)
    stays_null = {("cases.summary", 2), ("session_notes.next_plan", 2), ("assessment_runs.responses", 2), ("schedule_items.title", 2),
                  ("schedule_items.note", 2), ("external_results.summary", 2), ("external_results.scores", 2)}
    for column, values in after.items():
        for row_id, value in values:
            if (column, row_id) in stays_null:
                assert value is None, (column, row_id)   # 자유 글 · JSON의 비어 있음은 NULL 그대로 — 빈 실시 지우기가 SQL로 본다
            else:
                assert crypto.is_token(value), (column, row_id)   # 값 칸의 NULL · JSON 'null' 글자도 암호문
    types = {f"{table}.{column}": column_type for table, column, column_type in check_encryption.encrypted_columns()}
    opened = {column: [(row_id, types[column].process_result_value(value, None)) for row_id, value in values] for column, values in after.items()}
    assert opened["students.suicide_risk"] == [(1, True), (2, False), (3, False)]
    assert opened["students.concern_group"] == [(1, "priority"), (2, None), (3, "general")]
    assert opened["assessment_runs.total_score"] == [(1, 27), (2, None), (3, None)] and opened["assessment_runs.crisis_flag"] == [(1, True), (2, False), (3, False)]
    assert opened["assessment_runs.responses"] == [(1, json.loads(RESPONSES)), (2, None), (3, None)]
    assert opened["session_notes.content"] == [(1, "NOTE-MARK " + KOREAN), (2, "두 번째 회기")]
    data = db.read_bytes()
    for mark in (b"FREE-MARK", b"RESP-MARK", b"NOTE-MARK", b"PLAN-MARK", b"SUMMARY-MARK", b"MEMO-MARK", b"TITLE-MARK", b"SNOTE-MARK", b"EXT-MARK"):
        assert mark not in data, mark
    assert KOREAN.encode("utf-8") not in data and json.dumps(KOREAN)[1:-1].encode("ascii") not in data
    assert "강하루".encode("utf-8") in data   # 대조: 이름은 평문 칸
    assert rows(db, "PRAGMA freelist_count") == [(0,)]   # 파일 정리(VACUUM)로 빈 곳이 없다
    assert rows(db, "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_autoindex%' ORDER BY name") == schema   # 표 · 색인 · 선언 그대로(선택 B)
    assert rows(db, "SELECT name, seq FROM sqlite_sequence ORDER BY name") == sequence and rows(db, "PRAGMA foreign_key_check") == []

    with sqlite3.connect(db) as con:   # 마지막 정리 직전에 끊긴 것처럼: 값은 암호문, 이행 단계는 앞 — 다시 돌려도 두 번 암호화하지 않는다
        con.execute("UPDATE alembic_version SET version_num = ?", (PLAIN_HEAD,))
    again = alembic(db, "upgrade", THIS)
    assert again.returncode == 0 and "암호화한 값 0개" in again.stdout and snapshot(db) == after

    back = alembic(db, "downgrade", PLAIN_HEAD, cp949=True)
    assert back.returncode == 0, back.stdout + back.stderr
    assert snapshot(db) == before   # 바이트 · 타입까지 이행 전과 같다(JSON 글자 · 0/1 정수 · NULL)
    redirected = alembic(db, "upgrade", "head", cp949=True)   # 이번엔 head까지 — 그 뒤 이행(나이스 칸)도 cp949 창에서 돈다
    assert redirected.returncode == 0 and "암호화한 값 29개" in redirected.stdout, redirected.stderr
    checked = alembic(db, "check")
    assert checked.returncode == 0 and "No new upgrade operations detected" in checked.stdout + checked.stderr   # env.py가 암호 칸의 타입 비교를 뺀다


def test_wrong_key_bad_values_or_no_key_change_nothing(tmp_path):
    """틀린 키로 되돌리기 · 읽을 수 없는 값 · 빈 키 — 멈추고 아무것도 바꾸지 않는다. 오류 문장엔 표.칸 · 행 번호만"""
    db = plain_db(tmp_path)
    assert alembic(db, "upgrade", THIS).returncode == 0   # 칸 암호화 이행까지만 — 되돌리기가 이 이행 하나만 건드리게
    sealed = snapshot(db)
    refused = alembic(db, "downgrade", PLAIN_HEAD, data_key=secrets.token_urlsafe(32))
    assert refused.returncode != 0 and "풀 수 없는 암호문" in refused.stderr and "아무것도 바꾸지 않았습니다" in refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)] and snapshot(db) == sealed

    odd = plain_db(tmp_path, "odd.db")
    with sqlite3.connect(odd) as con:
        con.execute("UPDATE students SET suicide_risk = 'maybe' WHERE id = 2")
    plain = snapshot(odd)
    stopped = alembic(odd, "upgrade", "head")
    assert stopped.returncode != 0 and "students.suicide_risk id 2" in stopped.stderr and "maybe" not in stopped.stdout + stopped.stderr
    assert rows(odd, "SELECT version_num FROM alembic_version") == [(PLAIN_HEAD,)] and snapshot(odd) == plain

    with sqlite3.connect(odd) as con:
        con.execute("UPDATE students SET suicide_risk = 0 WHERE id = 2")
    no_key = alembic(odd, "upgrade", "head", data_key="")
    assert no_key.returncode != 0 and "DATA_KEY 환경변수가 없습니다" in no_key.stderr
    assert rows(odd, "SELECT version_num FROM alembic_version") == [(PLAIN_HEAD,)]
    assert rows(odd, "SELECT suicide_risk FROM students WHERE id = 1") == [(1,)]


def test_a_program_holding_the_db_stops_the_upgrade_before_any_change(tmp_path):
    """DB를 연 다른 프로그램(켜 둔 서버 · DB 보기 도구)이 읽는 중이면 첫 파일 정리에서 멈춘다 — 값을 바꾸기 전이라 아무것도 안 바뀜.
    (SQLite가 잠금을 5초 기다린 뒤 멈춘다)"""
    db = plain_db(tmp_path)
    plain = snapshot(db)
    reader = sqlite3.connect(db, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM students").fetchall()   # 읽기 잠금을 쥔 채로
    try:
        stopped = alembic(db, "upgrade", "head")
    finally:
        reader.execute("ROLLBACK")
        reader.close()
    assert stopped.returncode != 0 and "파일 정리(VACUUM)를 시작하지 못해 아무것도 바꾸지 않았습니다" in stopped.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(PLAIN_HEAD,)] and snapshot(db) == plain
    assert alembic(db, "upgrade", "head").returncode == 0   # 프로그램을 닫으면 같은 명령으로 된다
