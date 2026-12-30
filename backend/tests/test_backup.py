import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import audit_report, main
from app import backup as backup_command
from app.core import backup_format, backups, crypto, server_lock
from app.core.clock import now_kst
from app.core.config import BACKUP_DIR
from app.database import Base, make_engine
from app.models import AuditLog, Case, Counselor, SessionNote, Student

BACKEND = Path(__file__).resolve().parents[1]
MARK = "NOTE-MARK-7f3a"
_OPENED: list[str] = []
_RECORDING = [False]


def _record_connects(event, args):
    if event == "sqlite3.connect" and _RECORDING[0]:
        _OPENED.append(str(args[0]))


sys.addaudithook(_record_connects)


def raw(path: Path, sql: str, *params) -> list:
    with closing(sqlite3.connect(path)) as con, con:
        return con.execute(sql, params).fetchall()


def small_db(path: Path) -> Path:
    """상담사, 학생, 케이스, 일지가 하나씩 있는 DB."""
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        counselor = Counselor(email="b@school.kr", name="백업상담사", password_hash="x")
        session.add(counselor)
        session.flush()
        student = Student(
            name="백업학생",
            school_year=2026,
            grade=1,
            class_no=1,
            number=1,
            counselor_id=counselor.id,
            concern_group="priority",
        )
        session.add(student)
        session.flush()
        case = Case(student_id=student.id, risk_level="watch", status="open", opened_at=datetime(2026, 10, 1))
        session.add(case)
        session.flush()
        session.add(
            SessionNote(
                case_id=case.id,
                counselor_id=counselor.id,
                held_at=datetime(2026, 10, 2, 10),
                content=f"{MARK} 상담 내용",
            )
        )
        session.commit()
    engine.dispose()
    return path


