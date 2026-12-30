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
PLAIN_HEAD = "d0e1f2a3b4c5"
THIS = "e1f2a3b4c5d6"
KOREAN = "학생이 털어놓은 이야기"
RESPONSES = json.dumps([{"no": 1, "value": 2, "at": "2026-10-29T10:00:00", "note": "RESP-MARK " + KOREAN}])


def alembic(db_path: Path, *args: str, data_key: str | None = None, cp949: bool = False) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "JWT_SECRET": "test-only-secret-" + "0" * 24,
        "PYTHONUTF8": "1",
    }
    if data_key is not None:
        env["DATA_KEY"] = data_key
    if cp949:
        env.update(PYTHONUTF8="0", PYTHONIOENCODING="cp949")
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="cp949" if cp949 else "utf-8",
        errors="replace",
    )


def rows(db_path: Path, sql: str, *params) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql, params).fetchall()


LATER = {
    "session_notes.neis_type",
    "session_notes.neis_line",
    "schedule_items.neis_line",
    "students.phone",
    "students.guardians",
    "students.agencies",
    "cases.formulation",
    "students.memo",
    "students.recording_consent_note",
    "transcripts.file_name",
    "transcripts.segments",
    "drawing_records.inquiry",
    "drawing_records.observation",
    "drawing_records.opinion",
    "drawing_images.data",
    "school_seals.data",
}


def snapshot(db_path: Path) -> dict:
    """암호화 칸 16개의 DB 값."""
    return {
        f"{table}.{column}": rows(db_path, f"SELECT id, {column} FROM {table} ORDER BY id")
        for table, column, _type in check_encryption.encrypted_columns()
        if f"{table}.{column}" not in LATER
    }


def plain_db(tmp_path: Path, name: str = "plain.db") -> Path:
    """암호화하기 직전 단계의 DB. 칸마다 가능한 값을 모두 넣는다."""
    db = tmp_path / name
    assert alembic(db, "upgrade", PLAIN_HEAD).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.executemany(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, concern_group, suicide_risk, counselor_id) VALUES (?, ?, 2026, 2, ?, 7, ?, ?, 1)",
            [(1, "강하루", 1, "priority", 1), (2, "서도담", 2, None, 0)],
        )
        con.execute(
            "INSERT INTO students (id, name, school_year, grade, class_no, number, concern_group) VALUES (3, '임시우', 2026, 2, 3, 7, 'general')"
        )
        con.executemany(
            "INSERT INTO cases (id, student_id, status, risk_level, summary, opened_at) VALUES (?, ?, 'open', ?, ?, '2026-05-12 00:00:00')",
            [(1, 1, "crisis", "SUMMARY-MARK 접수 사유"), (2, 2, "none", None)],
        )
        con.executemany(
            "INSERT INTO session_notes (id, case_id, counselor_id, held_at, content, next_plan) VALUES (?, 1, 1, '2026-05-12 14:00:00', ?, ?)",
            [(1, "NOTE-MARK " + KOREAN, "PLAN-MARK 다음 계획"), (2, "두 번째 회기", None)],
        )
        con.execute(
            "INSERT INTO assessments (id, name, definition, version, visibility, status, license_confirmed) VALUES ('phq_a', 'PHQ-A', '{}', '1', 'builtin', 'active', 1)"
        )
        con.executemany(
            "INSERT INTO assessment_runs (id, student_id, assessment_id, mode, responses, total_score, band_label, crisis_flag, started_at) "
            "VALUES (?, 1, 'phq_a', 'onscreen', ?, ?, ?, ?, '2026-10-29 10:00:00')",
            [(1, RESPONSES, 27, "다소 심한 수준", 1), (2, None, None, None, 0), (3, "null", None, None, 0)],
        )
        con.execute(
            "INSERT INTO risk_alerts (id, student_id, run_id, item_no, source, detail) VALUES (1, 1, 1, 9, 'assessment_item', 'PHQ-A 9번 문항 · 1주일 이상 (2점)')"
        )
        con.execute("INSERT INTO memos (id, counselor_id, content) VALUES (1, 1, 'MEMO-MARK 보호자 연락')")
        con.executemany(
            "INSERT INTO schedule_items (id, counselor_id, student_id, kind, title, note, starts_at, status, source) VALUES (?, 1, ?, ?, ?, ?, '2026-11-02 10:00:00', 'planned', 'manual')",
            [(1, None, "meeting", "TITLE-MARK 연계 회의", "SNOTE-MARK 회의실"), (2, 1, "counseling", None, None)],
        )
        con.executemany(
            "INSERT INTO external_results (id, student_id, test_name, administered_at, scores, summary, recorded_by) VALUES (?, 1, 'MMPI-A', '2026-09-01 00:00:00', ?, ?, 1)",
            [(1, json.dumps([{"scale": "D", "t": 71}]), "EXT-MARK 해석"), (2, None, None)],
        )
    return db


