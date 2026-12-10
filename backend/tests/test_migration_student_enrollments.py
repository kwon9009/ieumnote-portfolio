"""F25-l 이행(f0a1b2c3d4e5): student_enrollments 표. 올리면 표가 생기고 있던 학생마다 지금 자리로 한 줄이 들어간다.
다시 올려도 안전하고, 내리면 표만 사라진다(학생은 그대로다).
하위 프로세스 alembic(임시 DB와 무작위 비밀을 쓴다. 앱의 기본 DB는 건드리지 않는다)."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
THIS = "f0a1b2c3d4e5"
PREVIOUS = "e9f0a1b2c3d4"
HEAD = "f0a1b2c3d4e5"   # 코드의 head. 새 이행을 더하면 여기도 바꾼다
TABLE = "student_enrollments"
STUDENTS = [("강하루", 2026, 2, 1, 7), ("서도담", 2026, 3, 2, 12), ("지난해", 2025, 3, 5, 1)]   # 이름, 학년도, 학년, 반, 번호


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "JWT_SECRET": "test-only-secret-" + "0" * 24, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def tables_of(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as con:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_table_comes_with_a_line_per_student_and_goes(tmp_path):
    db = tmp_path / "enroll.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    with sqlite3.connect(db) as con:
        con.executemany("INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES (?, ?, ?, ?, ?, 0)", STUDENTS)
        students_before = con.execute("SELECT * FROM students ORDER BY id").fetchall()
    before = tables_of(db)
    assert TABLE not in before and len(students_before) == 3

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert tables_of(db) == before | {TABLE}
    with sqlite3.connect(db) as con:
        lines = con.execute(f"SELECT s.name, e.school_year, e.grade, e.class_no, e.number, e.status, e.started_on, e.ended_on FROM {TABLE} e "
                            "JOIN students s ON s.id = e.student_id ORDER BY e.student_id").fetchall()
        assert lines == [(*one, "enrolled", None, None) for one in STUDENTS]   # 학생마다 지금 자리로 한 줄, 상태는 재학
        assert con.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE created_at IS NULL").fetchone() == (0,)
        columns = {row[1]: (row[3], row[5]) for row in con.execute(f"PRAGMA table_info({TABLE})")}   # 이름: (NOT NULL, 기본 키)
        assert columns == {"id": (1, 1), "student_id": (1, 0), "school_year": (1, 0), "grade": (1, 0), "class_no": (1, 0), "number": (1, 0),
                           "status": (1, 0), "started_on": (0, 0), "ended_on": (0, 0), "created_at": (1, 0)}
        assert {row[2] for row in con.execute(f"PRAGMA foreign_key_list({TABLE})")} == {"students"}
        indexes = {row[1]: row[2] for row in con.execute(f"PRAGMA index_list({TABLE})")}   # 이름: 유니크인가
        assert indexes["ix_student_enrollments_class"] == 0 and sorted(indexes.values()) == [0, 1]   # 반 찾기용 하나, 유니크 하나
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        with pytest.raises(sqlite3.IntegrityError):   # 한 학생의 같은 학년도에 둘째 줄은 들어가지 않는다
            con.execute(f"INSERT INTO {TABLE} (student_id, school_year, grade, class_no, number) VALUES (1, 2026, 2, 1, 8)")
    assert alembic(db, "upgrade", THIS).returncode == 0   # 다시 돌려도 그대로
    with sqlite3.connect(db) as con:
        assert con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone() == (3,)

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert tables_of(db) == before
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT * FROM students ORDER BY id").fetchall() == students_before   # 학생 표는 그대로
    assert alembic(db, "upgrade", "head").returncode == 0
    with sqlite3.connect(db) as con:
        assert con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone() == (3,)
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]


def test_an_empty_school_upgrades_to_an_empty_table(tmp_path):
    """학생이 한 명도 없는 DB(새로 설치한 곳)에서도 올라가고 표는 비어 있다."""
    db = tmp_path / "empty.db"

    done = alembic(db, "upgrade", "head")

    assert done.returncode == 0, done.stderr
    with sqlite3.connect(db) as con:
        assert con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone() == (0,)
