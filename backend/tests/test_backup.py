"""F5-2a: 백업 — 파일 형식 · 메모리 스냅숏(평문 파일 없음) · 쓰고 다시 풀어 보기 · 거절 폴더 · 날짜별 솎기 · 상태 · 주소 · 날마다 작업 · 주 1회 풀어 보기 · 명령.

키는 conftest의 무작위 DATA_KEY. 백업은 테스트 DB(tmp_path) 옆 backups 폴더에 생긴다 — 개발 DB · 저장소의 backend/backups는 건드리지 않는다.
"""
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


sys.addaudithook(_record_connects)   # 뗄 수 없어 깃발로 켜고 끈다


def raw(path: Path, sql: str, *params) -> list:
    with closing(sqlite3.connect(path)) as con, con:   # with만 쓰면 연결이 닫히지 않는다(윈도에서 그 DB를 지우거나 바꾸지 못한다)
        return con.execute(sql, params).fetchall()


def small_db(path: Path) -> Path:
    """상담사 · 학생(관심군) · 케이스 · 일지 하나씩 든 DB — 칸은 앱 타입을 거쳐 암호문"""
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        counselor = Counselor(email="b@school.kr", name="백업상담사", password_hash="x")
        session.add(counselor)
        session.flush()
        student = Student(name="백업학생", school_year=2026, grade=1, class_no=1, number=1, counselor_id=counselor.id, concern_group="priority")
        session.add(student)
        session.flush()
        case = Case(student_id=student.id, risk_level="watch", status="open", opened_at=datetime(2026, 10, 1))
        session.add(case)
        session.flush()
        session.add(SessionNote(case_id=case.id, counselor_id=counselor.id, held_at=datetime(2026, 10, 2, 10), content=f"{MARK} 상담 내용"))
        session.commit()
    engine.dispose()
    return path


