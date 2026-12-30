import sqlite3
from pathlib import Path

from migration_db import alembic, columns_of, tables_of

THIS = "b8c7d6e5f4a3"
PREVIOUS = "a9b8c7d6e5f4"
HEAD = "a1b2c3d4e5f6"
COLUMNS = {
    "id",
    "counselor_id",
    "assessment_id",
    "school_year",
    "grade",
    "class_no",
    "code",
    "expires_at",
    "closed_at",
    "created_at",
}


def runs_autoincrement(db_path: Path) -> bool:
    with sqlite3.connect(db_path) as con:
        sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'assessment_runs'").fetchone()[0]
    return "AUTOINCREMENT" in sql.upper()


def test_class_sessions_table_and_runs_column_come_and_go(tmp_path):
    db = tmp_path / "class.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "class_sessions" not in tables_of(db)
    assert "session_id" not in columns_of(db, "assessment_runs")
    assert runs_autoincrement(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert "class_sessions" in tables_of(db)
    assert columns_of(db, "class_sessions") == COLUMNS
    assert "session_id" in columns_of(db, "assessment_runs")
    assert runs_autoincrement(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
    assert alembic(db, "upgrade", THIS).returncode == 0

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "class_sessions" not in tables_of(db)
    assert "session_id" not in columns_of(db, "assessment_runs")
    assert runs_autoincrement(db)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "class_sessions" in tables_of(db)
    assert "session_id" in columns_of(db, "assessment_runs")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