def leave_deleted_fragments(db: Path) -> None:
    """지운 글이 파일에 남도록 secure_delete를 끄고 메모를 지운다."""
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
    assert b"FREE-MARK" in db.read_bytes()
    assert b"RESP-MARK" in db.read_bytes()

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stdout + done.stderr
    assert str(db.resolve()) in done.stdout
    assert "암호화한 값 29개 (칸 16개)" in done.stdout
    after = snapshot(db)
    stays_null = {
        ("cases.summary", 2),
        ("session_notes.next_plan", 2),
        ("assessment_runs.responses", 2),
        ("schedule_items.title", 2),
        ("schedule_items.note", 2),
        ("external_results.summary", 2),
        ("external_results.scores", 2),
    }
    for column, values in after.items():
        for row_id, value in values:
            if (column, row_id) in stays_null:
                assert value is None, (column, row_id)
            else:
                assert crypto.is_token(value), (column, row_id)
    types = {f"{table}.{column}": column_type for table, column, column_type in check_encryption.encrypted_columns()}
    opened = {
        column: [(row_id, types[column].process_result_value(value, None)) for row_id, value in values]
        for column, values in after.items()
    }
    assert opened["students.suicide_risk"] == [(1, True), (2, False), (3, False)]
    assert opened["students.concern_group"] == [(1, "priority"), (2, None), (3, "general")]
    assert opened["assessment_runs.total_score"] == [(1, 27), (2, None), (3, None)]
    assert opened["assessment_runs.crisis_flag"] == [(1, True), (2, False), (3, False)]
    assert opened["assessment_runs.responses"] == [(1, json.loads(RESPONSES)), (2, None), (3, None)]
    assert opened["session_notes.content"] == [(1, "NOTE-MARK " + KOREAN), (2, "두 번째 회기")]
    data = db.read_bytes()
    for mark in (
        b"FREE-MARK",
        b"RESP-MARK",
        b"NOTE-MARK",
        b"PLAN-MARK",
        b"SUMMARY-MARK",
        b"MEMO-MARK",
        b"TITLE-MARK",
        b"SNOTE-MARK",
        b"EXT-MARK",
    ):
        assert mark not in data, mark
    assert KOREAN.encode("utf-8") not in data
    assert json.dumps(KOREAN)[1:-1].encode("ascii") not in data
    assert "강하루".encode() in data
    assert rows(db, "PRAGMA freelist_count") == [(0,)]
    assert (
        rows(db, "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_autoindex%' ORDER BY name")
        == schema
    )
    assert rows(db, "SELECT name, seq FROM sqlite_sequence ORDER BY name") == sequence
    assert rows(db, "PRAGMA foreign_key_check") == []

    with sqlite3.connect(db) as con:
        con.execute("UPDATE alembic_version SET version_num = ?", (PLAIN_HEAD,))
    again = alembic(db, "upgrade", THIS)
    assert again.returncode == 0
    assert "암호화한 값 0개" in again.stdout
    assert snapshot(db) == after

    back = alembic(db, "downgrade", PLAIN_HEAD, cp949=True)
    assert back.returncode == 0, back.stdout + back.stderr
    assert snapshot(db) == before
    redirected = alembic(db, "upgrade", "head", cp949=True)
    assert redirected.returncode == 0 and "암호화한 값 29개" in redirected.stdout, redirected.stderr
    checked = alembic(db, "check")
    assert checked.returncode == 0
    assert "No new upgrade operations detected" in checked.stdout + checked.stderr


def test_wrong_key_bad_values_or_no_key_change_nothing(tmp_path):
    db = plain_db(tmp_path)
    assert alembic(db, "upgrade", THIS).returncode == 0
    sealed = snapshot(db)
    refused = alembic(db, "downgrade", PLAIN_HEAD, data_key=secrets.token_urlsafe(32))
    assert refused.returncode != 0
    assert "풀 수 없는 암호문" in refused.stderr
    assert "아무것도 바꾸지 않았습니다" in refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]
    assert snapshot(db) == sealed

    odd = plain_db(tmp_path, "odd.db")
    with sqlite3.connect(odd) as con:
        con.execute("UPDATE students SET suicide_risk = 'maybe' WHERE id = 2")
    plain = snapshot(odd)
    stopped = alembic(odd, "upgrade", "head")
    assert stopped.returncode != 0
    assert "students.suicide_risk id 2" in stopped.stderr
    assert "maybe" not in stopped.stdout + stopped.stderr
    assert rows(odd, "SELECT version_num FROM alembic_version") == [(PLAIN_HEAD,)]
    assert snapshot(odd) == plain

    with sqlite3.connect(odd) as con:
        con.execute("UPDATE students SET suicide_risk = 0 WHERE id = 2")
    no_key = alembic(odd, "upgrade", "head", data_key="")
    assert no_key.returncode != 0
    assert "DATA_KEY 환경변수가 없습니다" in no_key.stderr
    assert rows(odd, "SELECT version_num FROM alembic_version") == [(PLAIN_HEAD,)]
    assert rows(odd, "SELECT suicide_risk FROM students WHERE id = 1") == [(1,)]


def test_a_program_holding_the_db_stops_the_upgrade_before_any_change(tmp_path):
    db = plain_db(tmp_path)
    plain = snapshot(db)
    reader = sqlite3.connect(db, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM students").fetchall()
    try:
        stopped = alembic(db, "upgrade", "head")
    finally:
        reader.execute("ROLLBACK")
        reader.close()
    assert stopped.returncode != 0
    assert "파일 정리(VACUUM)를 시작하지 못해 아무것도 바꾸지 않았습니다" in stopped.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(PLAIN_HEAD,)]
    assert snapshot(db) == plain
    assert alembic(db, "upgrade", "head").returncode == 0
