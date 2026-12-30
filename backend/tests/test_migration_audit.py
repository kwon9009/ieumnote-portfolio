import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BEFORE = "f6a7b8c9d0e1"
THIS = "a7b8c9d0e1f2"


def alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "JWT_SECRET": "test-only-secret-" + "0" * 24,
        "PYTHONUTF8": "1",
    }
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def rows(db_path: Path, sql: str) -> list:
    with sqlite3.connect(db_path) as con:
        return con.execute(sql).fetchall()


def test_upgrade_adds_ip_and_detail_and_downgrade_keeps_failure_records(tmp_path):
    db = tmp_path / "audit.db"
    assert alembic(db, "upgrade", BEFORE).returncode == 0
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@school.kr', 'x', '상담사', 'counselor')"
        )
        con.execute(
            "INSERT INTO audit_logs (id, counselor_id, action, target_type, target_id, created_at) VALUES (1, 1, 'view_dashboard', 'counselor', 1, '2026-10-01 00:00:00')"
        )

    assert alembic(db, "upgrade", "head").returncode == 0

    cols = {col[1]: col for col in rows(db, "PRAGMA table_info(audit_logs)")}
    assert {"ip", "detail"} <= set(cols)
    assert cols["counselor_id"][3] == 0
    assert cols["target_id"][3] == 0
    assert rows(db, "SELECT counselor_id, action, target_id, ip, detail FROM audit_logs") == [
        (1, "view_dashboard", 1, None, None)
    ]
    assert [(fk[2], fk[3], fk[4]) for fk in rows(db, "PRAGMA foreign_key_list(audit_logs)")] == [
        ("counselors", "counselor_id", "id")
    ]
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO audit_logs (counselor_id, action, target_type, target_id) VALUES (1, 'login', 'counselor', 1)"
        )
    assert rows(db, "SELECT created_at IS NOT NULL FROM audit_logs WHERE action = 'login'") == [(1,)]
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) "
            "VALUES (NULL, 'login_failed', 'counselor', NULL, '10.0.0.9', 'nobody@school.kr', '2026-10-02 00:00:00')"
        )

    refused = alembic(db, "downgrade", BEFORE)

    assert refused.returncode != 0
    assert "2년" in refused.stdout + refused.stderr
    assert rows(db, "SELECT version_num FROM alembic_version") == [(THIS,)]
    assert rows(db, "SELECT name FROM sqlite_master WHERE name LIKE '%alembic_tmp%'") == []
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM audit_logs WHERE counselor_id IS NULL")

    assert alembic(db, "downgrade", BEFORE).returncode == 0

    cols = {col[1]: col for col in rows(db, "PRAGMA table_info(audit_logs)")}
    assert "ip" not in cols
    assert "detail" not in cols
    assert cols["counselor_id"][3] == 1
    assert cols["target_id"][3] == 1
    assert rows(db, "SELECT counselor_id, action FROM audit_logs") == [(1, "view_dashboard"), (1, "login")]