def made_files(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.inbak")) if folder.is_dir() else []


def fake_backup(folder: Path, at: datetime, mine: bool = True, kind: str = "백업", db: str = "test", suffix: str = "", made_by: str = "auto") -> Path:
    """이름 · 헤더만 진짜인 백업 파일(속은 DB가 아닌 40바이트) — 솎기 · 목록 · 상태 테스트용. made_by는 헤더 메타의 kind"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"이음노트-{kind}-{db}-{at:%Y%m%d-%H%M%S}{suffix}.inbak"
    blob = backup_format.seal(b"x" * 40, {"kind": made_by})
    path.write_bytes(blob if mine else blob[:10] + bytes(8) + blob[18:])
    return path


def other_key_token(data: bytes, aad: str) -> str:
    return crypto.encrypt(data, aad, key=crypto.derive_key(os.urandom(32), b"ieumnote/field/v1"))


def test_sealed_file_round_trips_and_binds_the_header(client, tmp_path):
    """형식: 'IEUMBAK' · 버전 1 · 키 버전 1 · 이 키의 표시 · 메타 — 풀면 바이트까지 같다. 같은 DB도 매번 다른 파일(nonce)"""
    data = (tmp_path / "test.db").read_bytes()
    meta = {"made": "2026-10-29T09:02:13", "db": "test.db", "step": "e1f2a3b4c5d6", "kind": "manual", "bytes": len(data)}
    blob = backup_format.seal(data, meta)
    head = backup_format.read_head(blob)
    assert blob[:8] == backup_format.MAGIC and blob[8] == 1 and blob[9] == 1 and head.key_id == backup_format.KEY_ID
    assert len(blob) == head.size + len(data) + backup_format.TAG_BYTES and head.meta == meta
    assert backup_format.open_sealed(blob) == (meta, data)
    assert backup_format.seal(data, meta) != blob


def test_changed_cut_or_other_key_files_do_not_open(client, tmp_path):
    """헤더 한 글자 · 메타 값 바꾸기 · 끝 자르기 · 덧붙이기 → 손상, 다른 키 → '다른 키', 칸 암호화 키로는 열리지 않는다 — 문장에 키 · 값이 없고 예외 체인이 없다"""
    data = (tmp_path / "test.db").read_bytes()
    blob = backup_format.seal(data, {"db": "test.db"})
    head = backup_format.read_head(blob)
    changed_meta = blob[:head.size - 2] + bytes([blob[head.size - 2] ^ 1]) + blob[head.size - 1:]
    other_key = blob[:10] + bytes(8) + blob[18:]
    renamed = blob.replace(b"test.db", b"Test.db", 1)   # 메타는 JSON으로 읽히지만, 헤더 전체가 인증돼 있어 열리지 않는다
    cases = [(changed_meta, "손상"), (renamed, "손상"), (blob[:-1], "손상"), (blob + b"x", "손상"), (other_key, "다른 키"),
             (b"SQLite format 3\x00" + data[16:], "백업 파일이 아닙니다"), (blob[:8] + bytes([2]) + blob[9:], "더 새 버전")]
    for bad, words in cases:
        with pytest.raises(backup_format.BackupFileError) as caught:
            backup_format.open_sealed(bad)
        assert words in str(caught.value) and caught.value.__context__ is None and caught.value.__cause__ is None
    with pytest.raises(InvalidTag):
        AESGCM(crypto.FIELD_KEY).decrypt(head.nonce, blob[head.size:], blob[:head.size])


def test_backup_file_holds_no_plaintext(client, tmp_path):
    """백업 파일엔 일지 표지 · 학생 이름(평문 칸) · SQLite 머리가 없다 — 대조로 원본 DB 파일엔 있다"""
    path = small_db(tmp_path / "school" / "test.db")
    made = backups.run(path, "manual")
    source, sealed = path.read_bytes(), made.read_bytes()
    assert "백업학생".encode("utf-8") in source and b"SQLite format 3" in source
    assert "백업학생".encode("utf-8") not in sealed and b"SQLite format 3" not in sealed and MARK.encode("ascii") not in sealed
    meta, plain = backup_format.open_sealed(sealed)
    assert meta["db"] == "test.db" and meta["kind"] == "manual" and meta["step"] is None and meta["bytes"] == len(plain)


def test_backup_writes_no_plaintext_file(client, tmp_path):
    """평문 DB 사본을 디스크에 만들지 않는다 — 백업 중에 열린 DB는 메모리 DB와 원본(mode=rw)뿐, 끝나면 폴더엔 .inbak 하나뿐"""
    path = small_db(tmp_path / "school" / "test.db")
    _OPENED.clear()
    _RECORDING[0] = True
    try:
        backups.run(path, "manual")
    finally:
        _RECORDING[0] = False
    source = path.resolve().as_uri() + "?mode=rw"
    assert ":memory:" in _OPENED and source in _OPENED
    assert set(_OPENED) <= {":memory:", source}
    assert [item.name.endswith(".inbak") for item in (path.parent / "backups").iterdir()] == [True]


def test_written_file_is_checked_before_it_gets_its_name(client, tmp_path, monkeypatch):
    """쓴 파일을 다시 읽어 풀어 본 뒤에야 정상 이름 — 한 바이트가 틀리게 쓰이면 실패 · 임시 파일도 지우고 · 솎지도 않는다"""
    path = small_db(tmp_path / "school" / "test.db")
    old = [fake_backup(path.parent / "backups", now_kst() - timedelta(days=day)) for day in range(40, 39 - backups.KEEP_LAST_DAYS, -1)]   # 14일 지난 날짜를 '최근 n일치'보다 하나 더 — 솎으면 맨 옛 것이 지워진다
    original = backups._write_file
    monkeypatch.setattr(backups, "_write_file", lambda file, blob: original(file, blob[:-1] + bytes([blob[-1] ^ 1])))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "verify"
    assert sorted(item.name for item in (path.parent / "backups").iterdir()) == [item.name for item in old]   # 새 파일 · 임시 파일 없음, 옛 파일 그대로


def test_backup_while_another_connection_writes(client, tmp_path):
    """다른 연결이 10ms마다 커밋하는 동안에도 일관된 사본 — 풀어서 DB 검사가 ok"""
    path = small_db(tmp_path / "school" / "test.db")
    stop = threading.Event()

    def writer():
        con = sqlite3.connect(path)
        while not stop.is_set():
            con.execute("INSERT INTO audit_logs (action, target_type, created_at) VALUES ('test', 'db', CURRENT_TIMESTAMP)")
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
    assert backups.integrity_problems(memory) == [] and memory.execute("SELECT COUNT(*) FROM audit_logs WHERE action = 'test'").fetchone()[0] > 0
    memory.close()


def test_db_held_by_another_program_gives_up(client, tmp_path, monkeypatch):
    """다른 프로그램이 DB를 쥐고 놓지 않으면 마감 뒤 포기 — '다른 프로그램이 DB를 쓰고 있었습니다', 파일 없음"""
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
    assert caught.value.kind == "busy_db" and "다른 프로그램" in caught.value.message
    assert made_files(path.parent / "backups") == []


def test_new_missing_odd_and_foreign_files(client, tmp_path):
    """0바이트 새 DB는 건너뛴다 · 없는 DB는 만들지 않고 실패 · DB가 아닌 파일은 '읽지 못함' ·
    폴더 이름의 '#' · '%41'도 진짜 파일을 연다(주소 기호로 읽혀 엉뚱한 빈 DB를 만들지 않게)"""
    empty = tmp_path / "empty" / "new.db"
    empty.parent.mkdir()
    empty.touch()
    assert backups.run(empty, "manual") is None and made_files(empty.parent / "backups") == []

    missing = tmp_path / "missing" / "gone.db"
    with pytest.raises(backups.BackupError) as caught:
        backups.run(missing, "manual")
    assert caught.value.kind == "missing_db" and not missing.exists()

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
    assert sorted(item.name for item in tmp_path.iterdir()) == sorted(["C# 공부 %41", "empty", "junk", "plain", "test.db"])   # 엉뚱한 빈 DB · 없는 DB의 폴더가 생기지 않았다


def test_damaged_db_is_not_backed_up_and_older_backups_stay(client, tmp_path, monkeypatch):
    """DB 검사에서 문제가 나오면 백업하지 않고 솎지도 않는다(상한 DB가 좋은 옛 백업을 밀어내지 않게) — 상태는 'db'(DB 문제)"""
    path = small_db(tmp_path / "school" / "test.db")
    old = [fake_backup(path.parent / "backups", now_kst() - timedelta(days=day)) for day in range(40, 39 - backups.KEEP_LAST_DAYS, -1)]   # 14일 지난 날짜를 '최근 n일치'보다 하나 더 — 솎으면 맨 옛 것이 지워진다
    monkeypatch.setattr(backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"])
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "db_check"
    assert made_files(path.parent / "backups") == old and backups.status(path)["attention"] == "db"


def test_not_enough_disk_space(client, tmp_path, monkeypatch):
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "disk" and made_files(path.parent / "backups") == []


def test_backup_folder_rules(tmp_path, monkeypatch):
    """기본은 DB 폴더 아래 backups · BACKUP_DIR 절대 경로 · 상대 경로는 DB 폴더 기준. 테스트는 .env의 BACKUP_DIR을 쓰지 않는다(conftest)"""
    assert BACKUP_DIR == "" and os.environ.get("BACKUP_DIR") == ""
    db_file = tmp_path / "data" / "ieumnote.db"
    assert backups.folder_for(db_file) == tmp_path / "data" / "backups"
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))
    assert backups.folder_for(db_file) == tmp_path / "usb"
    monkeypatch.setattr(backups, "BACKUP_DIR", "mine")
    assert backups.folder_for(db_file) == tmp_path / "data" / "mine"


def test_refusal_rules(monkeypatch):
    """클라우드 동기화 · 네트워크 폴더는 거절, 없는 드라이브는 '드라이브 없음' — 종류만 말한다(경로는 서버 기록에만)"""
    kinds = {"C:\\": 3, "Z:\\": backups.DRIVE_REMOTE, "Q:\\": backups.DRIVE_NO_ROOT_DIR}
    places = backups.Places(sync_roots=[("OneDrive", "C:\\Users\\u\\OneDrive"), ("Dropbox", "D:\\Dropbox"), ("Google Drive", "G:\\")],
                            drive_type=lambda root: kinds.get(root, 3),
                            mounts=[("/", "ext4"), ("/mnt/nas", "cifs"), ("/srv/rclone", "fuse.rclone"), ("/var/lib/ieumnote", "ext4")])
    refused = [("C:\\Users\\u\\OneDrive\\backups", "OneDrive"), ("D:\\Dropbox\\x", "Dropbox"), ("G:\\내 드라이브\\b", "Google Drive"),
               ("C:\\My Drive\\b", "Google Drive"), ("\\\\nas\\share\\b", "네트워크 폴더"), ("\\\\?\\UNC\\nas\\share\\b", "네트워크 폴더"),
               ("Z:\\backups", "네트워크 폴더"), ("/mnt/nas/backups", "네트워크 폴더"), ("/srv/rclone/b", "네트워크 폴더")]
    for path, where in refused:
        assert backups.refused(path, places) == ("refused", where), path
    assert backups.refused("Q:\\backups", places) == ("missing_drive", "")
    for shared in ("E:\\Shared drives\\상담실\\backups", "E:\\공유 드라이브\\상담실", "E:\\다른 컴퓨터\\노트북"):   # Google Drive 공유 드라이브 · 컴퓨터
        assert backups.refused(shared, places) == ("refused", "Google Drive"), shared
    monkeypatch.setenv("USERNAME", "counselor")
    assert backups._mount_root("G") == "G:\\" and backups._mount_root(" G: ") == "G:\\"
    assert backups._mount_root("C:\\Users\\%USERNAME%\\GoogleDrive") == "C:\\Users\\counselor\\GoogleDrive"
    for path in ("C:\\Users\\u\\Documents\\backups", "C:\\Users\\u\\OneDriveOld\\b", "/var/lib/ieumnote/backups", "E:\\usb"):
        assert backups.refused(path, places) is None, path
    if os.name == "nt":
        assert backups.refused("c:\\users\\U\\onedrive\\b", places) == ("refused", "OneDrive")   # 윈도는 대소문자를 가리지 않는다
    error = backups.BackupError("refused", "OneDrive")
    assert error.message == "백업 폴더가 OneDrive 안이라 쓰지 않았습니다. 이음노트 담당자에게 알려 주세요."


def test_refusal_reaches_the_default_folder_and_links(client, tmp_path, monkeypatch):
    """DB가 OneDrive 안이면 기본 폴더(DB 옆)도 거절 · 백업 폴더가 OneDrive 안을 가리키는 링크(정션)여도 풀어서 거절 — 파일 없음"""
    onedrive = tmp_path / "od"
    path = small_db(onedrive / "school" / "test.db")
    monkeypatch.setenv("OneDrive", str(onedrive))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "refused" and "OneDrive" in caught.value.message and str(tmp_path) not in caught.value.message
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
    assert caught.value.kind == "refused" and made_files(target) == []


def test_pruning_by_day(tmp_path):
    """지난 날짜는 그날 첫 백업과 마지막 백업, 오늘은 첫 백업 + 10개, 14일이 지난 날짜는 지운다 — 오늘까지의 최근 7일치(백업한 날짜)는 남긴다.
    '지금 백업'을 여러 번 눌러도 그날 아침 백업(= 전날 끝)이 밀리지 않는다. 명령으로 만든 백업(이행 전)은 나이만 보고, 복구 전 백업은 지우지 않는다(F5-2c)"""
    now = datetime(2026, 10, 29, 12, 0, 0)
    busy = tmp_path / "busy"
    autos = [fake_backup(busy, datetime(2026, 10, 29, 9) - timedelta(days=day)) for day in range(14)]
    manuals = [fake_backup(busy, datetime(2026, 10, 29, 10, 0, second), made_by="manual") for second in range(50)]   # 시연 날 손님들이 50번
    pre_restore = fake_backup(busy, datetime(2026, 10, 27, 15), kind="복구전")
    backups.prune(busy, "test", now)
    left = {item.name for item in busy.iterdir()}
    assert {item.name for item in autos} <= left and pre_restore.name in left   # 오늘 아침 것 · 지난 13일치 · 복구 전 그대로
    assert {item.name for item in manuals[-10:]} <= left and len(left) == 14 + 10 + 1

    one_day = tmp_path / "one_day"   # 지난 날짜: 아침 자동 · 낮 수동 · 이행 전 명령 · 저녁 수동 → 아침 · 저녁 · 명령이 남는다
    morning = fake_backup(one_day, datetime(2026, 10, 28, 8, 30))
    fake_backup(one_day, datetime(2026, 10, 28, 12), made_by="manual")
    migration = fake_backup(one_day, datetime(2026, 10, 28, 13), made_by="command")
    evening = fake_backup(one_day, datetime(2026, 10, 28, 16), made_by="manual")
    backups.prune(one_day, "test", now)
    assert {item.name for item in one_day.iterdir()} == {morning.name, migration.name, evening.name}

    holiday = tmp_path / "holiday"   # 6주 꺼 둔 뒤 개학 날
    before = [fake_backup(holiday, datetime(2026, 9, day, 9)) for day in (4, 5, 8, 9, 10, 11, 12)]   # 방학 전 마지막 7일(주말 빼고)
    today = [fake_backup(holiday, datetime(2026, 10, 29, hour)) for hour in (8, 10, 11)]
    ahead = fake_backup(holiday, datetime(2026, 11, 28, 9))   # 시계가 앞서 있던 때의 파일 — '최근 7일치' 자리를 차지하지 않는다
    backups.prune(holiday, "test", now)
    assert {item.name for item in holiday.iterdir()} == {item.name for item in before[1:] + today + [ahead]}   # 최근 7일치(날짜) — 오늘 + 9/5 ~ 9/12는 남는다

    other = tmp_path / "other"
    kept = [fake_backup(other, datetime(2026, 9, 1, 9), mine=False),                  # 다른 키 — 지우지 않는다
            fake_backup(other, datetime(2026, 9, 1, 9), db="bulk"),                    # 다른 DB 이름
            fake_backup(other, datetime(2026, 9, 1, 9), suffix=" (복사본)"),            # 이름 형식이 다른 파일
            fake_backup(other, datetime(2026, 9, 1, 9), kind="복구전", mine=False)]
    recent = [fake_backup(other, datetime(2026, 10, day, 9)) for day in range(30 - backups.KEEP_LAST_DAYS, 30)]   # 이 키의 최근 n일치 — 다른 키 파일이 '최근 n일치' 덕에 남는 게 아니게
    old_pre = fake_backup(other, datetime(2026, 9, 1, 9), kind="복구전")               # 오래된 복구 전 백업 — 지우지 않는다(복구로 사라진 기록의 하나뿐인 사본)
    old_command = fake_backup(other, datetime(2026, 10, 2, 9), made_by="command")     # 14일 지난 이행 전 백업 — 지운다
    old_temp, fresh_temp = other / ".이음노트-백업-test-20261029-090000.inbak.123.tmp", other / ".이음노트-백업-test-20261029-100000.inbak.456.tmp"
    old_temp.write_bytes(b"x")
    fresh_temp.write_bytes(b"x")
    os.utime(old_temp, (time.time() - 7200, time.time() - 7200))
    backups.prune(other, "test", now)
    assert {item.name for item in other.iterdir()} == {item.name for item in kept + recent + [old_pre]} | {fresh_temp.name}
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
    """상태: 없음 · 성공 · 성공 뒤 실패(확인 필요) · 다시 성공하면 지움(다른 곳에서 성공해도 — 같은 초면 남김) · 오래됨(2일) · 진행 중이면 오래됨이 아님 · DB 검사 문제는 'db'"""
    path = small_db(tmp_path / "school" / "test.db")
    assert backups.status(path) == {"last_at": None, "running": False, "failed_at": None, "failure": None, "attention": None}
    backups.run(path, "manual")
    first = backups.status(path)
    assert first["last_at"] is not None and first["attention"] is None and first["failure"] is None
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 0)
    time.sleep(1.1)   # 파일 이름은 초까지 — 실패 시각이 마지막 백업보다 뒤가 되게
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    with pytest.raises(backups.BackupError):
        backups.run(path, "manual")
    holder.execute("ROLLBACK")
    holder.close()
    failed = backups.status(path)
    assert failed["attention"] == "backup" and failed["failure"].startswith("다른 프로그램") and failed["last_at"] == first["last_at"]
    same_second = fake_backup(path.parent / "backups", failed["failed_at"])   # 같은 초에 다른 곳에서 만든 백업 — 어느 쪽이 먼저인지 몰라 실패를 남긴다
    assert backups.status(path)["failure"] is not None
    same_second.unlink()
    elsewhere = fake_backup(path.parent / "backups", failed["failed_at"] + timedelta(seconds=1))   # 실패 뒤에 명령 · 다른 프로세스가 성공 — 지난 일
    assert backups.status(path)["failure"] is None and backups.status(path)["attention"] is None
    elsewhere.unlink()
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 30)
    time.sleep(1.1)
    backups.run(path, "manual")
    assert backups.status(path)["attention"] is None and backups.status(path)["failure"] is None

    stale = tmp_path / "stale" / "test.db"
    stale.parent.mkdir()
    fake_backup(stale.parent / "backups", now_kst() - timedelta(days=3))
    assert backups.status(stale)["attention"] == "backup"
    backups.mark_pending(stale)   # 서버가 막 켜져 첫 시도가 끝나기 전 — 오래됨으로 보지 않는다
    assert backups.status(stale)["attention"] is None and backups.status(stale)["running"] is True


def test_two_backups_in_the_same_second_keep_both(client, tmp_path, monkeypatch):
    """같은 초에 두 번(자동과 '지금 백업'이 겹칠 때) — 덮어쓰지 않고 -2를 붙인다. 둘 다 풀린다"""
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2026, 10, 29, 9, 2, 13))
    first, second = backups.run(path, "auto"), backups.run(path, "manual")
    assert [first.name, second.name] == ["이음노트-백업-test-20261029-090213.inbak", "이음노트-백업-test-20261029-090213-2.inbak"]
    assert [backup_format.open_sealed(item.read_bytes())[0]["kind"] for item in (first, second)] == ["auto", "manual"]
    assert backups.newest(path.parent / "backups", "test").path == second   # 같은 초면 -2가 더 새것


def test_today_is_the_korean_date_of_the_app_clock(client, tmp_path, monkeypatch):
    """'오늘 백업이 있나'는 앱의 한국 시계(now_kst)로 본다 — 서버 시계(UTC)로 보면 아침 9시 전엔 어제가 된다"""
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 2, 7, 0, 0))
    backups.run(path, "manual")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 2, 8, 0, 0))
    backups.daily_once(path)
    assert len(made_files(path.parent / "backups")) == 1   # 오늘 것이 있다
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 3, 8, 0, 0))
    backups.daily_once(path)
    assert len(made_files(path.parent / "backups")) == 2   # 다음 날 아침엔 새로


def test_short_lock_on_windows_and_write_errors(client, tmp_path, monkeypatch):
    """백신 · 색인이 막 쓴 파일을 잠깐 잡아도 기다렸다 다시 이름을 붙인다(윈도) · 쓰다가 난 오류는 '쓸 수 없음' 한 줄로 — 임시 파일은 남지 않는다"""
    path = small_db(tmp_path / "school" / "test.db")
    real_rename, attempts = os.rename, []

    def held_twice(source, target):
        attempts.append(target)
        if len(attempts) <= 2:
            raise PermissionError(13, "다른 프로그램이 파일을 잡고 있음")
        real_rename(source, target)

    monkeypatch.setattr(backups.os, "rename", held_twice)
    assert backups.run(path, "manual") is not None and len(attempts) == (3 if os.name == "nt" else 0)
    monkeypatch.setattr(backups.os, "rename", real_rename)

    def half_written(file, blob):
        file.write_bytes(blob[:10])
        raise OSError(28, "디스크가 가득 참")

    monkeypatch.setattr(backups, "_write_file", half_written)
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")
    assert caught.value.kind == "write" and list((path.parent / "backups").glob(".*.tmp")) == []


def test_future_dated_backup_does_not_hide_problems(client, tmp_path, monkeypatch):
    """시계가 앞서 있던 때 만든 백업(이름이 미래)은 '가장 새 백업'으로 믿지 않는다 — 실패를 가리거나 '오래됨'을 막지 않는다"""
    path = small_db(tmp_path / "school" / "test.db")
    fake_backup(path.parent / "backups", now_kst() - timedelta(days=3))
    fake_backup(path.parent / "backups", now_kst() + timedelta(days=30))
    assert backups.status(path)["attention"] == "backup" and backups.status(path)["last_at"] < now_kst()
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000))
    with pytest.raises(backups.BackupError):
        backups.run(path, "manual")
    assert backups.status(path)["failure"] == backups.MESSAGES["disk"]


def test_usb_backup_folder(client, tmp_path, monkeypatch):
    """BACKUP_DIR로 정한 폴더(USB)는 미리 만들어 둔 것만 — 없으면 만들지 않고 'USB를 뺐을 수 있습니다'(다른 USB가 같은 글자로 꽂혀도 거기에 흘리지 않는다).
    상태는 지금 다시 본다: 뺀 직후에도 알리고, 다시 꽂으면 바로 지운다. 여유 200MB는 DB와 같은 디스크일 때만"""
    path = small_db(tmp_path / "school" / "test.db")
    usb = tmp_path / "usb" / "이음노트백업"
    monkeypatch.setattr(backups, "BACKUP_DIR", str(usb))
    shown = backups.status(path)
    assert shown["attention"] == "backup" and shown["failure"] == backups.MESSAGES["missing_drive"]   # 꽂지 않은 채 켰다
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "auto")
    assert caught.value.kind == "missing_drive" and not usb.exists()
    usb.mkdir(parents=True)   # 꽂았다 — 저장된 'USB 없음'은 지금 다시 본 것으로 갈음
    assert backups.status(path)["failure"] is None and backups.status(path)["attention"] is None
    monkeypatch.setattr(backups, "_same_volume", lambda _folder, _db_file: False)
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 150 * 2**20, 150 * 2**20))
    made = backups.run(path, "manual")   # USB에 150MB — DB 디스크가 아니라 여유를 걸지 않는다
    assert made.parent == usb and backups.status(path)["attention"] is None
    shutil.rmtree(usb)   # 뺐다 — 다음 시각을 기다리지 않고 바로 알린다
    shown = backups.status(path)
    assert shown["attention"] == "backup" and shown["last_at"] is None and shown["failure"] == backups.MESSAGES["missing_drive"]
    usb.mkdir(parents=True)
    monkeypatch.setattr(backups, "_same_volume", lambda _folder, _db_file: True)
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "manual")   # DB와 같은 디스크에 150MB면 모자란다(여유 200MB)
    assert caught.value.kind == "disk"


def test_db_problems_come_before_folder_problems(client, tmp_path, monkeypatch):
    """DB 검사가 폴더 검사보다 먼저 — USB를 뺀 날에도 상한 DB는 'db'(바로 알려 주세요). 잘린 DB도 읽기 오류가 아니라 DB 검사 문제"""
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))   # USB를 꽂지 않았다
    real_check = backups.integrity_problems
    monkeypatch.setattr(backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"])
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "auto")
    assert caught.value.kind == "db_check" and backups.status(path)["attention"] == "db"
    monkeypatch.setattr(backups, "integrity_problems", real_check)
    monkeypatch.setattr(backups, "BACKUP_DIR", "")
    cut = small_db(tmp_path / "cut" / "test.db")
    with closing(sqlite3.connect(cut)) as con, con:
        con.executemany("INSERT INTO audit_logs (action, target_type, detail, created_at) VALUES ('view_case', 'case', ?, CURRENT_TIMESTAMP)", [("x" * 150,)] * 300)
    data = cut.read_bytes()
    cut.write_bytes(data[: len(data) // 2])   # 반만 남은 DB(복사가 끊긴 파일)
    with pytest.raises(backups.BackupError) as caught:
        backups.run(cut, "manual")
    assert caught.value.kind == "db_check"


def test_disk_read_error_is_not_called_busy(client, tmp_path, monkeypatch):
    """복사하다 난 디스크 읽기 오류는 '다른 프로그램이 쓰는 중 — 잠시 뒤 다시'가 아니라 'DB를 읽지 못했습니다(담당자에게)'"""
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
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))   # USB도 빠져 있다 — DB 쪽 문제가 먼저 보인다
    assert backups.status(path)["failure"] == backups.MESSAGES["unreadable"]


def test_empty_migration_table_and_wal_mode_still_back_up(client, tmp_path):
    """이행 표가 비어 있어도(이행 실수) 단계 없음으로 백업 · WAL 모드 DB(다른 도구가 바꿔 둔 경우)도 백업은 열리는 파일"""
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
    """예상하지 못한 오류도 '지금 백업'은 503 한 줄(500이 아니라) · 상태에 남는다 — 원인은 서버 기록에만"""
    headers = login_as("test@school.kr")
    monkeypatch.setattr(backups, "snapshot", lambda _db_file: 1 / 0)
    pressed = client.post("/api/backup", headers=headers)
    assert pressed.status_code == 503 and pressed.json()["detail"] == backups.MESSAGES["unexpected"]
    shown = client.get("/api/backup", headers=headers).json()
    assert shown["attention"] == "backup" and shown["failure"] == backups.MESSAGES["unexpected"]


def test_unlistable_folder_does_not_break_status(client, tmp_path, monkeypatch):
    """폴더 목록을 볼 권한이 없으면 상태는 '확인 필요' 한 줄(500이 아니라) — 쓰기는 되고 솎기만 건너뛴다.
    '백업이 없다'로 읽어 매시간 새 백업을 만들지 않는다"""
    path = small_db(tmp_path / "school" / "test.db")
    backups.run(path, "manual")

    def denied(_self):
        raise PermissionError(13, "거부")

    monkeypatch.setattr(Path, "iterdir", denied)
    shown = backups.status(path)
    assert shown["attention"] == "backup" and shown["failure"] == backups.MESSAGES["folder"] and shown["last_at"] is None
    assert backups.run(path, "manual") is not None
    made = len(made_files(path.parent / "backups"))
    for _hour in range(3):
        backups.daily_once(path)
    assert len(made_files(path.parent / "backups")) == made


def test_quoted_backup_dir_stops_with_a_hint(client):
    """.env에 큰따옴표로 적은 윈도 경로(\\b가 다른 글자로 바뀜)는 서버가 뜨기 전에 멈춘다 — 따옴표를 빼라고"""
    env = {**os.environ, "BACKUP_DIR": "E:\x08ackups", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-c", "import app.core.config"], cwd=BACKEND, env=env, capture_output=True)
    assert done.returncode != 0 and "따옴표" in done.stderr.decode("utf-8")


def test_api_status_and_back_up_now(client, login_as, tmp_path):
    """주소: 로그인 없으면 401 · 상태엔 경로 · 파일 이름이 없고 접속기록을 남기지 않는다 · 지금 백업은 테스트 DB 옆에 파일 하나와 접속기록 한 줄(누른 상담사).
    저장소의 backend/backups는 그대로"""
    repo_backups = BACKEND / "backups"
    before = sorted(repo_backups.iterdir()) if repo_backups.is_dir() else None
    assert client.get("/api/backup").status_code == 401
    headers = login_as("test@school.kr")
    status_line = client.get("/api/backup", headers=headers)
    assert status_line.status_code == 200 and status_line.json() == {"last_at": None, "running": False, "failed_at": None, "failure": None, "attention": None}
    path = tmp_path / "test.db"
    assert raw(path, "SELECT COUNT(*) FROM audit_logs WHERE target_type = 'db'") == [(0,)]

    made = client.post("/api/backup", headers=headers)
    assert made.status_code == 200 and made.json()["last_at"] is not None and made.json()["attention"] is None
    assert str(tmp_path) not in made.text and ".inbak" not in made.text
    files = made_files(tmp_path / "backups")
    assert len(files) == 1 and files[0].name.startswith("이음노트-백업-test-")
    me = raw(path, "SELECT id FROM counselors WHERE email = 'test@school.kr'")[0][0]
    assert raw(path, "SELECT counselor_id, target_type, detail FROM audit_logs WHERE action = 'backup'") == [(me, "db", f"수동, {files[0].name}")]
    assert (sorted(repo_backups.iterdir()) if repo_backups.is_dir() else None) == before


def test_header_polling_carries_the_backup_mark(client, login_as, tmp_path, monkeypatch):
    """헤더의 20초 폴링(/api/alerts/pending)이 백업 표시를 함께 받는다(F5-2b, 결정 46): 평소 없음 · 백업 문제면 backup · DB 이상이면 db.
    백업 상태를 못 읽으면 '확인 필요'(backup)로 — 표시가 사라지지 않게. 느린 폴더도 폴링을 0.5초 넘게 붙잡지 않는다"""
    headers = login_as("test@school.kr")
    monkeypatch.setattr(backups, "ATTENTION_FRESH", 0)   # 폴링마다 새로 본다(테스트)
    poll = lambda: client.get("/api/alerts/pending", headers=headers).json()["backup_attention"]
    assert poll() is None
    monkeypatch.setattr(backups, "BACKUP_DIR", str(tmp_path / "usb"))   # USB를 꽂지 않았다
    assert poll() == "backup"
    monkeypatch.setattr(backups, "BACKUP_DIR", "")
    monkeypatch.setattr(backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"])
    assert client.post("/api/backup", headers=headers).status_code == 503
    assert poll() == "db"
    monkeypatch.setattr(backups, "status", lambda _db_file: 1 / 0)
    response = client.get("/api/alerts/pending", headers=headers)
    assert response.status_code == 200 and response.json()["backup_attention"] == "backup"

    def slow_status(db_file):   # 응답이 느린 USB
        time.sleep(3)
        return {"attention": None}

    monkeypatch.setattr(backups, "status", slow_status)
    started = time.monotonic()
    response = client.get("/api/alerts/pending", headers=headers)
    assert response.status_code == 200 and time.monotonic() - started < 2 and response.json()["unacked"] == 0   # 위기 알림 수는 기다리지 않고


def test_unresolvable_folder_path_is_a_folder_problem(client, tmp_path, monkeypatch):
    """경로를 풀다 난 오류(상한 USB 등 — 파이썬이 그대로 올리는 오류 번호)는 상태 오류(500)가 아니라 '백업 폴더를 열어 볼 수 없습니다', 표시는 '확인 필요'"""
    path = small_db(tmp_path / "school" / "test.db")

    def broken(_path, *args, **kwargs):
        raise OSError(22, "인식할 수 없는 볼륨")

    monkeypatch.setattr(backups.os.path, "realpath", broken)
    shown = backups.status(path)
    assert shown["attention"] == "backup" and shown["failure"] == backups.MESSAGES["folder"]


def test_mark_right_after_a_failure_does_not_wait_for_a_slow_folder(client, login_as, monkeypatch):
    """실패가 남은 바로 뒤엔 헤더 표시가 '확인 필요' — 폴더를 다시 보는 일이 느려도(느린 USB) 그사이 점이 사라지지 않는다"""
    headers = login_as("test@school.kr")
    poll = lambda: client.get("/api/alerts/pending", headers=headers).json()["backup_attention"]
    assert poll() is None
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _folder: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000))
    assert client.post("/api/backup", headers=headers).status_code == 503

    def slow_status(db_file):
        time.sleep(3)
        return {"attention": None}

    monkeypatch.setattr(backups, "status", slow_status)
    started = time.monotonic()
    assert poll() == "backup" and time.monotonic() - started < 2


def test_restart_keeps_the_db_problem_line(client, tmp_path, monkeypatch):
    """서버를 다시 켜도 'DB 이상'이 고치지도 않고 사라지지 않는다 — 오늘 백업이 이미 있어도 켤 때 한 번은 DB를 검사한다(파일은 쓰지 않는다)"""
    path = small_db(tmp_path / "school" / "test.db")
    backups.run(path, "auto")   # 아침 백업
    monkeypatch.setattr(backups, "integrity_problems", lambda _connection: ["row 3 missing from index uq_students_seat"])
    with pytest.raises(backups.BackupError):
        backups.run(path, "manual")   # 저녁 '지금 백업'에서 DB 이상
    assert backups.status(path)["attention"] == "db"
    backups._state.pop(str(path), None)   # PC를 다시 켰다
    backups.mark_pending(path)
    backups.daily_once(path)
    assert backups.status(path)["attention"] == "db" and len(made_files(path.parent / "backups")) == 1


def test_api_busy_and_refused_folder(client, login_as, tmp_path, monkeypatch):
    """백업 중이면 409 · 거절 폴더면 503 — 한국어 한 줄, 경로 없음"""
    headers = login_as("test@school.kr")
    with backups._lock:
        busy = client.post("/api/backup", headers=headers)
    assert busy.status_code == 409 and busy.json()["detail"] == "백업 중입니다. 잠시 뒤 다시 눌러 주세요."
    monkeypatch.setattr(backups, "BACKUP_DIR", "\\\\nas\\share\\ieumnote")
    refused = client.post("/api/backup", headers=headers)
    assert refused.status_code == 503 and refused.json()["detail"] == "백업 폴더가 네트워크 폴더 안이라 쓰지 않았습니다. 이음노트 담당자에게 알려 주세요."
    assert client.get("/api/backup", headers=headers).json()["attention"] == "backup"


def wait_until(condition, seconds: float = 15) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_daily_backup_when_the_server_starts(client, tmp_path, monkeypatch):
    """서버가 켜지면(lifespan) 뒤에서 오늘 백업 하나 · 접속기록 '자동'이 그 DB에. 같은 날 다시 켜면 새로 만들지 않는다.
    백업이 예상하지 못한 오류를 내도 서버는 그대로 응답한다(상태에 실패)"""
    path = tmp_path / "test.db"
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    with engine.connect() as connection:
        db_file = backups.database_file(connection)
    with TestClient(main.app):
        assert wait_until(lambda: made_files(tmp_path / "backups") and not backups.status(db_file)["running"])
    assert len(made_files(tmp_path / "backups")) == 1
    assert [row[0].split(", ")[0] for row in raw(path, "SELECT detail FROM audit_logs WHERE action = 'backup'")] == ["자동"]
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
    """시작 검사에서 멈춘 DB(이행 전 평문)는 백업 작업을 걸지 않는다 — 서버가 서지 않으니 백업 파일도 없다"""
    path = tmp_path / "before.db"
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)")
    monkeypatch.setattr(main, "engine", engine)
    with pytest.raises(RuntimeError, match="이행 전"):
        with TestClient(main.app):
            pass
    time.sleep(0.5)
    assert not (tmp_path / "backups").exists()
    lock = server_lock.hold(path)   # 시작 검사에서 멈춰도 서버 잠금은 놓는다(F5-2c)
    assert lock is not None
    server_lock.release(lock)
    engine.dispose()


def test_second_server_on_the_same_db_does_not_start(tmp_path, monkeypatch):
    """같은 DB로 서버를 둘 켜면 두 번째는 서지 않는다(F5-2c 서버 잠금) — 복구 명령이 잠금을 쥔 동안도 같다. 첫 서버가 꺼지면 다시 선다"""
    path = small_db(tmp_path / "test.db")
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "SERVER_WAIT", 0.3)
    with TestClient(main.app):
        with pytest.raises(RuntimeError, match=rf"이 DB로 켜진 서버가 이미 있거나 복구 중입니다\(서버 PID {os.getpid()}, "):   # 쥔 쪽을 말한다
            with TestClient(main.app):
                pass
    lock = server_lock.hold(path)   # 복구 중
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
    """복구가 잠금을 쥔 동안 켠 서버는 DB 파일을 열지도 만들지도 않고 '복구 중'으로 선다 — 시작 검사(이행 전 DB)보다 잠금이 먼저"""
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
        before = tmp_path / "before.db"   # 이행 전 DB여도 '이행 전'이 아니라 '복구 중'
        plain = make_engine(f"sqlite:///{before}")
        Base.metadata.create_all(plain)
        raw(before, "INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)")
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
    """리눅스에서 root로는 서지 않는다(명령과 같은 규칙) — root 소유 잠금 파일 · 백업이 생기기 전에, 잠금 파일도 만들지 않는다"""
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
    """--reload가 일하는 프로세스를 바꿀 때처럼 잠금이 곧 풀리면 기다렸다 선다(SERVER_WAIT)"""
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
    """리눅스 쪽(fcntl.flock): 기다리지 않는 배타 잠금(LOCK_EX | LOCK_NB), 쥔 곳이 있으면(BlockingIOError) Held — 윈도 테스트에서도 그 갈래를 돌린다"""
    calls = []

    def flock(fd, flags):
        calls.append(flags)
        if len(calls) > 1:
            raise BlockingIOError

    monkeypatch.setitem(sys.modules, "fcntl", types.SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=flock))
    monkeypatch.setattr(server_lock, "os", types.SimpleNamespace(**{**{name: getattr(os, name) for name in dir(os) if not name.startswith("__")}, "name": "posix"}))
    first = server_lock.hold(tmp_path / "x.db")
    with pytest.raises(server_lock.Held):
        server_lock.hold(tmp_path / "x.db")
    server_lock.release(first)
    assert calls == [2 | 4, 2 | 4]


def test_server_starts_without_a_lock_file_it_cannot_make(tmp_path, monkeypatch, caplog):
    """잠금 파일을 만들 수 없는 폴더(권한)면 경고 한 줄 뒤 선다 — 잠금이 없다고 앱을 못 쓰게 하지는 않는다"""
    path = small_db(tmp_path / "test.db")
    engine = make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "hold", lambda *_args, **_kwargs: None)
    with TestClient(main.app) as live:
        assert live.get("/api/health").status_code == 200
    assert "서버 잠금 파일을 열지 못했습니다" in caplog.text and str(server_lock.lock_file(path)) in caplog.text
    engine.dispose()


def test_wrong_key_db_is_not_sealed_and_plain_db_is(client, tmp_path):
    """암호문이 있는데 이 키로 하나도 안 풀리면 백업하지 않는다(그 키로 봉한 백업은 맞는 키로 열리지 않는다) · 평문 DB(옛 이행 단계)는 백업한다"""
    path = small_db(tmp_path / "wrong" / "test.db")
    with sqlite3.connect(path) as con:
        con.execute("UPDATE students SET concern_group = ?", (other_key_token(b'"general"', "students.concern_group"),))
        con.execute("UPDATE cases SET risk_level = ?", (other_key_token(b'"watch"', "cases.risk_level"),))
    with pytest.raises(backups.BackupError) as caught:
        backups.run(path, "command")
    assert caught.value.kind == "key" and made_files(path.parent / "backups") == []

    plain = small_db(tmp_path / "plain" / "test.db")
    with sqlite3.connect(plain) as con:
        con.execute("UPDATE students SET concern_group = 'priority'")
        con.execute("UPDATE cases SET risk_level = 'watch'")
    assert backups.run(plain, "command") is not None


def test_weekly_check_opens_the_newest_backup(client, tmp_path):
    """일주일에 한 번 가장 새 백업을 디스크에서 다시 읽어 풀어 본다 — 접속기록 check_backup이 근거. 깨진 백업이면 실패 줄과 '확인 필요'"""
    path = small_db(tmp_path / "school" / "test.db")
    made = backups.run(path, "manual")
    assert backups.check_if_due(path) == "이상 없음"
    assert raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup'") == [(f"자동, {made.name}, 이상 없음",)]
    assert backups.check_if_due(path) is None   # 일주일 안엔 다시 하지 않는다
    with sqlite3.connect(path) as con:   # 지난 풀어 보기를 8일 전으로 — 다시 본다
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
    """풀어 보기는 어제 이전 날짜의 백업을 고른다(오늘 것은 쓰자마자 풀어 봤다). 실패는 그 뒤 백업이 성공해도 남고 하루 뒤 다시 본다(일주일을 기다리지 않는다).
    시계가 앞서 있던 때의 풀어 보기 기록은 보지 않는다"""
    path = small_db(tmp_path / "school" / "test.db")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 2, 8, 0))
    yesterday = backups.run(path, "auto")
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 3, 8, 0))
    backups.daily_once(path)   # 오늘 백업 + 첫 풀어 보기
    rows = raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup'")
    assert len(rows) == 1 and yesterday.name in rows[0][0]
    blob = yesterday.read_bytes()
    yesterday.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("DELETE FROM audit_logs WHERE action = 'check_backup'")
    assert "손상" in backups.check_if_due(path)
    backups.run(path, "manual")   # 오늘 백업은 잘 된다 — 그래도 풀어 보기 실패는 남는다
    assert backups.status(path)["attention"] == "backup" and backups.status(path)["failure"] == backups.MESSAGES["check"]
    backups._state.pop(str(path), None)   # 서버를 다시 켰다 — 실패 표시는 접속기록에서 되살린다
    backups.mark_pending(path)
    assert backups.status(path)["failure"] == backups.MESSAGES["check"]
    assert backups.check_if_due(path) is None   # 같은 날엔 다시 하지 않는다
    monkeypatch.setattr(backups, "now_kst", lambda: datetime(2027, 3, 4, 8, 0))   # 다음 날 — 어제(3/3) 백업이 더 새것이어도
    with closing(sqlite3.connect(path)) as con, con:   # 실패한 풀어 보기에서 하루가 지났다 — 더 새 파일이 아니라 상한 그 파일을 다시 본다
        con.execute("UPDATE audit_logs SET created_at = datetime('now', '-1 day', '-1 minute') WHERE action = 'check_backup'")
    assert "손상" in backups.check_if_due(path)
    assert yesterday.name in raw(path, "SELECT detail FROM audit_logs WHERE action = 'check_backup' ORDER BY id DESC LIMIT 1")[0][0]
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("UPDATE audit_logs SET created_at = datetime('now', '-1 day', '-1 minute') WHERE action = 'check_backup'")
    yesterday.unlink()   # 담당자가 상한 파일을 치웠다 — 어제 이전 날짜엔 없으니 오늘 것을 본다
    assert backups.check_if_due(path) == "이상 없음" and backups.status(path)["attention"] is None
    with closing(sqlite3.connect(path)) as con, con:   # 지난 풀어 보기는 8일 전 + 시계가 앞서 있던 때의 기록(30일 뒤)
        con.execute("UPDATE audit_logs SET created_at = datetime('now', '-8 days') WHERE action = 'check_backup'")
        con.execute("INSERT INTO audit_logs (action, target_type, detail, created_at) VALUES ('check_backup', 'db', '자동 · x · 이상 없음', datetime('now', '+30 days'))")
    assert backups.check_if_due(path) == "이상 없음"


def test_backup_command(client, tmp_path):
    """python -m app.backup — 0으로 끝나고 대상 DB · 만든 파일을 찍는다(결과를 파일로 돌린 윈도 창처럼 cp949여도). 없는 DB는 만들지 않고 1"""
    path = tmp_path / "test.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path.as_posix()}", "BACKUP_DIR": "", "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp949"}
    done = subprocess.run([sys.executable, "-m", "app.backup"], cwd=BACKEND, env=env, capture_output=True)
    out = done.stdout.decode("cp949")
    assert done.returncode == 0 and "백업했습니다" in out and str(path) in out and b"Error" not in done.stderr
    assert len(made_files(tmp_path / "backups")) == 1
    assert raw(path, "SELECT detail FROM audit_logs WHERE action = 'backup'")[0][0].startswith("명령, ")
    missing = tmp_path / "nope" / "missing.db"
    env["DATABASE_URL"] = f"sqlite:///{missing.as_posix()}"
    done = subprocess.run([sys.executable, "-m", "app.backup"], cwd=BACKEND, env=env, capture_output=True)
    assert done.returncode == 1 and "DB 파일이 없습니다" in done.stdout.decode("cp949") and not missing.exists()


def test_backup_command_refuses_root(monkeypatch, capsys):
    """리눅스 root로는 돌리지 않는다 — 만든 파일이 root 소유가 되면 서비스가 다루지 못한다"""
    monkeypatch.setattr(backup_command, "running_as_root", lambda: True)
    assert backup_command.main() == 1
    assert "root로는 돌리지 않습니다" in capsys.readouterr().out


def test_monthly_report_shows_backup_rows(db):
    """월간 점검: 누구가 빈 backup · check_backup 줄은 '(자동 · 명령)', 풀어 보기 실패는 '눈여겨볼 것'"""
    at = now_kst() - timedelta(hours=9)   # DB 시계는 UTC
    db.add_all([AuditLog(action="backup", target_type="db", detail="자동 · 이음노트-백업-test-20261029-090000.inbak", created_at=at),
                AuditLog(action="check_backup", target_type="db", detail="자동 · 이음노트-백업-test-20261029-090000.inbak · 실패: 손상", created_at=at)])
    db.commit()
    text = audit_report.report(db, f"{now_kst():%Y-%m}")
    assert "(자동, 명령): backup 1, check_backup 1" in text   # 951~952의 옛 형식(' · ') 줄도 새 보고서가 읽는다(F18-e) and "(없는 계정)" not in text
    assert "백업 풀어 보기 실패" in text


def test_gitignore_keeps_backups_out_of_git():
    """백업은 암호문이지만 학생 기록 DB 통째라 GitHub(학교 밖)로 올리지 않는다 — 사용자는 git add -A로 커밋한다"""
    lines = (BACKEND.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {"backend/backups/", "*.inbak", "*.inbak.*.tmp", "*.server-lock", "*.db"} <= set(lines)   # *.db: 복구 임시 파일(<DB 이름>-복구중-<번호>.db)도