def made_files(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.inbak")) if folder.is_dir() else []


def fake_backup(
    folder: Path,
    at: datetime,
    mine: bool = True,
    kind: str = "백업",
    db: str = "test",
    suffix: str = "",
    made_by: str = "auto",
) -> Path:
    """헤더만 있는 백업 파일(내용은 DB가 아니다)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"이음노트-{kind}-{db}-{at:%Y%m%d-%H%M%S}{suffix}.inbak"
    blob = backup_format.seal(b"x" * 40, {"kind": made_by})
    path.write_bytes(blob if mine else blob[:10] + bytes(8) + blob[18:])
    return path


def other_key_token(data: bytes, aad: str) -> str:
    return crypto.encrypt(data, aad, key=crypto.derive_key(os.urandom(32), b"ieumnote/field/v1"))


def test_sealed_file_round_trips_and_binds_the_header(client, tmp_path):
    data = (tmp_path / "test.db").read_bytes()
    meta = {
        "made": "2026-10-29T09:02:13",
        "db": "test.db",
        "step": "e1f2a3b4c5d6",
        "kind": "manual",
        "bytes": len(data),
    }
    blob = backup_format.seal(data, meta)
    head = backup_format.read_head(blob)
    assert blob[:8] == backup_format.MAGIC
    assert blob[8] == 1
    assert blob[9] == 1
    assert head.key_id == backup_format.KEY_ID
    assert len(blob) == head.size + len(data) + backup_format.TAG_BYTES
    assert head.meta == meta
    assert backup_format.open_sealed(blob) == (meta, data)
    assert backup_format.seal(data, meta) != blob


def test_changed_cut_or_other_key_files_do_not_open(client, tmp_path):
    data = (tmp_path / "test.db").read_bytes()
    blob = backup_format.seal(data, {"db": "test.db"})
    head = backup_format.read_head(blob)
    changed_meta = blob[: head.size - 2] + bytes([blob[head.size - 2] ^ 1]) + blob[head.size - 1 :]
    other_key = blob[:10] + bytes(8) + blob[18:]
    renamed = blob.replace(b"test.db", b"Test.db", 1)
    cases = [
        (changed_meta, "손상"),
        (renamed, "손상"),
        (blob[:-1], "손상"),
        (blob + b"x", "손상"),
        (other_key, "다른 키"),
        (b"SQLite format 3\x00" + data[16:], "백업 파일이 아닙니다"),
        (blob[:8] + bytes([2]) + blob[9:], "더 새 버전"),
    ]
    for bad, words in cases:
        with pytest.raises(backup_format.BackupFileError) as caught:
            backup_format.open_sealed(bad)
        assert words in str(caught.value)
        assert caught.value.__context__ is None
        assert caught.value.__cause__ is None
    with pytest.raises(InvalidTag):
        AESGCM(crypto.FIELD_KEY).decrypt(head.nonce, blob[head.size :], blob[: head.size])


def test_backup_file_holds_no_plaintext(client, tmp_path):
    path = small_db(tmp_path / "school" / "test.db")
    made = backups.run(path, "manual")
    source, sealed = path.read_bytes(), made.read_bytes()
    assert "백업학생".encode() in source
    assert b"SQLite format 3" in source
    assert "백업학생".encode() not in sealed
    assert b"SQLite format 3" not in sealed
    assert MARK.encode("ascii") not in sealed
    meta, plain = backup_format.open_sealed(sealed)
    assert meta["db"] == "test.db"
    assert meta["kind"] == "manual"
    assert meta["step"] is None
    assert meta["bytes"] == len(plain)


def test_backup_writes_no_plaintext_file(client, tmp_path):
    path = small_db(tmp_path / "school" / "test.db")
    _OPENED.clear()
    _RECORDING[0] = True
    try:
        backups.run(path, "manual")
    finally:
        _RECORDING[0] = False
    source = path.resolve().as_uri() + "?mode=rw"
    assert ":memory:" in _OPENED
    assert source in _OPENED
    assert set(_OPENED) <= {":memory:", source}
    assert [item.name.endswith(".inbak") for item in (path.parent / "backups").iterdir()] == [True]


def test_written_file_is_checked_before_it_gets_its_name(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    old = [
        fake_backup(path.parent / "backups", now_kst() - timedelta(days=day))
        for day in range(40, 39 - backups.KEEP_LAST_DAYS, -1)
    ]
    original = backups._write_file
    monkeypatch.setattr(backups, "_write_file", lambda file, blob: original(file, blob[:-1] + bytes([blob[-1] ^ 1])))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "verify"
    assert sorted(item.name for item in (path.parent / "backups").iterdir()) == [item.name for item in old]


def test_backup_while_another_connection_writes(client, tmp_path):
    path = small_db(tmp_path / "school" / "test.db")
    stop = threading.Event()

    def writer():
        con = sqlite3.connect(path)
        while not stop.is_set():
            con.execute(
                "INSERT INTO audit_logs (action, target_type, created_at) VALUES ('test', 'db', CURRENT_TIMESTAMP)"
            )
            con.commit()
            time.sleep(0.01)
        con.close()

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        time.sleep(0.1)
        made = backups.run(path, "manual")
    finally:
        stop.set()
        thread.join()
    memory = sqlite3.connect(":memory:")
    memory.deserialize(backup_format.open_sealed(made.read_bytes())[1])
    assert backups.integrity_problems(memory) == []
    assert memory.execute("SELECT COUNT(*) FROM audit_logs WHERE action = 'test'").fetchone()[0] > 0
    memory.close()


def test_db_held_by_another_program_gives_up(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 0.5)
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        started = time.monotonic()
        with pytest.raises(backups.BackupError) as caught:
            backups.run(path, "manual")
        assert time.monotonic() - started < 15
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert caught.value.kind == "busy_db"
    assert "다른 프로그램" in caught.value.message
    assert made_files(path.parent / "backups") == []


def test_new_missing_odd_and_foreign_files(client, tmp_path):
    empty = tmp_path / "empty" / "new.db"
    empty.parent.mkdir()
    empty.touch()
    assert backups.run(empty, "manual") is None
    assert made_files(empty.parent / "backups") == []

    missing = tmp_path / "missing" / "gone.db"
    with pytest.raises(backups.BackupError) as caught:
        backups.run(missing, "manual")
    assert caught.value.kind == "missing_db"
    assert not missing.exists()

    junk = tmp_path / "junk" / "junk.db"
    junk.parent.mkdir()
    junk.write_bytes(os.urandom(4096))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(junk, "manual")
    assert caught.value.kind == "unreadable"

    odd = tmp_path / "C# 공부 %41" / "test.db"
    odd.parent.mkdir()
    shutil.copy(small_db(tmp_path / "plain" / "test.db"), odd)
    made = backups.run(odd, "manual")
    memory = sqlite3.connect(":memory:")
    memory.deserialize(backup_format.open_sealed(made.read_bytes())[1])
    assert memory.execute("SELECT name FROM students").fetchall() == [("백업학생",)]
    memory.close()
    assert sorted(item.name for item in tmp_path.iterdir()) == sorted(
        ["C# 공부 %41", "empty", "junk", "plain", "test.db"]
    )


def test_damaged_db_is_not_backed_up_and_older_backups_stay(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    old = [
        fake_backup(path.parent / "backups", now_kst() - timedelta(days=day))
        for day in range(40, 39 - backups.KEEP_LAST_DAYS, -1)
    ]
    monkeypatch.setattr(
        backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"]
    )
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "db_check"
    assert made_files(path.parent / "backups") == old
    assert backups.status(path)["attention"] == "db"


def test_not_enough_disk_space(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(
        backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000)
    )
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "disk"
    assert made_files(path.parent / "backups") == []


def test_backup_folder_rules(tmp_path, monkeypatch):
    assert BACKUP_DIR == ""
    assert os.environ.get("BACKUP_DIR") == ""
    db_file = tmp_path / "data" / "ieumnote.db"
    assert backups.folder_for(db_file) == tmp_path / "data" / "backups"
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))
    assert backups.folder_for(db_file) == tmp_path / "usb"
    monkeypatch.setattr(backups, "BACKUP_DIR", "mine")
    assert backups.folder_for(db_file) == tmp_path / "data" / "mine"


def test_refusal_rules(monkeypatch):
    kinds = {"C:\\": 3, "Z:\\": backups.DRIVE_REMOTE, "Q:\\": backups.DRIVE_NO_ROOT_DIR}
    places = backups.Places(
        sync_roots=[("OneDrive", "C:\\Users\\u\\OneDrive"), ("Dropbox", "D:\\Dropbox"), ("Google Drive", "G:\\")],
        drive_type=lambda root: kinds.get(root, 3),
        mounts=[("/", "ext4"), ("/mnt/nas", "cifs"), ("/srv/rclone", "fuse.rclone"), ("/var/lib/ieumnote", "ext4")],
    )
    refused = [
        ("C:\\Users\\u\\OneDrive\\backups", "OneDrive"),
        ("D:\\Dropbox\\x", "Dropbox"),
        ("G:\\내 드라이브\\b", "Google Drive"),
        ("C:\\My Drive\\b", "Google Drive"),
        ("\\\\nas\\share\\b", "네트워크 폴더"),
        ("\\\\?\\UNC\\nas\\share\\b", "네트워크 폴더"),
        ("Z:\\backups", "네트워크 폴더"),
        ("/mnt/nas/backups", "네트워크 폴더"),
        ("/srv/rclone/b", "네트워크 폴더"),
    ]
    for path, where in refused:
        assert backups.refused(path, places) == ("refused", where), path
    assert backups.refused("Q:\\backups", places) == ("missing_drive", "")
    for shared in ("E:\\Shared drives\\상담실\\backups", "E:\\공유 드라이브\\상담실", "E:\\다른 컴퓨터\\노트북"):
        assert backups.refused(shared, places) == ("refused", "Google Drive"), shared
    monkeypatch.setenv("USERNAME", "counselor")
    assert backups._mount_root("G") == "G:\\"
    assert backups._mount_root(" G: ") == "G:\\"
    assert backups._mount_root("C:\\Users\\%USERNAME%\\GoogleDrive") == "C:\\Users\\counselor\\GoogleDrive"
    for path in (
        "C:\\Users\\u\\Documents\\backups",
        "C:\\Users\\u\\OneDriveOld\\b",
        "/var/lib/ieumnote/backups",
        "E:\\usb",
    ):
        assert backups.refused(path, places) is None, path
    if os.name == "nt":
        assert backups.refused("c:\\users\\U\\onedrive\\b", places) == ("refused", "OneDrive")
    error = backups.BackupError("refused", "OneDrive")
    assert error.message == "백업 폴더가 OneDrive 안이라 쓰지 않았습니다. 이음노트 담당자에게 알려 주세요."


def test_refusal_reaches_the_default_folder_and_links(client, tmp_path, monkeypatch):
    onedrive = tmp_path / "od"
    path = small_db(onedrive / "school" / "test.db")
    monkeypatch.setenv("OneDrive", str(onedrive))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "refused"
    assert "OneDrive" in caught.value.message
    assert str(tmp_path) not in caught.value.message
    assert not (onedrive / "school" / "backups").exists()

    outside = small_db(tmp_path / "plain" / "test.db")
    target, link = onedrive / "x", tmp_path / "link"
    target.mkdir()
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link)
    monkeypatch.setattr(backups, "BACKUP_DIR", str(link))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(outside, "manual")
    assert caught.value.kind == "refused"
    assert made_files(target) == []


def test_pruning_by_day(tmp_path):
    now = datetime(2026, 10, 29, 12, 0, 0)
    busy = tmp_path / "busy"
    autos = [fake_backup(busy, datetime(2026, 10, 29, 9) - timedelta(days=day)) for day in range(14)]
    manuals = [fake_backup(busy, datetime(2026, 10, 29, 10, 0, second), made_by="manual") for second in range(50)]
    pre_restore = fake_backup(busy, datetime(2026, 10, 27, 15), kind="복구전")
    backups.prune(busy, "test", now)
    left = {item.name for item in busy.iterdir()}
    assert {item.name for item in autos} <= left
    assert pre_restore.name in left
    assert {item.name for item in manuals[-10:]} <= left
    assert len(left) == 14 + 10 + 1

    one_day = tmp_path / "one_day"
    morning = fake_backup(one_day, datetime(2026, 10, 28, 8, 30))
    fake_backup(one_day, datetime(2026, 10, 28, 12), made_by="manual")
    migration = fake_backup(one_day, datetime(2026, 10, 28, 13), made_by="command")
    evening = fake_backup(one_day, datetime(2026, 10, 28, 16), made_by="manual")
    backups.prune(one_day, "test", now)
    assert {item.name for item in one_day.iterdir()} == {morning.name, migration.name, evening.name}

    holiday = tmp_path / "holiday"
    before = [fake_backup(holiday, datetime(2026, 9, day, 9)) for day in (4, 5, 8, 9, 10, 11, 12)]
    today = [fake_backup(holiday, datetime(2026, 10, 29, hour)) for hour in (8, 10, 11)]
    ahead = fake_backup(holiday, datetime(2026, 11, 28, 9))
    backups.prune(holiday, "test", now)
    assert {item.name for item in holiday.iterdir()} == {item.name for item in before[1:] + today + [ahead]}

    other = tmp_path / "other"
    kept = [
        fake_backup(other, datetime(2026, 9, 1, 9), mine=False),
        fake_backup(other, datetime(2026, 9, 1, 9), db="bulk"),
        fake_backup(other, datetime(2026, 9, 1, 9), suffix=" (복사본)"),
        fake_backup(other, datetime(2026, 9, 1, 9), kind="복구전", mine=False),
    ]
    recent = [fake_backup(other, datetime(2026, 10, day, 9)) for day in range(30 - backups.KEEP_LAST_DAYS, 30)]
    old_pre = fake_backup(other, datetime(2026, 9, 1, 9), kind="복구전")
    old_command = fake_backup(other, datetime(2026, 10, 2, 9), made_by="command")
    old_temp, fresh_temp = (
        other / ".이음노트-백업-test-20261029-090000.inbak.123.tmp",
        other / ".이음노트-백업-test-20261029-100000.inbak.456.tmp",
    )
    old_temp.write_bytes(b"x")
    fresh_temp.write_bytes(b"x")
    os.utime(old_temp, (time.time() - 7200, time.time() - 7200))
    backups.prune(other, "test", now)
    assert {item.name for item in other.iterdir()} == {item.name for item in kept + recent + [old_pre]} | {
        fresh_temp.name
    }
    assert not old_command.exists()


def test_today_uses_the_korean_date_and_only_this_key(tmp_path):
    folder = tmp_path / "b"
    fake_backup(folder, datetime(2026, 10, 28, 23, 50))
    fake_backup(folder, datetime(2026, 10, 29, 8), mine=False)
    fake_backup(folder, datetime(2026, 10, 29, 9), kind="복구전")
    assert not backups.made_on(folder, "test", datetime(2026, 10, 29).date())
    fake_backup(folder, datetime(2026, 10, 29, 0, 30))
    assert backups.made_on(folder, "test", datetime(2026, 10, 29).date())


def test_status_line_values(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    assert backups.status(path) == {
        "last_at": None,
        "running": False,
        "failed_at": None,
        "failure": None,
        "attention": None,
    }
    backups.run(path, "manual")
    first = backups.status(path)
    assert first["last_at"] is not None
    assert first["attention"] is None
    assert first["failure"] is None
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 0)
    time.sleep(1.1)
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    with pytest.raises(backups.BackupError):
        backups.run(path, "manual")
    holder.execute("ROLLBACK")
    holder.close()
    failed = backups.status(path)
    assert failed["attention"] == "backup"
    assert failed["failure"].startswith("다른 프로그램")
    assert failed["last_at"] == first["last_at"]
    same_second = fake_backup(path.parent / "backups", failed["failed_at"])
    assert backups.status(path)["failure"] is not None
    same_second.unlink()
    elsewhere = fake_backup(path.parent / "backups", failed["failed_at"] + timedelta(seconds=1))
    assert backups.status(path)["failure"] is None
    assert backups.status(path)["attention"] is None
    elsewhere.unlink()
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 30)
    time.sleep(1.1)
    backups.run(path, "manual")
    assert backups.status(path)["attention"] is None
    assert backups.status(path)["failure"] is None

    stale = tmp_path / "stale" / "test.db"
    stale.parent.mkdir()
    fake_backup(stale.parent / "backups", now_kst() - timedelta(days=3))
    assert backups.status(stale)["attention"] == "backup"
    backups.mark_pending(stale)
    assert backups.status(stale)["attention"] is None
    assert backups.status(stale)["running"] is True


def test_two_backups_in_the_same_second_keep_both(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2026, 10, 29, 9, 2, 13))
    first, second = backups.run(path, "auto"), backups.run(path, "manual")
    assert [first.name, second.name] == [
        "이음노트-백업-test-20261029-090213.inbak",
        "이음노트-백업-test-20261029-090213-2.inbak",
    ]
    assert [backup_format.open_sealed(item.read_bytes())[0]["kind"] for item in (first, second)] == ["auto", "manual"]
    assert backups.newest(path.parent / "backups", "test").path == second


def test_today_is_the_korean_date_of_the_app_clock(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 2, 7, 0, 0))
    backups.run(path, "manual")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 2, 8, 0, 0))
    backups.daily_once(path)
    assert len(made_files(path.parent / "backups")) == 1
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 3, 8, 0, 0))
    backups.daily_once(path)
    assert len(made_files(path.parent / "backups")) == 2


def test_short_lock_on_windows_and_write_errors(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    real_rename, attempts = os.rename, []

    def held_twice(source, target):
        attempts.append(target)
        if len(attempts) <= 2:
            raise PermissionError(13, "다른 프로그램이 파일을 잡고 있음")
        real_rename(source, target)

    monkeypatch.setattr(backups.os, "rename", held_twice)
    assert backups.run(path, "manual") is not None
    assert len(attempts) == (3 if os.name == "nt" else 0)
    monkeypatch.setattr(backups.os, "rename", real_rename)

    def half_written(file, blob):
        file.write_bytes(blob[:10])
        raise OSError(28, "디스크가 가득 참")

    monkeypatch.setattr(backups, "_write_file", half_written)
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "write"
    assert list((path.parent / "backups").glob(".*.tmp")) == []


def test_future_dated_backup_does_not_hide_problems(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    fake_backup(path.parent / "backups", now_kst() - timedelta(days=3))
    fake_backup(path.parent / "backups", now_kst() + timedelta(days=30))
    assert backups.status(path)["attention"] == "backup"
    assert backups.status(path)["last_at"] < now_kst()
    monkeypatch.setattr(
        backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000)
    )
    with pytest.raises(backups.BackupError):
        backups.run(path, "manual")
    assert backups.status(path)["failure"] == backups.MESSAGES["disk"]


def test_usb_backup_folder(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    usb = tmp_path / "usb" / "이음노트백업"
    monkeypatch.setattr(backups, "BACKUP_DIR", str(usb))
    shown = backups.status(path)
    assert shown["attention"] == "backup"
    assert shown["failure"] == backups.MESSAGES["missing_drive"]
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "auto")
    assert caught.value.kind == "missing_drive"
    assert not usb.exists()
    usb.mkdir(parents=True)
    assert backups.status(path)["failure"] is None
    assert backups.status(path)["attention"] is None
    monkeypatch.setattr(backups, "_same_volume", lambda _folder, _db_file: False)
    monkeypatch.setattr(
        backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 150 * 2**20, 150 * 2**20)
    )
    made = backups.run(path, "manual")
    assert made.parent == usb
    assert backups.status(path)["attention"] is None
    shutil.rmtree(usb)
    shown = backups.status(path)
    assert shown["attention"] == "backup"
    assert shown["last_at"] is None
    assert shown["failure"] == backups.MESSAGES["missing_drive"]
    usb.mkdir(parents=True)
    monkeypatch.setattr(backups, "_same_volume", lambda _folder, _db_file: True)
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "disk"


def test_db_problems_come_before_folder_problems(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))
    real_check = backups.integrity_problems
    monkeypatch.setattr(
        backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"]
    )
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "auto")
    assert caught.value.kind == "db_check"
    assert backups.status(path)["attention"] == "db"
    monkeypatch.setattr(backups, "integrity_problems", real_check)
    monkeypatch.setattr(backups, "BACKUP_DIR", "")
    cut = small_db(tmp_path / "cut" / "test.db")
    with closing(sqlite3.connect(cut)) as con, con:
        con.executemany(
            "INSERT INTO audit_logs (action, target_type, detail, created_at) VALUES ('view_case', 'case', ?, CURRENT_TIMESTAMP)",
            [("x" * 150,)] * 300,
        )
    data = cut.read_bytes()
    cut.write_bytes(data[: len(data) // 2])
    with pytest.raises(backups.BackupError) as caught:
        backups.run(cut, "manual")
    assert caught.value.kind == "db_check"


def test_disk_read_error_is_not_called_busy(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    real_connect = backups._connect

    class FailingSource:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, *args):
            return self.connection.execute(*args)

        def backup(self, *_args, **_kwargs):
            raise sqlite3.OperationalError("disk I/O error")

        def close(self):
            self.connection.close()

    monkeypatch.setattr(backups, "_connect", lambda db_file, timeout: FailingSource(real_connect(db_file, timeout)))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "unreadable"
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))
    assert backups.status(path)["failure"] == backups.MESSAGES["unreadable"]


def test_empty_migration_table_and_wal_mode_still_back_up(client, tmp_path):
    path = small_db(tmp_path / "school" / "test.db")
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
    made = backups.run(path, "manual")
    assert backup_format.open_sealed(made.read_bytes())[0]["step"] is None
    wal = small_db(tmp_path / "wal" / "test.db")
    with closing(sqlite3.connect(wal)) as con:
        assert con.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    made = backups.run(wal, "manual")
    assert backups.verify_file(made) is None


def test_unexpected_error_is_one_line_for_the_counselor(client, login_as, monkeypatch):
    headers = login_as("test@school.kr")
    monkeypatch.setattr(backups, "snapshot", lambda _db_file: 1 / 0)
    pressed = client.post("/api/backup", headers=headers)
    assert pressed.status_code == 503
    assert pressed.json()["detail"] == backups.MESSAGES["unexpected"]
    shown = client.get("/api/backup", headers=headers).json()
    assert shown["attention"] == "backup"
    assert shown["failure"] == backups.MESSAGES["unexpected"]


def test_unlistable_folder_does_not_break_status(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    backups.run(path, "manual")

    def denied(_self):
        raise PermissionError(13, "거부")

    monkeypatch.setattr(Path, "iterdir", denied)
    shown = backups.status(path)
    assert shown["attention"] == "backup"
    assert shown["failure"] == backups.MESSAGES["folder"]
    assert shown["last_at"] is None
    assert backups.run(path, "manual") is not None
    made = len(made_files(path.parent / "backups"))
    for _hour in range(3):
        backups.daily_once(path)
    assert len(made_files(path.parent / "backups")) == made


def test_quoted_backup_dir_stops_with_a_hint(client):
    env = {**os.environ, "BACKUP_DIR": "E:\x08ackups", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-c", "import app.core.config"], cwd=BACKEND, env=env, capture_output=True)
    assert done.returncode != 0
    assert "따옴표" in done.stderr.decode("utf-8")


def test_api_status_and_back_up_now(client, login_as, tmp_path):
    repo_backups = BACKEND / "backups"
    before = sorted(repo_backups.iterdir()) if repo_backups.is_dir() else None
    assert client.get("/api/backup").status_code == 401
    headers = login_as("test@school.kr")
    status_line = client.get("/api/backup", headers=headers)
    assert status_line.status_code == 200
    assert status_line.json() == {
        "last_at": None,
        "running": False,
        "failed_at": None,
        "failure": None,
        "attention": None,
    }
    path = tmp_path / "test.db"
    assert raw(path, "SELECT COUNT(*) FROM audit_logs WHERE target_type = 'db'") == [(0,)]

    made = client.post("/api/backup", headers=headers)
    assert made.status_code == 200
    assert made.json()["last_at"] is not None
    assert made.json()["attention"] is None
    assert str(tmp_path) not in made.text
    assert ".inbak" not in made.text
    files = made_files(tmp_path / "backups")
    assert len(files) == 1
    assert files[0].name.startswith("이음노트-백업-test-")
    me = raw(path, "SELECT id FROM counselors WHERE email = 'test@school.kr'")[0][0]
    assert raw(path, "SELECT counselor_id, target_type, detail FROM audit_logs WHERE action = 'backup'") == [
        (me, "db", f"수동, {files[0].name}")
    ]
    assert (sorted(repo_backups.iterdir()) if repo_backups.is_dir() else None) == before


def test_header_polling_carries_the_backup_mark(client, login_as, tmp_path, monkeypatch):
    headers = login_as("test@school.kr")
    monkeypatch.setattr(backups, "ATTENTION_FRESH", 0)

    def poll():
        return client.get("/api/alerts/pending", headers=headers).json()["backup_attention"]

    assert poll() is None
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))
    assert poll() == "backup"
    monkeypatch.setattr(backups, "BACKUP_DIR", "")
    monkeypatch.setattr(
        backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"]
    )
    assert client.post("/api/backup", headers=headers).status_code == 503
    assert poll() == "db"
    monkeypatch.setattr(backups, "status", lambda _db_file: 1 / 0)
    response = client.get("/api/alerts/pending", headers=headers)
    assert response.status_code == 200
    assert response.json()["backup_attention"] == "backup"

    def slow_status(db_file):
        time.sleep(3)
        return {"attention": None}

    monkeypatch.setattr(backups, "status", slow_status)
    started = time.monotonic()
    response = client.get("/api/alerts/pending", headers=headers)
    assert response.status_code == 200
    assert time.monotonic() - started < 2
    assert response.json()["unacked"] == 0


def test_unresolvable_folder_path_is_a_folder_problem(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")

    def broken(_path, *args, **kwargs):
        raise OSError(22, "인식할 수 없는 볼륨")

    monkeypatch.setattr(backups.os.path, "realpath", broken)
    shown = backups.status(path)
    assert shown["attention"] == "backup"
    assert shown["failure"] == backups.MESSAGES["folder"]


def test_mark_right_after_a_failure_does_not_wait_for_a_slow_folder(client, login_as, monkeypatch):
    headers = login_as("test@school.kr")

    def poll():
        return client.get("/api/alerts/pending", headers=headers).json()["backup_attention"]

    assert poll() is None
    monkeypatch.setattr(
        backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000)
    )
    assert client.post("/api/backup", headers=headers).status_code == 503

    def slow_status(db_file):
        time.sleep(3)
        return {"attention": None}

    monkeypatch.setattr(backups, "status", slow_status)
    started = time.monotonic()
    assert poll() == "backup"
    assert time.monotonic() - started < 2


def test_restart_keeps_the_db_problem_line(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    backups.run(path, "auto")
    monkeypatch.setattr(
        backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"]
    )
    with pytest.raises(backups.BackupError):
        backups.run(path, "manual")
    assert backups.status(path)["attention"] == "db"
    backups._state.pop(str(path), None)
    backups.mark_pending(path)
    backups.daily_once(path)
    assert backups.status(path)["attention"] == "db"
    assert len(made_files(path.parent / "backups")) == 1


def test_api_busy_and_refused_folder(client, login_as, tmp_path, monkeypatch):
    headers = login_as("test@school.kr")
    with backups._lock:
        busy = client.post("/api/backup", headers=headers)
    assert busy.status_code == 409
    assert busy.json()["detail"] == "백업 중입니다. 잠시 뒤 다시 눌러 주세요."
    monkeypatch.setattr(backups, "BACKUP_DIR", "\\\\nas\\share\\ieumnote")
    refused = client.post("/api/backup", headers=headers)
    assert refused.status_code == 503
    assert (
        refused.json()["detail"] == "백업 폴더가 네트워크 폴더 안이라 쓰지 않았습니다. 이음노트 담당자에게 알려 주세요."
    )
    assert client.get("/api/backup", headers=headers).json()["attention"] == "backup"


def wait_until(condition, seconds: float = 15) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_daily_backup_when_the_server_starts(client, tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    with engine.connect() as connection:
        db_file = backups.database_file(connection)
    with TestClient(main.app):
        assert wait_until(lambda: made_files(tmp_path / "backups") and not backups.status(db_file)["running"])
    assert len(made_files(tmp_path / "backups")) == 1
    assert [row[0].split(", ")[0] for row in raw(path, "SELECT detail FROM audit_logs WHERE action = 'backup'")] == [
        "자동"
    ]
    assert raw(path, "SELECT counselor_id FROM audit_logs WHERE action = 'backup'") == [(None,)]
    with TestClient(main.app):
        assert wait_until(lambda: not backups.status(db_file)["running"])
    assert len(made_files(tmp_path / "backups")) == 1

    for item in made_files(tmp_path / "backups"):
        item.unlink()
    monkeypatch.setattr(backups, "run", lambda *_args, **_kwargs: 1 / 0)
    with TestClient(main.app) as live:
        assert wait_until(lambda: not backups.status(db_file)["running"])
        assert live.get("/api/health").status_code == 200
    assert backups.status(db_file)["attention"] == "backup"
    engine.dispose()


def test_no_backup_when_the_startup_check_stops(tmp_path, monkeypatch):
    path = tmp_path / "before.db"
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sqlite3.connect(path) as con:
        con.execute(
            "INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)"
        )
    monkeypatch.setattr(main, "engine", engine)
    with pytest.raises(RuntimeError, match="마이그레이션 전"):
        with TestClient(main.app):
            pass
    time.sleep(0.5)
    assert not (tmp_path / "backups").exists()
    lock = server_lock.hold(path)
    assert lock is not None
    server_lock.release(lock)
    engine.dispose()


def test_second_server_on_the_same_db_does_not_start(tmp_path, monkeypatch):
    path = small_db(tmp_path / "test.db")
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "SERVER_WAIT", 0.3)
    with TestClient(main.app):
        with pytest.raises(
            RuntimeError, match=rf"이 DB로 켜진 서버가 이미 있거나 복구 중입니다\(서버 PID {os.getpid()}, "
        ):
            with TestClient(main.app):
                pass
    lock = server_lock.hold(path)
    try:
        with pytest.raises(RuntimeError, match="복구 중"):
            with TestClient(main.app):
                pass
    finally:
        server_lock.release(lock)
    with TestClient(main.app) as live:
        assert live.get("/api/health").status_code == 200
    assert server_lock.lock_file(path).name == "test.db.server-lock"
    engine.dispose()


def test_server_locks_before_it_opens_the_db(tmp_path, monkeypatch):
    missing = tmp_path / "missing.db"
    engine = make_engine(f"sqlite:///{missing}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "SERVER_WAIT", 0.2)
    lock = server_lock.hold(missing, role="복구")
    try:
        with pytest.raises(RuntimeError, match=r"복구 중입니다\(복구 PID"):
            with TestClient(main.app):
                pass
        assert not missing.exists()
        before = tmp_path / "before.db"
        plain = make_engine(f"sqlite:///{before}")
        Base.metadata.create_all(plain)
        raw(
            before,
            "INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)",
        )
        monkeypatch.setattr(main, "engine", plain)
        held = server_lock.hold(before, role="복구")
        try:
            with pytest.raises(RuntimeError, match="복구 중"):
                with TestClient(main.app):
                    pass
        finally:
            server_lock.release(held)
        plain.dispose()
    finally:
        server_lock.release(lock)
    engine.dispose()


def test_server_refuses_to_start_as_root(tmp_path, monkeypatch):
    path = small_db(tmp_path / "test.db")
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "running_as_root", lambda: True)
    with pytest.raises(RuntimeError, match="root로는 서버를 켜지 않습니다"):
        with TestClient(main.app):
            pass
    assert not server_lock.lock_file(path).exists()
    engine.dispose()


def test_server_waits_for_a_lock_that_is_let_go(tmp_path, monkeypatch):
    path = small_db(tmp_path / "test.db")
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "SERVER_WAIT", 3)
    lock = server_lock.hold(path)
    threading.Timer(0.3, server_lock.release, args=(lock,)).start()
    with TestClient(main.app) as live:
        assert live.get("/api/health").status_code == 200
    engine.dispose()


def test_linux_lock_does_not_wait(tmp_path, monkeypatch):
    calls = []

    def flock(fd, flags):
        calls.append(flags)
        if len(calls) > 1:
            raise BlockingIOError

    monkeypatch.setitem(sys.modules, "fcntl", types.SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=flock))
    monkeypatch.setattr(
        server_lock,
        "os",
        types.SimpleNamespace(
            **{**{name: getattr(os, name) for name in dir(os) if not name.startswith("__")}, "name": "posix"}
        ),
    )
    first = server_lock.hold(tmp_path / "x.db")
    with pytest.raises(server_lock.Held):
        server_lock.hold(tmp_path / "x.db")
    server_lock.release(first)
    assert calls == [2 | 4, 2 | 4]


def test_server_starts_without_a_lock_file_it_cannot_make(tmp_path, monkeypatch, caplog):
    path = small_db(tmp_path / "test.db")
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "hold", lambda *_args, **_kwargs: None)
    with TestClient(main.app) as live:
        assert live.get("/api/health").status_code == 200
    assert "서버 잠금 파일을 열지 못했습니다" in caplog.text
    assert str(server_lock.lock_file(path)) in caplog.text
    engine.dispose()


def test_wrong_key_db_is_not_sealed_and_plain_db_is(client, tmp_path):
    path = small_db(tmp_path / "wrong" / "test.db")
    with sqlite3.connect(path) as con:
        con.execute("UPDATE students SET concern_group = ?", (other_key_token(b'"general"', "students.concern_group"),))
        con.execute("UPDATE cases SET risk_level = ?", (other_key_token(b'"watch"', "cases.risk_level"),))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "command")
    assert caught.value.kind == "key"
    assert made_files(path.parent / "backups") == []

    plain = small_db(tmp_path / "plain" / "test.db")
    with sqlite3.connect(plain) as con:
        con.execute("UPDATE students SET concern_group = 'priority'")
        con.execute("UPDATE cases SET risk_level = 'watch'")
    assert backups.run(plain, "command") is not None


def test_weekly_check_opens_the_newest_backup(client, tmp_path):
    path = small_db(tmp_path / "school" / "test.db")
    made = backups.run(path, "manual")
    assert backups.check_if_due(path) == "이상 없음"
    assert raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup'") == [
        (f"자동, {made.name}, 이상 없음",)
    ]
    assert backups.check_if_due(path) is None
    with sqlite3.connect(path) as con:
        con.execute("UPDATE audit_logs SET created_at = datetime('now', '-8 days') WHERE action = 'check_backup'")
    assert backups.check_if_due(path) == "이상 없음"
    blob = made.read_bytes()
    made.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
    with sqlite3.connect(path) as con:
        con.execute("DELETE FROM audit_logs WHERE action = 'check_backup'")
    assert "손상" in backups.check_if_due(path)
    assert "실패" in raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup'")[0][0]
    assert backups.status(path)["attention"] == "backup"


def test_weekly_check_reads_an_older_backup_and_keeps_its_failure(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 2, 8, 0))
    yesterday = backups.run(path, "auto")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 3, 8, 0))
    backups.daily_once(path)
    rows = raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup'")
    assert len(rows) == 1
    assert yesterday.name in rows[0][0]
    blob = yesterday.read_bytes()
    yesterday.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("DELETE FROM audit_logs WHERE action = 'check_backup'")
    assert "손상" in backups.check_if_due(path)
    backups.run(path, "manual")
    assert backups.status(path)["attention"] == "backup"
    assert backups.status(path)["failure"] == backups.MESSAGES["check"]
    backups._state.pop(str(path), None)
    backups.mark_pending(path)
    assert backups.status(path)["failure"] == backups.MESSAGES["check"]
    assert backups.check_if_due(path) is None
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 4, 8, 0))
    with closing(sqlite3.connect(path)) as con, con:
        con.execute(
            "UPDATE audit_logs SET created_at = datetime('now', '-1 day', '-1 minute') WHERE action = 'check_backup'"
        )
    assert "손상" in backups.check_if_due(path)
    assert (
        yesterday.name
        in raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup' ORDER BY id DESC LIMIT 1")[0][0]
    )
    with closing(sqlite3.connect(path)) as con, con:
        con.execute(
            "UPDATE audit_logs SET created_at = datetime('now', '-1 day', '-1 minute') WHERE action = 'check_backup'"
        )
    yesterday.unlink()
    assert backups.check_if_due(path) == "이상 없음"
    assert backups.status(path)["attention"] is None
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("UPDATE audit_logs SET created_at = datetime('now', '-8 days') WHERE action = 'check_backup'")
        con.execute(
            "INSERT INTO audit_logs (action, target_type, detail, created_at) VALUES ('check_backup', 'db', '자동 · x · 이상 없음', datetime('now', '+30 days'))"
        )
    assert backups.check_if_due(path) == "이상 없음"


def test_backup_command(client, tmp_path):
    path = tmp_path / "test.db"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{path.as_posix()}",
        "BACKUP_DIR": "",
        "PYTHONUTF8": "0",
        "PYTHONIOENCODING": "cp949",
    }
    done = subprocess.run([sys.executable, "-m", "app.backup"], cwd=BACKEND, env=env, capture_output=True)
    out = done.stdout.decode("cp949")
    assert done.returncode == 0
    assert "백업했습니다" in out
    assert str(path) in out
    assert b"Error" not in done.stderr
    assert len(made_files(tmp_path / "backups")) == 1
    assert raw(path, "SELECT detail FROM audit_logs WHERE action = 'backup'")[0][0].startswith("명령, ")
    missing = tmp_path / "nope" / "missing.db"
    env["DATABASE_URL"] = f"sqlite:///{missing.as_posix()}"
    done = subprocess.run([sys.executable, "-m", "app.backup"], cwd=BACKEND, env=env, capture_output=True)
    assert done.returncode == 1
    assert "DB 파일이 없습니다" in done.stdout.decode("cp949")
    assert not missing.exists()


def test_backup_command_refuses_root(monkeypatch, capsys):
    monkeypatch.setattr(backup_command, "running_as_root", lambda: True)
    assert backup_command.main() == 1
    assert "root로는 돌리지 않습니다" in capsys.readouterr().out


def test_monthly_report_shows_backup_rows(db):
    at = now_kst() - timedelta(hours=9)
    db.add_all(
        [
            AuditLog(
                action="backup",
                target_type="db",
                detail="자동 · 이음노트-백업-test-20261029-090000.inbak",
                created_at=at,
            ),
            AuditLog(
                action="check_backup",
                target_type="db",
                detail="자동 · 이음노트-백업-test-20261029-090000.inbak · 실패: 손상",
                created_at=at,
            ),
        ]
    )
    db.commit()
    text = audit_report.report(db, f"{now_kst():%Y-%m}")
    assert "(자동, 명령): backup 1, check_backup 1" in text
    assert "백업 풀어 보기 실패" in text


def test_gitignore_keeps_backups_out_of_git():
    lines = (BACKEND.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {"backend/backups/", "*.inbak", "*.inbak.*.tmp", "*.server-lock", "*.db"} <= set(lines)
