import sqlite3

from migration_db import alembic, columns_of

THIS = "e8f9a0b1c2d3"
PREVIOUS = "d7e8f9a0b1c2"
HEAD = "a1b2c3d4e5f6"


def test_case_numbers_are_assigned_by_start_time_within_each_school_year(tmp_path):
    db = tmp_path / "cases.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, name, password_hash, role) VALUES (1, 'a@b.kr', '가', 'x', 'counselor')"
        )
        for sid in (1, 2, 3):
            con.execute(
                "INSERT INTO students (id, name, school_year, grade, class_no, number) VALUES (?, ?, 2026, 2, 1, ?)",
                (sid, f"학생{sid}", sid),
            )
        rows = [
            (1, 1, "2026-05-12 10:00:00", "open"),
            (2, 2, "2026-04-02 09:00:00", "closed"),
            (3, 3, "2026-02-10 11:00:00", "closed"),
            (4, 2, "2026-06-01 10:00:00", "open"),
        ]
        for cid, sid, opened, status_ in rows:
            con.execute(
                "INSERT INTO cases (id, student_id, opened_at, status, risk_level) VALUES (?, ?, ?, ?, 'none')",
                (cid, sid, opened, status_),
            )
    assert "case_no" not in columns_of(db, "cases")
    assert "memo" not in columns_of(db, "students")

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert {"case_no", "formulation"} <= columns_of(db, "cases")
    assert {"gender", "memo"} <= columns_of(db, "students")
    with sqlite3.connect(db) as con:
        numbers = dict(con.execute("SELECT id, case_no FROM cases ORDER BY id").fetchall())
    assert numbers == {1: "2026-002", 2: "2026-001", 3: "2025-001", 4: "2026-003"}
    assert alembic(db, "upgrade", THIS).returncode == 0
    with sqlite3.connect(db) as con:
        assert dict(con.execute("SELECT id, case_no FROM cases ORDER BY id").fetchall()) == numbers
        con.execute("UPDATE students SET memo = 'enc:v1:xxxx' WHERE id = 1")
    refused = alembic(db, "downgrade", PREVIOUS)
    assert refused.returncode != 0
    assert "되돌릴 수 없습니다" in refused.stderr
    with sqlite3.connect(db) as con:
        con.execute("UPDATE students SET memo = NULL WHERE id = 1")
    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "case_no" not in columns_of(db, "cases")
    assert "gender" not in columns_of(db, "students")
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
