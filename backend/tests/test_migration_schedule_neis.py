import sqlite3

from migration_db import alembic, columns_of

THIS = "a4b5c6d7e8f9"
PREVIOUS = "f2a3b4c5d6e7"
HEAD = "a1b2c3d4e5f6"
COLUMNS = {"neis_group", "neis_type", "minutes", "headcount", "neis_line"}


def test_schedule_neis_columns_come_and_go(tmp_path):
    db = tmp_path / "schedule.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db, "schedule_items") & COLUMNS)
    done = alembic(db, "upgrade", THIS)
    assert done.returncode == 0, done.stderr
    assert COLUMNS <= columns_of(db, "schedule_items")
    assert alembic(db, "upgrade", THIS).returncode == 0
    assert COLUMNS <= columns_of(db, "schedule_items")
    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert not (columns_of(db, "schedule_items") & COLUMNS)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert COLUMNS <= columns_of(db, "schedule_items")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
