import os
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def run(db_path: Path, *args: str, password: str | None = None) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "JWT_SECRET": "test-only-secret-" + "0" * 24,
        "DATA_KEY": secrets.token_urlsafe(32),
        "PYTHONUTF8": "1",
        "APP_ENV": "prod",
    }
    env.pop("IEUMNOTE_PASSWORD", None)
    if password is not None:
        env["IEUMNOTE_PASSWORD"] = password
    return subprocess.run(
        [sys.executable, "-m", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_add_list_reset(tmp_path):
    db = tmp_path / "school.db"
    assert run(db, "alembic", "upgrade", "head").returncode == 0
    added = run(
        db,
        "app.counselor",
        "add",
        "--email",
        "Kim@School.kr",
        "--name",
        "김서연",
        "--password-env",
        "IEUMNOTE_PASSWORD",
        password="first-pass-1234",
    )
    assert added.returncode == 0, added.stderr
    assert "만들었습니다: kim@school.kr (김서연, counselor)" in added.stdout
    assert "first-pass" not in added.stdout
    listed = run(db, "app.counselor", "list")
    assert listed.returncode == 0
    assert "kim@school.kr\t김서연\tcounselor" in listed.stdout
    assert "1명" in listed.stdout
    again = run(
        db,
        "app.counselor",
        "add",
        "--email",
        "kim@school.kr",
        "--name",
        "다른",
        "--password-env",
        "IEUMNOTE_PASSWORD",
        password="first-pass-1234",
    )
    assert again.returncode != 0
    assert "이미 있는 이메일" in again.stderr
    short = run(
        db,
        "app.counselor",
        "add",
        "--email",
        "a@b.kr",
        "--name",
        "짧음",
        "--password-env",
        "IEUMNOTE_PASSWORD",
        password="short",
    )
    assert short.returncode != 0
    assert "8자 이상" in short.stderr
    bad = run(
        db,
        "app.counselor",
        "add",
        "--email",
        "not-an-email",
        "--name",
        "x",
        "--password-env",
        "IEUMNOTE_PASSWORD",
        password="first-pass-1234",
    )
    assert bad.returncode != 0
    assert "이메일 모양" in bad.stderr
    reset = run(
        db,
        "app.counselor",
        "reset",
        "--email",
        "kim@school.kr",
        "--password-env",
        "IEUMNOTE_PASSWORD",
        password="second-pass-5678",
    )
    assert reset.returncode == 0
    assert "비밀번호를 바꿨습니다" in reset.stdout
    missing = run(
        db,
        "app.counselor",
        "reset",
        "--email",
        "nobody@school.kr",
        "--password-env",
        "IEUMNOTE_PASSWORD",
        password="second-pass-5678",
    )
    assert missing.returncode != 0
    assert "없는 이메일" in missing.stderr
    with sqlite3.connect(db) as con:
        rows = con.execute("SELECT email, name, role, password_hash FROM counselors").fetchall()
        assert len(rows) == 1
        assert rows[0][:3] == ("kim@school.kr", "김서연", "counselor")
        assert rows[0][3].startswith("$argon2")
        assert "second-pass" not in rows[0][3]
        assert con.execute("SELECT action, counselor_id, detail FROM audit_logs ORDER BY id").fetchall() == [
            ("create_counselor", None, "cli"),
            ("reset_password", None, "cli"),
        ]
    assert run(db, "app.counselor", "add", "--email", "x@y.kr", "--name", "x", "--password-env", "NOPE").returncode != 0
