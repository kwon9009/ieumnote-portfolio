import sqlite3

from migration_db import alembic, columns_of, tables_of

THIS = "a9b8c7d6e5f4"
PREVIOUS = "e8f9a0b1c2d3"
HEAD = "a1b2c3d4e5f6"
COLUMNS = {"id", "run_id", "code", "key", "expires_at", "opened_at", "created_by", "created_at"}


def test_run_codes_table_comes_and_goes(tmp_path):
    db = tmp_path / "codes.db"
    assert alembic(db, "upgrade", PREVIOUS).returncode == 0
    assert "run_codes" not in tables_of(db)

    done = alembic(db, "upgrade", THIS)

    assert done.returncode == 0, done.stderr
    assert "run_codes" in tables_of(db)
    assert columns_of(db, "run_codes") == COLUMNS
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(THIS,)]
        assert any(row[1] == "ix_run_codes_code" for row in con.execute("PRAGMA index_list(run_codes)"))
    assert alembic(db, "upgrade", THIS).returncode == 0
    assert "run_codes" in tables_of(db)

    assert alembic(db, "downgrade", PREVIOUS).returncode == 0
    assert "run_codes" not in tables_of(db)
    assert alembic(db, "upgrade", "head").returncode == 0
    assert "run_codes" in tables_of(db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD,)]
