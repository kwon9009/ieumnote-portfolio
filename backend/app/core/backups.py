"""학생 기록 DB 백업 (F5-2a) — 언제 · 어디에 · 어떻게 뜨고 · 얼마나 남기나. 파일 형식은 backup_format.py.

- 뜨기: SQLite 온라인 백업으로 DB 전체를 **메모리에** 복사(쓰는 중에도 일관된 사본) → DB 검사(integrity_check) → 한 번에 암호화 → 파일 하나(.inbak).
  평문은 디스크에 한 번도 쓰지 않는다. 쓴 임시 파일을 다시 읽어 풀어 본 뒤에야 정상 이름을 붙인다.
- 언제: 서버가 켜질 때(오늘 백업이 없으면) · 켜져 있는 동안 한 시간마다 '오늘(한국 날짜) 백업 있나' · '지금 백업' · 명령(python -m app.backup).
  일주일에 한 번(실패했으면 하루 뒤 그 파일을 다시) 어제 이전 날짜의 가장 새 백업을 다시 읽어 풀어 본다(하루 이상 묵은 파일도 열리는가) — 접속기록 check_backup 한 줄이 근거.
- 어디에: DB 파일이 있는 폴더 아래 backups(바꾸려면 .env의 BACKUP_DIR — 그 폴더는 미리 만들어 둔다, 없으면 USB를 뺀 것으로 본다).
  클라우드 동기화(OneDrive · Dropbox · Google Drive 등) · 네트워크 폴더는 거절.
- 남기기: 14일. 지난 날짜는 그날 첫 백업(= 전날 끝)과 마지막 백업, 오늘은 첫 백업 + 10개까지, 최근 7일치(날짜)는 나이와 상관없이 남긴다.
  명령으로 만든 백업(시연 서버 이행 전)은 개수로 솎지 않는다. 다른 키로 만든 백업 · '복구 전' 파일(F5-2c)은 지우지 않는다.
- 실패해도 앱은 멈추지 않는다 — 서버 기록 한 줄 + 상태(관리 창, F5-2b).
같은 디스크의 백업은 DB 손상 · 잘못된 이행 · 잘못 지운 것을 되돌린다. 디스크 고장 · 도난 · PC 교체는 막지 못한다(PC 밖 사본은 F14).
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy.engine import make_url

from . import backup_format, crypto
from .clock import now_kst
from .config import BACKUP_DIR

log = logging.getLogger("uvicorn.error")   # 터미널(시연 서버는 journald)에 찍히는 서버 기록

KEEP_DAYS = 14                # 결정 25 — 14일이 지난 날짜의 백업은 지운다
KEEP_LAST_DAYS = 7            # 단 오늘까지의 최근 7일치(백업한 날짜)는 나이와 상관없이 — 방학 뒤 개학 첫 주(5일)가 지나도 방학 전 백업이 남게
KEEP_TODAY = 10               # 오늘 것은 첫 백업 + 10개까지(지난 날짜는 첫 백업과 마지막 백업) — '지금 백업'을 여러 번 눌러도 그날 아침 백업이 밀리지 않게
CHECK_EVERY = timedelta(days=7)      # 백업을 다시 풀어 보는 간격
CHECK_RETRY = timedelta(days=1)      # 풀어 보기가 실패했으면 하루 뒤 다시 — 통과할 때까지
FUTURE_SLACK = timedelta(minutes=10) # 이름의 시각이 지금보다 이만큼 넘게 앞서면 시계가 틀렸던 때의 파일 — '가장 새 백업'으로 믿지 않는다
ATTENTION_FRESH = 30.0       # 헤더 표시(F5-2b)는 이 초 안에 본 값을 그대로 — 20초 폴링마다 백업 폴더를 다시 읽지 않게
ATTENTION_WAIT = 0.5         # 다시 볼 때 기다리는 한도(초) — 느린 USB가 위기 알림 폴링을 붙잡지 않게(넘으면 뒤에서 마저 본다)
STALE_AFTER = timedelta(days=2)      # 마지막 백업이 이보다 오래되면 '확인 필요'
DEADLINE_SECONDS = 30         # 다른 프로그램이 DB를 쥐고 있을 때 백업을 포기하는 시간
FREE_MARGIN = 200 * 1024 * 1024      # 백업 뒤에도 남겨 둘 디스크 공간 — 백업이 마지막 공간을 써서 일지 저장이 실패하지 않게
TEMP_MAX_AGE = 3600           # 이보다 오래 남은 임시 파일은 죽은 쓰기로 보고 지운다(다른 프로세스가 쓰는 중인 것은 건드리지 않게)
REINDEX_KIND = "pre-reindex-raw"   # --reindex 전 바이트 그대로 봉한 보관 파일(F5-2c) — 잃는 기록이 없으니 KEEP_DAYS가 지나면 지운다
NAME = re.compile(r"^이음노트-(?P<kind>백업|복구전)-(?P<db>.+)-(?P<stamp>\d{8}-\d{6})(?:-(?P<n>\d+))?\.inbak$")
TEMP = re.compile(r"^\.이음노트-.+\.inbak\.\d+\.tmp$")
CARRIED = re.compile(r"^복구 전 기록(?:\([^)]*\))?(?: · |: )")   # text-ok: 복구로 옮겨 붙인 접속기록의 머리(core/restores.MARK) — 풀어 보기 기록을 읽을 때 뗀다. F18-e 전 줄은 ' · ', 지금은 ': '
KIND_LABEL = {"auto": "자동", "manual": "수동", "command": "명령"}

# 상담사가 보는 한 줄(관리 창 · 503) — 까닭과 할 일만, 경로 · 키 · 값 없음. 출력 줄이라 윈도 기본 인코딩(cp949)에 있는 글자만 쓴다
MESSAGES = {
    "missing_db": "DB 파일이 없습니다. 이음노트 담당자에게 알려 주세요.",
    "unreadable": "DB를 읽지 못했습니다. 이음노트 담당자에게 알려 주세요.",
    "busy_db": "다른 프로그램이 DB를 쓰고 있었습니다. 잠시 뒤 다시 눌러 주세요.",
    "db_check": "기록 파일(DB)에 이상이 있습니다. 이음노트 담당자에게 바로 알려 주세요.",   # 헤더 한 줄과 같은 글(F5-2b) — '검사'는 심리검사로 읽혀서 쓰지 않는다
    "key": "DATA_KEY가 이 DB의 키가 아닙니다. 이음노트 담당자에게 알려 주세요.",
    "too_big": "DB가 너무 큽니다(1GB 넘음). 이음노트 담당자에게 알려 주세요.",
    "missing_drive": "백업 폴더가 보이지 않습니다(USB를 뺐을 수 있습니다). USB를 꽂은 뒤 '지금 백업'을 눌러 주세요. 꽂았는데도 그대로면 이음노트 담당자에게 알려 주세요.",
    "refused": "백업 폴더가 {where} 안이라 쓰지 않았습니다. 이음노트 담당자에게 알려 주세요.",
    "disk": "백업할 디스크 공간이 모자랍니다. 이음노트 담당자에게 알려 주세요.",
    "write": "백업 폴더에 쓸 수 없습니다. 이음노트 담당자에게 알려 주세요.",
    "verify": "백업 파일을 다시 열어 보지 못했습니다. 이음노트 담당자에게 알려 주세요.",
    "check": "지난 백업 파일이 열리지 않았습니다. 이음노트 담당자에게 알려 주세요.",
    "unsupported": "이 PC의 SQLite가 백업 기능(serialize)을 지원하지 않습니다. 이음노트 담당자에게 알려 주세요.",
    "unexpected": "백업 중 예상하지 못한 문제가 생겼습니다. 이음노트 담당자에게 알려 주세요.",
    "folder": "백업 폴더를 열어 볼 수 없습니다. 이음노트 담당자에게 알려 주세요.",
}
FOLDER_KINDS = ("missing_drive", "refused", "folder")   # 폴더 문제 — 상태는 저장된 실패가 아니라 지금 다시 본다
DB_KINDS = ("missing_db", "unreadable", "db_check", "key", "too_big", "unsupported")   # DB 쪽 문제 — USB 같은 폴더 문제보다 먼저 보인다


class BackupError(Exception):
    """예상한 백업 실패 — kind(까닭 종류)와 상담사용 한 줄(message)."""

    def __init__(self, kind: str, where: str = ""):
        self.kind = kind
        self.message = MESSAGES[kind].format(where=where)
        super().__init__(self.message)


class Busy(Exception):
    """이 프로세스에서 백업이 이미 도는 중."""


class _Deadline(Exception):
    pass


# ── 대상 DB · 폴더 ────────────────────────────────────────────

def database_file(connection) -> Path | None:
    """이 연결이 실제로 연 DB 파일(PRAGMA database_list) — 실행 폴더와 상관없이. 메모리 DB · SQLite가 아니면 None"""
    if connection.dialect.name != "sqlite":
        return None
    for _seq, name, file in connection.exec_driver_sql("PRAGMA database_list"):
        if name == "main":
            return Path(file) if file else None
    return None


def url_file(url) -> Path | None:
    """DB 주소(글자 또는 엔진의 URL) → DB 파일 — 연결하지 않고(명령 · 서버 잠금이 쓴다, 상대 경로는 실행 폴더 기준 — SQLite와 같다)"""
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite" or not parsed.database or parsed.database == ":memory:":
        return None
    return Path(os.path.abspath(parsed.database))


def folder_for(db_file: Path) -> Path:
    """백업 폴더 — .env의 BACKUP_DIR(상대 경로는 DB 폴더 기준), 비우면 DB 폴더 아래 backups"""
    if not BACKUP_DIR:
        return db_file.parent / "backups"
    chosen = Path(BACKUP_DIR)
    return chosen if chosen.is_absolute() else db_file.parent / chosen


def file_name(db_stem: str, at: datetime) -> str:
    return f"이음노트-백업-{db_stem}-{at:%Y%m%d-%H%M%S}.inbak"


# ── 거절 규칙: 클라우드 동기화 · 네트워크 폴더 ──────────────────

DRIVE_NO_ROOT_DIR, DRIVE_REMOTE = 1, 4   # GetDriveTypeW 값
NETWORK_FS = ("nfs", "cifs", "smb", "fuse.", "davfs", "9p", "afs", "ceph", "glusterfs", "sshfs")
GOOGLE_NAMES = ("google drive", "my drive", "내 드라이브", "shared drives", "공유 드라이브", "other computers", "다른 컴퓨터")
SQLITE_CORRUPT = 11   # sqlite3.SQLITE_CORRUPT(파이썬 3.11+)과 같은 값 — 상한 DB


@dataclass
class Places:
    """판정에 쓰는 이 PC의 사실 — 테스트에서는 꾸며 넣는다"""
    sync_roots: list[tuple[str, str]] = field(default_factory=list)   # (종류, 폴더) — OneDrive · Dropbox · Google Drive
    drive_type: Callable[[str], int] | None = None                     # 윈도: 'C:\\' → 드라이브 종류
    mounts: list[tuple[str, str]] = field(default_factory=list)        # 리눅스: (마운트 지점, 파일 시스템 종류)


def refused(real: str, places: Places) -> tuple[str, str] | None:
    """(까닭 종류, 어디) — 'refused'(클라우드 · 네트워크) · 'missing_drive', 쓸 수 있으면 None. real은 링크를 푼 경로(realpath)"""
    if real.startswith("\\\\"):   # \\서버\공유 · \\?\UNC\…
        return ("refused", "네트워크 폴더")
    lowered = os.path.normcase(real)
    for kind, root in places.sync_roots:
        try:
            root = os.path.normcase(os.path.realpath(root))
        except OSError:   # 풀 수 없는 동기화 폴더 — 적힌 글자 그대로 견준다
            root = os.path.normcase(root)
        if lowered == root or lowered.startswith(root.rstrip("\\/") + os.sep):
            return ("refused", kind)
    if any(part.lower() in GOOGLE_NAMES for part in Path(real).parts):
        return ("refused", "Google Drive")
    drive = os.path.splitdrive(real)[0]
    if places.drive_type and len(drive) == 2 and drive[1] == ":":
        kind = places.drive_type(drive + "\\")
        if kind == DRIVE_REMOTE:
            return ("refused", "네트워크 폴더")
        if kind == DRIVE_NO_ROOT_DIR:
            return ("missing_drive", "")
    longest = max((point for point, _fs in places.mounts if real == point or real.startswith(point.rstrip("/") + "/")), key=len, default=None)
    if longest is not None:
        fs = dict(places.mounts)[longest]
        if fs.startswith(NETWORK_FS):
            return ("refused", "네트워크 폴더")
    return None


def system_places() -> Places:
    """이 PC의 동기화 폴더 · 드라이브 종류 · 마운트 — 백업할 때마다 다시 본다(그 사이 OneDrive를 켰을 수 있다)"""
    places = Places()
    for name in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        if os.environ.get(name):
            places.sync_roots.append(("OneDrive", os.environ[name]))
    if os.name == "nt":
        places.sync_roots += _windows_sync_roots()
        import ctypes
        places.drive_type = lambda root: ctypes.windll.kernel32.GetDriveTypeW(root)
    else:
        places.mounts = _linux_mounts()
    return places


def _windows_sync_roots() -> list[tuple[str, str]]:
    import winreg
    roots = []
    try:   # OneDrive 계정마다의 폴더(환경 변수가 없는 계정도) + 함께 동기화하는 SharePoint · Teams 문서함(Tenants 아래 값 이름이 폴더)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts") as accounts:
            for index in range(winreg.QueryInfoKey(accounts)[0]):
                with winreg.OpenKey(accounts, winreg.EnumKey(accounts, index)) as account:
                    try:
                        roots.append(("OneDrive", winreg.QueryValueEx(account, "UserFolder")[0]))
                    except OSError:
                        pass
                    roots += [("OneDrive", folder) for folder in _registry_folders(account, "Tenants", names=True)]
    except OSError:
        pass
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):   # Google Drive 가상 드라이브 자리(관리자 정책 키 포함)
        for key in (r"Software\Google\DriveFS", r"Software\Policies\Google\DriveFS"):
            try:
                with winreg.OpenKey(hive, key) as drive_fs:
                    mount = winreg.QueryValueEx(drive_fs, "DefaultMountPoint")[0]
            except OSError:
                continue
            if isinstance(mount, str) and mount.strip():
                roots.append(("Google Drive", _mount_root(mount)))
    try:   # 윈도에 등록된 클라우드 동기화 폴더(OneDrive · Dropbox · Box · iCloud 등 — 사용자마다 값 내용이 폴더)
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager") as manager:
            for index in range(winreg.QueryInfoKey(manager)[0]):
                provider = winreg.EnumKey(manager, index)
                label = provider.split("!")[0] if re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]{1,30}", provider.split("!")[0]) else "클라우드 동기화 폴더"
                roots += [(label, folder) for folder in _registry_folders(manager, provider + r"\UserSyncRoots", names=False)]
    except OSError:
        pass
    for base in (os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")):   # Dropbox 폴더(help.dropbox.com 'locate Dropbox folder')
        info = Path(base or "") / "Dropbox" / "info.json"
        try:
            accounts = json.loads(info.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        roots += [("Dropbox", account["path"]) for account in accounts.values() if isinstance(account, dict) and account.get("path")]
    return roots


def _registry_folders(parent, sub: str, names: bool) -> list[str]:
    """레지스트리 sub 아래의 폴더 경로 — names면 그 아래 키들의 값 이름(OneDrive Tenants), 아니면 sub의 값 내용(UserSyncRoots).
    절대 경로 모양(C:\\… · \\\\…)인 글자만 — 모양이 다르면 버린다"""
    import winreg
    found = []
    try:
        with winreg.OpenKey(parent, sub) as key:
            if names:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    with winreg.OpenKey(key, winreg.EnumKey(key, index)) as tenant:
                        found += [winreg.EnumValue(tenant, value)[0] for value in range(winreg.QueryInfoKey(tenant)[1])]
            else:
                found += [winreg.EnumValue(key, value)[1] for value in range(winreg.QueryInfoKey(key)[1])]
    except OSError:
        pass
    return [text for text in found if isinstance(text, str) and re.match(r"^([A-Za-z]:\\|\\\\)", text)]


def _mount_root(mount: str) -> str:
    """Google Drive의 DefaultMountPoint — %USERNAME% 같은 변수를 풀고, 글자 하나('G' · 'G:')는 드라이브 맨 위로"""
    mount = os.path.expandvars(mount.strip())
    if len(mount) == 1 and mount.isalpha():
        mount += ":"
    if len(mount) == 2 and mount[1] == ":":
        mount += "\\"
    return mount


def _linux_mounts() -> list[tuple[str, str]]:
    try:
        lines = Path("/proc/self/mounts").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [(fields[1].replace("\\040", " "), fields[2]) for fields in (line.split() for line in lines) if len(fields) >= 3]


def folder_problem(folder: Path) -> tuple[str, str] | None:
    """지금 이 폴더에 쓰면 안 되거나 쓸 수 없는 까닭(종류, 어디) — 괜찮으면 None.
    먼저 적힌 글자 그대로 보고(네트워크 경로 · 원격 드라이브는 여기서 끝, 경로를 풀다 네트워크를 기다리지 않게),
    그다음 정션 · 링크를 푼 실제 경로로 한 번 더(동기화 폴더 안을 가리키는 링크).
    .env의 BACKUP_DIR로 정한 폴더는 미리 만들어 둬야 한다 — 없으면 USB를 뺀 것으로 본다
    (같은 드라이브 글자로 꽂힌 다른 USB에 폴더를 새로 만들어 백업을 흘리지 않게). 기본 폴더(DB 폴더 아래 backups)만 앱이 만든다"""
    places = system_places()
    found = refused(str(folder), places)
    if found is None:
        try:
            found = refused(os.path.realpath(folder), places)
        except OSError:   # 경로를 풀다 난 오류(상한 USB 등) — 상태가 오류(500)가 아니라 '볼 수 없는 폴더'로
            return ("folder", "")
    if found is None and BACKUP_DIR:
        try:
            exists = folder.is_dir()
        except OSError:
            return ("folder", "")
        if not exists:
            found = ("missing_drive", "")
    return found


def check_folder(folder: Path) -> None:
    """쓰기 전에 — folder_problem이 까닭을 내면 BackupError"""
    found = folder_problem(folder)
    if found:
        raise BackupError(*found)


# ── 뜨기 ─────────────────────────────────────────────────────

def _connect(db_file: Path, timeout: float) -> sqlite3.Connection:
    """있는 DB 파일만 연다 — mode=rw는 없는 파일을 만들지 않고, 남은 저널(쓰다 죽은 쓰기)은 먼저 되감는다.
    주소는 Path.as_uri()로 — 폴더 이름의 '#' · '%'가 주소 기호로 읽혀 엉뚱한 파일을 여는 일이 없게"""
    return sqlite3.connect(db_file.resolve().as_uri() + "?mode=rw", uri=True, timeout=timeout)


def snapshot(db_file: Path) -> tuple[bytes, str | None] | None:
    """DB 전체를 메모리에 일관되게 복사해 (바이트, 이행 단계)로 — 평문을 디스크에 쓰지 않는다. 표가 없는 새 DB(0바이트)는 None"""
    if not db_file.is_file():
        raise BackupError("missing_db")
    if db_file.stat().st_size == 0:
        return None
    try:
        source = _connect(db_file, timeout=2)
    except sqlite3.Error:
        source = None
    if source is None:
        raise BackupError("unreadable")
    memory = sqlite3.connect(":memory:")
    if not hasattr(memory, "serialize"):   # 파이썬이 SQLite 3.36 미만과 묶였을 때 — 시연 서버(우분투 22.04)는 있다
        source.close()
        memory.close()
        raise BackupError("unsupported")
    kind = "unreadable"
    try:
        return _take(source, memory, db_file)
    except sqlite3.DatabaseError as error:   # DB가 아닌 파일 · 상한 파일 · 디스크 읽기 오류
        if ((getattr(error, "sqlite_errorcode", None) or 0) & 0xFF) == SQLITE_CORRUPT:
            kind = "db_check"   # 상한 DB(잘린 파일 등) — 기다려도 낫지 않는다
        log.warning("DB를 읽다 오류, 대상 DB: %s, %s", db_file, getattr(error, "sqlite_errorname", None) or type(error).__name__)
    finally:
        source.close()
        memory.close()
    raise BackupError(kind)


def _take(source: sqlite3.Connection, memory: sqlite3.Connection, db_file: Path) -> tuple[bytes, str | None]:
    """열린 원본 → 메모리 사본 → 검사 → (바이트, 이행 단계)"""
    opened = _opened_file(source)
    if not opened or not os.path.samefile(opened, db_file):
        raise BackupError("unreadable")
    if not _copy(source, memory):
        raise BackupError("busy_db")
    problems = integrity_problems(memory)
    if problems:
        log.warning("DB 검사에서 문제, 대상 DB: %s, %s", db_file, " / ".join(problems[:5]))   # 색인 이름 · 줄 번호만(값 없음)
        raise BackupError("db_check")
    tables = {name for (name,) in memory.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not tables - {"sqlite_sequence"}:
        raise BackupError("unreadable")   # 크기는 있는데 표가 없다 — 엉뚱한 파일
    if _key_mismatch(memory, tables):
        raise BackupError("key")
    row = memory.execute("SELECT version_num FROM alembic_version").fetchone() if "alembic_version" in tables else None
    return _image(memory), (row[0] if row else None)   # 이행 표가 비어 있으면(이행 실수) 단계 없음


def _image(memory: sqlite3.Connection) -> bytes:
    """메모리 DB → 파일 바이트. WAL 모드 DB의 사본이면 파일 머리(18 · 19번째 바이트)를 보통 모드로 돌린다 — 그대로면 열리지 않는다.
    한 번 열어 본다 — 정상 이름이 붙은 백업은 늘 열리는 파일이다"""
    data = memory.serialize()
    if data[18:20] == b"\x02\x02":
        data = data[:18] + b"\x01\x01" + data[20:]
    probe = sqlite3.connect(":memory:")
    try:
        probe.deserialize(data)
        probe.execute("SELECT count(*) FROM sqlite_master").fetchone()
    finally:
        probe.close()
    return data


def integrity_problems(connection: sqlite3.Connection) -> list[str]:
    """PRAGMA integrity_check의 문제 줄(색인 이름 · 줄 번호, 값 없음) — 이상 없으면 빈 목록"""
    rows = [str(row[0]) for row in connection.execute("PRAGMA integrity_check")]
    return [] if rows == ["ok"] else rows


def _opened_file(connection: sqlite3.Connection) -> str | None:
    for _seq, name, file in connection.execute("PRAGMA database_list"):
        if name == "main":
            return file
    return None


def _copy(source: sqlite3.Connection, memory: sqlite3.Connection) -> bool:
    """한 번에(pages=-1) 복사 — 나눠 복사하면 다른 연결이 커밋할 때마다 처음부터 다시 해서 끝나지 않는다. 그동안 쓰기는 잠깐 기다린다.
    다른 프로그램이 DB를 쥐고 있으면 DEADLINE_SECONDS 뒤 포기(파이썬은 잠김 동안 다시 시도하고, 진행 콜백이 예외를 내면 멈춘다).
    다른 SQLite 오류(디스크 읽기 오류 · 상한 DB)는 snapshot이 따로 가른다 — '잠시 뒤 다시'로 덮지 않는다"""
    deadline = time.monotonic() + DEADLINE_SECONDS

    def progress(_status, _remaining, _total):
        if time.monotonic() > deadline:
            raise _Deadline

    try:
        source.backup(memory, pages=-1, progress=progress, sleep=0.25)
    except _Deadline:
        return False
    return True


def _key_mismatch(memory: sqlite3.Connection, tables: set[str]) -> bool:
    """암호문이 있는데 이 키로 하나도 안 풀리면 True — 그 키로 봉한 백업은 맞는 키로 열리지 않는다(시연 서버 update.sh가 서비스를 끄기 전에 멈추게).
    칸은 앞으로도 바뀌지 않을 v1 칸 둘(deploy/data_key.sh가 보는 칸과 같다)"""
    tokens = 0
    for table, column in (("students", "concern_group"), ("cases", "risk_level")):
        if table not in tables:
            continue
        row = memory.execute(f"SELECT {column} FROM {table} WHERE substr({column}, 1, 7) = 'enc:v1:' LIMIT 1").fetchone()
        if row is None:
            continue
        tokens += 1
        try:
            crypto.decrypt(row[0], f"{table}.{column}")
            return False
        except crypto.DecryptError:
            pass
    return tokens > 0


# ── 쓰기 ─────────────────────────────────────────────────────

def write_sealed(folder: Path, name: str, blob: bytes, digest: bytes, db_file: Path | None = None) -> Path:
    """백업 파일 쓰기: 같은 폴더의 임시 파일(암호문만) → 디스크에 확정 → 다시 읽어 풀어 보기 → 덮어쓰지 않고 정상 이름으로.
    어디서 멈춰도 임시 파일은 지운다 — 정상 이름이 붙은 파일은 늘 풀리는 파일이다.
    남겨 둘 여유(FREE_MARGIN)는 백업 폴더가 DB와 같은 디스크일 때만 — DB 디스크를 지키려는 것이라 USB 백업 폴더엔 걸지 않는다"""
    _make_folder(folder)
    margin = FREE_MARGIN if db_file is None or _same_volume(folder, db_file) else 0
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        free = None
    if free is None:
        raise BackupError("write")
    if free < len(blob) + margin:
        raise BackupError("disk")
    temp = folder / f".{name}.{os.getpid()}.tmp"
    try:
        _write_file(temp, blob)
        good = _same_backup(temp, digest)
        placed = _place(temp, folder, name) if good else None
    except OSError:
        good, placed = True, None
    finally:
        _remove(temp)
    if not good:
        raise BackupError("verify")
    if placed is None:
        raise BackupError("write")
    return placed


def _make_folder(folder: Path) -> None:
    try:
        existed = folder.is_dir()   # 권한 없는 폴더면 is_dir도 오류(파이썬 3.12)
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        existed = None
    if existed is None:
        raise BackupError("write")
    if not existed and os.name != "nt":
        os.chmod(folder, 0o700)   # 서비스 계정만(시연 서버 UMask 0077과 같다) — 명령(runuser)은 root 셸의 umask를 물려받으니 적어 둔다


def _same_volume(folder: Path, db_file: Path) -> bool:
    """백업 폴더가 DB와 같은 디스크인가(윈도는 볼륨 일련번호) — 모르면 같다고 본다(여유를 남기는 쪽)"""
    try:
        return os.stat(folder).st_dev == os.stat(db_file).st_dev
    except OSError:
        return True


def _write_file(path: Path, blob: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(blob)
        handle.flush()
        os.fsync(handle.fileno())


def _same_backup(path: Path, digest: bytes) -> bool:
    """디스크에서 다시 읽어 풀면 스냅숏과 바이트까지 같은가"""
    try:
        _meta, data = backup_format.open_sealed(path.read_bytes())
    except backup_format.BackupFileError:
        return False
    return hashlib.sha256(data).digest() == digest


def _place(temp: Path, folder: Path, name: str) -> Path:
    """덮어쓰지 않는 이름 붙이기 — 같은 초에 두 백업이 겹치면 -2 · -3 … (윈도 rename은 대상이 있으면 실패, 리눅스는 link)"""
    stem = name[: -len(".inbak")]
    for number in range(1, 100):
        final = folder / (name if number == 1 else f"{stem}-{number}.inbak")
        try:
            if os.name == "nt":
                _retry(lambda: os.rename(temp, final))
            else:
                os.link(temp, final)
                os.unlink(temp)
            return final
        except FileExistsError:
            continue
    raise OSError("백업 파일 이름을 고르지 못했습니다")


def _retry(action: Callable[[], None]) -> None:
    """윈도에서 백신 · 색인이 막 쓴 파일을 잠깐 잡는 일 — 0.1 · 0.2 · 0.4 · 0.8초 뒤 다시"""
    for wait in (0.1, 0.2, 0.4, 0.8, None):
        try:
            action()
            return
        except FileExistsError:
            raise
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        log.warning("임시 백업 파일을 지우지 못함(다음 백업이 1시간 뒤 지운다): %s", path)


# ── 목록 · 솎기 ───────────────────────────────────────────────

@dataclass
class BackupFile:
    path: Path
    kind: str          # '백업' · '복구전'
    at: datetime       # 파일 이름의 한국 시각
    mine: bool         # 이 키로 만든 백업인가(헤더의 키 표시)
    made_by: str = ""  # 헤더 메타의 kind(auto · manual · command), 못 읽으면 빈 글자 — 솎기에만 쓴다
    n: int = 1         # 같은 초의 몇 번째(-2 · -3 …)


def listing(folder: Path, db_stem: str) -> list[BackupFile]:
    """이 DB 이름의 백업 파일 — 우리 이름 형식만, 새것부터(같은 초면 -2 · -3 … 이 더 새것). 폴더가 없으면 빈 목록,
    있는데 목록을 볼 수 없으면 BackupError('folder') — '백업이 없다'로 읽어 매시간 새 백업을 만들지 않게"""
    try:
        if refused(str(folder), system_places()) or not folder.is_dir():   # 네트워크 경로를 열다 멈추지 않게
            return []
        paths = list(folder.iterdir())
    except OSError:   # 권한이 없는 폴더 — 상태 주소는 이 까닭을 한 줄로 보인다(500이 아니라)
        paths = None
    if paths is None:
        raise BackupError("folder")
    found = []
    for path in paths:
        match = NAME.match(path.name)
        if not match or match["db"] != db_stem:
            continue
        try:
            at = datetime.strptime(match["stamp"], "%Y%m%d-%H%M%S")
            if not path.is_file():
                continue
        except (ValueError, OSError):
            continue
        key_id, made_by = _head_of(path)
        found.append(BackupFile(path, match["kind"], at, key_id == backup_format.KEY_ID, made_by, int(match["n"] or 1)))
    return sorted(found, key=lambda item: (item.at, item.n), reverse=True)


def _head_of(path: Path) -> tuple[bytes | None, str]:
    """(키 표시, 만든 방법) — 헤더만 읽는다(풀지 않음). 만든 방법은 태그를 확인하기 전 값이라 솎기에만 쓴다(바꾸면 그 파일이 열리지 않을 뿐)"""
    try:
        with open(path, "rb") as handle:
            head = handle.read(backup_format.HEAD_MAX)
    except OSError:
        return None, ""
    if not head.startswith(backup_format.MAGIC):
        return None, ""
    try:
        made_by = str(backup_format.read_head(head).meta.get("kind", ""))
    except backup_format.BackupFileError:
        made_by = ""
    return head[10:18], made_by


def prune(folder: Path, db_stem: str, now: datetime) -> list[Path]:
    """이 DB 이름 · 이 키의 백업만 솎는다 — 지운 파일 목록. 다른 키 · 다른 DB 이름 · 이름 형식이 다른 파일은 건드리지 않는다.
    지난 날짜는 그날 첫 백업(아침 = 전날 끝 상태)과 마지막 백업, 오늘(과 시계가 앞선 날짜)은 첫 백업 + KEEP_TODAY개.
    KEEP_DAYS일이 지난 날짜는 지운다 — 단 오늘까지의 최근 KEEP_LAST_DAYS일치(날짜)는 남긴다.
    명령으로 만든 백업(시연 서버 이행 전)과 색인 고치기 전 보관 파일은 개수로 솎지 않고 나이만 본다. '복구 전' 백업 · 상한 DB 보관 파일은
    지우지 않는다(F5-2c — 복구로 사라진 기록의 하나뿐인 사본이라 다 쓴 뒤 담당자가 지운다). 1시간 넘게 남은 임시 파일(죽은 쓰기)도 지운다"""
    try:
        files = listing(folder, db_stem)
    except BackupError:   # 목록을 볼 수 없는 폴더 — 솎지 않는다(상태가 알린다)
        return []
    today = now.date()
    mine = [item for item in files if item.kind == "백업" and item.mine and item.made_by != "command"]
    kept_days = sorted({item.at.date() for item in mine if item.at.date() <= today}, reverse=True)[:KEEP_LAST_DAYS]
    oldest_kept = today - timedelta(days=KEEP_DAYS)
    first_of = {item.at.date(): item.path for item in mine}   # 새것부터 덮어 쓰니 남는 것이 그날 첫 백업
    seen: Counter = Counter()
    doomed = []
    for item in mine:   # 새것부터
        day = item.at.date()
        seen[day] += 1
        too_many = seen[day] > (KEEP_TODAY if day >= today else 1) and item.path != first_of[day]
        too_old = day < oldest_kept and day not in kept_days
        if too_many or too_old:
            doomed.append(item.path)
    by_age = [item for item in files if item.mine and ((item.kind == "백업" and item.made_by == "command") or item.made_by == REINDEX_KIND)]
    doomed += [item.path for item in by_age if item.at.date() < oldest_kept]
    doomed += _dead_temps(folder)
    for path in doomed:
        _remove(path)
    return doomed


def _dead_temps(folder: Path) -> list[Path]:
    """1시간 넘게 남은 임시 파일(죽은 쓰기) — 다른 프로세스가 막 이름을 붙여 사라진 파일 · 볼 수 없는 폴더는 건너뛴다"""
    dead = []
    try:
        paths = [path for path in folder.iterdir() if TEMP.match(path.name)]
    except OSError:
        return dead
    for path in paths:
        try:
            if time.time() - path.stat().st_mtime > TEMP_MAX_AGE:
                dead.append(path)
        except OSError:
            continue
    return dead


def _mine(folder: Path, db_stem: str) -> list[BackupFile]:
    """이 키로 만든 백업, 새것부터 — 이름의 시각이 지금보다 앞선 파일(시계가 틀렸던 때)은 뺀다"""
    limit = now_kst() + FUTURE_SLACK
    return [item for item in listing(folder, db_stem) if item.kind == "백업" and item.mine and item.at <= limit]


def newest(folder: Path, db_stem: str) -> BackupFile | None:
    """이 키로 만든 가장 새 백업"""
    return next(iter(_mine(folder, db_stem)), None)


def made_on(folder: Path, db_stem: str, day: date) -> bool:
    return any(item.kind == "백업" and item.mine and item.at.date() == day for item in listing(folder, db_stem))


# ── 백업 한 번 · 상태 ─────────────────────────────────────────

_lock = threading.Lock()
_attention_lock = threading.Lock()   # 헤더 표시를 새로 보는 일(attention)을 하나만 띄우게
_state: dict[str, dict] = {}   # DB 파일마다: running · pending(서버가 켜진 뒤 첫 시도 전) · failure(kind, message, at) · logged


def run(db_file: Path, kind: str, counselor_id: int | None = None, ip: str | None = None) -> Path | None:
    """백업 하나 — 만든 파일(표가 없는 새 DB면 None). 실패는 BackupError(상태에도 남긴다), 이미 도는 중이면 Busy.
    예상하지 못한 오류도 BackupError('unexpected')로 — 원인은 서버 기록에 한 번, 상태 · 주소 · 명령엔 '담당자에게' 한 줄"""
    if not _lock.acquire(blocking=False):
        raise Busy
    state = _state.setdefault(str(db_file), {})
    state["running"] = True
    failed = None
    try:
        made = _make(db_file, kind, counselor_id, ip)
    except BackupError as error:
        failed = error
    except Exception:
        failed = _unexpected(db_file, "백업")
    finally:
        state["running"] = False
        _lock.release()
    if failed is not None:
        _fail(db_file, failed)
        raise failed
    state["failure"] = None
    state["logged"] = None
    _stale_mark(state)
    return made


def restore_meta(db_file: Path) -> dict:
    """백업 머리에 넣을 복원 재료(F16-c, 결정 86): school(학교 이름) · wraps(이메일 → 비밀번호로 싼 열쇠). 못 읽으면 빈 dict — 백업은 그대로 만든다.
    열쇠 자체는 어디에도 평문으로 없다 — 싼 글자는 그 상담사의 비밀번호로만 풀린다"""
    found: dict = {}
    try:
        with closing(_connect(db_file, timeout=2)) as connection:
            tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "school_settings" in tables:
                row = connection.execute("SELECT name FROM school_settings ORDER BY id LIMIT 1").fetchone()
                if row and row[0]:
                    found["school"] = str(row[0])[:60]
            if "counselors" in tables and "key_wrap" in {column[1] for column in connection.execute("PRAGMA table_info(counselors)")}:
                wraps = {}
                for email, stored in connection.execute("SELECT email, key_wrap FROM counselors WHERE key_wrap IS NOT NULL AND key_wrap != ''"):
                    text = str(stored)
                    if ":" in text:
                        wraps[str(email)] = text.split(":", 1)[1]
                if wraps:
                    found["wraps"] = wraps
    except sqlite3.Error:
        return {}
    return found


def _make(db_file: Path, kind: str, counselor_id: int | None, ip: str | None) -> Path | None:
    snap = snapshot(db_file)   # DB 검사가 먼저(메모리에서만) — USB를 뺀 날에도 DB 문제가 폴더 문제에 가려지지 않게
    if snap is None:
        return None
    folder = folder_for(db_file)
    check_folder(folder)
    data, step = snap
    now = now_kst()
    meta = {"made": now.isoformat(), "db": db_file.name, "step": step, "kind": kind, "bytes": len(data)}
    meta.update(restore_meta(db_file))   # 학교 이름 · 비밀번호로 싼 열쇠(F16-c) — 다른 PC에서 이 파일 + 비밀번호로 복원하게
    blob = _seal(data, meta)
    path = write_sealed(folder, file_name(db_file.stem, now), blob, hashlib.sha256(data).digest(), db_file)
    prune(folder, db_file.stem, now)
    audit(db_file, "backup", f"{KIND_LABEL[kind]}, {path.name}", counselor_id, ip)
    return path


def _seal(data: bytes, meta: dict) -> bytes:
    try:
        return backup_format.seal(data, meta)
    except backup_format.BackupFileError:
        pass
    raise BackupError("too_big")


def audit(db_file: Path, action: str, detail: str, counselor_id: int | None = None, ip: str | None = None) -> None:
    """접속기록 한 줄을 그 DB에(원문 SQL — 테스트 · 다른 DB에 섞이지 않게, 이행 단계와 상관없이). 실패해도 백업은 성공으로 둔다"""
    try:
        with closing(_connect(db_file, timeout=5)) as connection, connection:
            connection.execute("INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) "
                               "VALUES (?, ?, 'db', NULL, ?, ?, CURRENT_TIMESTAMP)", (counselor_id, action, ip, detail[:200]))
    except sqlite3.Error as error:
        log.warning("접속기록을 남기지 못함(%s), 대상 DB: %s, %s", action, db_file, type(error).__name__)


def _fail(db_file: Path, error: BackupError, slot: str = "failure") -> None:
    """상태에 남긴다 — slot: failure(백업) · check_failure(풀어 보기 — 다음 풀어 보기가 통과할 때까지)"""
    state = _state.setdefault(str(db_file), {})
    state[slot] = (error.kind, error.message, now_kst())
    state["attention_seen"] = ("db" if error.kind == "db_check" else "backup", 0.0)   # 헤더 표시는 바로 '문제'로 — 다음 폴링이 새로 보되, 느려도 그사이 점이 사라지지 않게
    if state.get("logged") != error.kind:   # 같은 실패는 서버 기록에 한 번만(종류가 바뀌면 다시)
        state["logged"] = error.kind
        log.warning("백업하지 못했습니다(%s), 대상 DB: %s, 폴더: %s", error.kind, db_file, folder_for(db_file))


def _unexpected(db_file: Path, what: str) -> BackupError:
    """예상하지 못한 오류(except 안에서 부른다) — 원인(traceback)은 서버 기록에 한 번만"""
    if _state.setdefault(str(db_file), {}).get("logged") != "unexpected":
        log.exception("%s 중 예상하지 못한 오류, 대상 DB: %s", what, db_file)
    return BackupError("unexpected")


def status(db_file: Path) -> dict:
    """관리 창 · 상태 주소가 보는 값 — 경로 · 파일 이름 · 키는 싣지 않는다.
    폴더 문제(USB 없음 · 거절 폴더 · 볼 수 없는 폴더)는 저장된 실패가 아니라 지금 다시 본다 — 뺀 직후에도 알리고, 다시 꽂으면 표시가 바로 사라진다.
    DB 쪽 문제가 폴더 문제보다 먼저, 풀어 보기 실패는 다음 풀어 보기가 통과할 때까지(서버를 다시 켜도 — mark_pending)"""
    state = _state.get(str(db_file), {})
    folder = folder_for(db_file)
    reach = folder_problem(folder)
    try:
        last = newest(folder, db_file.stem) if reach is None else None
    except BackupError as error:
        last, reach = None, (error.kind, "")
    last_at = last.at if last else None
    stored = state.get("failure")
    failure = None if stored and stored[0] in FOLDER_KINDS else stored
    if failure and last_at and failure[2] < last_at:
        failure = None   # 실패 뒤에(다른 프로세스 · 명령이) 성공했으면 지난 일 — 같은 초면 실패를 남긴다
    if reach is not None and not (failure and failure[0] in DB_KINDS):
        failure = (reach[0], BackupError(*reach).message, now_kst())   # 지금 다시 본 시각
    failure = failure or state.get("check_failure")
    running = bool(state.get("running") or state.get("pending"))
    attention = None
    if failure:
        attention = "db" if failure[0] == "db_check" else "backup"
    elif last_at and not running and now_kst() - last_at > STALE_AFTER:
        attention = "backup"
    _state.setdefault(str(db_file), {})["attention_seen"] = (attention, time.monotonic())   # 헤더 폴링이 이 값을 쓴다(attention)
    return {"last_at": last_at, "running": running, "failed_at": failure[2] if failure else None,
            "failure": failure[1] if failure else None, "attention": attention}


def attention(db_file: Path | None) -> str | None:
    """헤더 폴링이 함께 받는 표시 하나(F5-2b, 결정 46) — 이름 옆 점 · DB 이상 한 줄. 위기 알림 폴링을 붙잡지 않게
    ATTENTION_FRESH초 안에 본 값은 그대로 쓰고, 다시 볼 때도 ATTENTION_WAIT초까지만 기다린다(느린 USB면 지난 값 — 뒤에서 마저 본다).
    상태를 못 읽으면 '확인 필요'(backup) — 백업이 멈춘 날 표시까지 사라지지 않게"""
    if db_file is None:
        return None
    state = _state.setdefault(str(db_file), {})
    seen = state.get("attention_seen")
    if seen is not None and time.monotonic() - seen[1] < ATTENTION_FRESH:
        return seen[0]
    with _attention_lock:   # 폴링이 한꺼번에 와도 새로 보는 일은 하나만
        worker = state.get("attention_worker")
        started = worker is None or not worker.is_alive()   # 이미 보고 있으면(느린 폴더) 기다리지 않고 지난 값
        if started:
            worker = threading.Thread(target=_see_attention, args=(db_file,), daemon=True)
            worker.start()
            state["attention_worker"] = worker
    if started:
        worker.join(ATTENTION_WAIT)
    seen = state.get("attention_seen")
    return seen[0] if seen is not None else None


def _stale_mark(state: dict) -> None:
    """상태가 바뀌었다 — 다음 폴링이 표시를 새로 보게 하되, 그때까지는 지난 값"""
    seen = state.get("attention_seen")
    if seen is not None:
        state["attention_seen"] = (seen[0], 0.0)


def _see_attention(db_file: Path) -> None:
    """status()가 표시를 새로 적는다(attention_seen) — 못 읽으면 '확인 필요'(원인은 서버 기록에 한 번)"""
    try:
        status(db_file)
    except Exception:
        state = _state.setdefault(str(db_file), {})
        state["attention_seen"] = ("backup", time.monotonic())
        if not state.get("attention_logged"):
            state["attention_logged"] = True
            log.exception("백업 상태를 보지 못함(헤더 표시), 대상 DB: %s", db_file)


# ── 주 1회 풀어 보기 ──────────────────────────────────────────

def verify_file(path: Path) -> str | None:
    """백업 파일을 디스크에서 다시 읽어 풀고 DB 검사 · 학생 기록 칸 풀어 보기 — 문제 한 줄(값 없음), 이상 없으면 None"""
    try:
        blob = _read_from_disk(path)
    except OSError:
        return "읽지 못함"
    try:
        _meta, data = backup_format.open_sealed(blob)
    except backup_format.BackupFileError as error:
        return str(error)
    memory = sqlite3.connect(":memory:")
    try:
        memory.deserialize(data)
        if integrity_problems(memory):
            return "DB 검사에서 문제"
        unreadable = _unreadable_values(memory)
    except sqlite3.DatabaseError:
        return "DB를 열지 못함"
    finally:
        memory.close()
    return f"이 키로 풀리지 않는 값 {unreadable}개" if unreadable else None


def _read_from_disk(path: Path) -> bytes:
    """리눅스(시연 서버)는 읽기 전에 그 파일의 캐시를 버리게 한다 — 메모리에 남은 사본이 아니라 디스크를 읽게.
    윈도엔 같은 방법이 없어 어제 이전 날짜의 파일을 고르는 것으로 대신한다(check_if_due)"""
    with open(path, "rb") as handle:
        if hasattr(os, "posix_fadvise"):
            try:
                os.posix_fadvise(handle.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            except OSError:   # 캐시를 못 비우는 파일 시스템 — 그대로 읽는다(멀쩡한 백업을 '읽지 못함'으로 보지 않게)
                pass
        return handle.read()


def _unreadable_values(memory: sqlite3.Connection) -> int:
    from ..check_encryption import encrypted_columns   # 모델의 암호 칸 — 늦게 불러 순환을 피한다
    from .crypto import DecryptError
    bad = 0
    for table, column, column_type in encrypted_columns():
        present = {row[1] for row in memory.execute(f"PRAGMA table_info({table})")}
        if column not in present:   # 옛 이행 단계의 백업 — 그 칸이 아직 없다
            continue
        for (value,) in memory.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL"):
            try:
                column_type.process_result_value(value, None)
            except DecryptError:
                bad += 1
    return bad


def check_if_due(db_file: Path) -> str | None:
    """마지막 풀어 보기에서 일주일(실패였으면 하루)이 지났으면 백업 하나를 디스크에서 다시 읽어 풀어 본다 — 오늘보다 앞선 날짜의 가장 새 백업
    (오늘 만든 파일은 쓰자마자 풀어 봤다 — 하루 이상 묵은 파일이 아직 열리는지를 본다), 없으면 가장 새 백업.
    지난번에 실패했으면 그 파일이 남아 있는 동안 그 파일을 다시 본다(더 새 파일이 통과했다고 상한 파일을 잊지 않게).
    접속기록 check_backup 한 줄. 실패는 다음 풀어 보기가 통과할 때까지 상태에 남는다. 결과 한 줄(돌지 않았으면 None)"""
    try:
        last = _last_check(db_file)
    except sqlite3.Error:
        return None
    if not _due(last):
        return None
    mine = _mine(folder_for(db_file), db_file.stem)
    if not mine:
        return None
    today, failed = now_kst().date(), _failed_name(last)
    target = next((item for item in mine if item.path.name == failed), None) or next((item for item in mine if item.at.date() < today), mine[0])
    problem = verify_file(target.path)
    audit(db_file, "check_backup", f"자동, {target.path.name}, " + (f"실패: {problem}" if problem else "이상 없음"))
    if problem:
        _fail(db_file, BackupError("check"), slot="check_failure")
    else:
        _state.setdefault(str(db_file), {})["check_failure"] = None
        _stale_mark(_state[str(db_file)])
    return problem or "이상 없음"


def _last_check(db_file: Path) -> tuple[datetime, str] | None:
    """마지막 풀어 보기 기록(시각 UTC, 내용) — 없으면 None. 접속기록이 근거라 서버를 날마다 껐다 켜도 이어진다.
    시각이 지금보다 뒤인 줄(시계가 앞서 있던 때)은 보지 않는다. DB를 못 읽으면 sqlite3.Error"""
    with closing(_connect(db_file, timeout=2)) as connection:
        row = connection.execute("SELECT created_at, detail FROM audit_logs WHERE action = 'check_backup' AND created_at <= datetime('now') "
                                 "ORDER BY created_at DESC, id DESC LIMIT 1").fetchone()
    if not row or not row[0]:
        return None
    return datetime.fromisoformat(str(row[0])[:19]), row[1] or ""   # DB 시계는 UTC


def _due(last: tuple[datetime, str] | None) -> bool:
    """마지막 풀어 보기에서 일주일(실패였으면 하루)이 지났나"""
    if last is None:
        return True
    every = CHECK_RETRY if _failed_name(last) else CHECK_EVERY
    return datetime.now(timezone.utc).replace(tzinfo=None) - last[0] >= every


def _failed_name(last: tuple[datetime, str] | None) -> str | None:
    """마지막 풀어 보기가 실패였으면 그 파일 이름 — 기록은 '자동 · <파일> · 실패: <까닭>'.
    복구로 옮겨 붙인 줄(F5-2c)은 앞에 '복구 전 기록' 머리가 붙어 있다 — 떼고 본다(복구 뒤에도 상한 파일을 다시 보게)"""
    if not last or ("실패: " not in last[1]):
        return None
    parts = re.split(r" · |, ", CARRIED.sub("", last[1]))   # text-ok: F18-e 전 줄은 ' · ', 지금은 ', '
    return parts[1] if len(parts) > 2 else None


# ── 서버가 켜져 있는 동안 ─────────────────────────────────────

def check_db(db_file: Path) -> None:
    """DB만 검사한다(메모리 사본뿐 — 파일은 쓰지 않는다). DB 쪽 문제면 상태에 남긴다"""
    try:
        snapshot(db_file)
    except BackupError as error:
        if error.kind in DB_KINDS:
            _fail(db_file, error)


def mark_pending(db_file: Path) -> None:
    """서버가 켜진 직후 — 첫 시도가 끝날 때까지 상태는 '진행 중'(켜자마자 연 창이 '오래됨'으로 보이지 않게).
    지난 풀어 보기가 실패였으면 그 표시를 되살린다 — 다시 켜도 다음 풀어 보기가 통과할 때까지 남게"""
    state = _state.setdefault(str(db_file), {})
    state["pending"] = True
    try:
        last = _last_check(db_file)
    except sqlite3.Error:
        last = None
    if _failed_name(last):
        state["check_failure"] = ("check", MESSAGES["check"], last[0] + timedelta(hours=9))   # DB 시계(UTC) → 한국 시각


async def daily(db_file: Path) -> None:
    """켤 때 한 번, 그 뒤 한 시간마다: 오늘(한국 날짜) 백업이 없으면 하나 + 일주일에 한 번 풀어 보기. 백업은 스레드에서 — 요청은 따로 돈다"""
    while True:
        await asyncio.to_thread(daily_once, db_file)
        await asyncio.sleep(3600)


def daily_once(db_file: Path) -> None:
    """무엇이 잘못돼도 서버를 멈추지 않는다 — 서버 기록 한 줄 + 상태"""
    first = _state.setdefault(str(db_file), {}).get("pending")   # 서버가 켜진 뒤 첫 시도
    try:
        if first:
            check_db(db_file)   # 켤 때 한 번은 DB를 검사한다(오늘 백업이 있어도, 백업 폴더를 볼 수 없어도) — 다시 켜서 'DB 이상' 줄이 고치지도 않고 사라지지 않게
        if not made_on(folder_for(db_file), db_file.stem, now_kst().date()):
            run(db_file, "auto")
        check_if_due(db_file)
    except (Busy, BackupError):
        pass   # Busy: 다른 백업이 도는 중 · BackupError: run()이 이미 상태 · 서버 기록에 남겼다
    except Exception:
        _fail(db_file, _unexpected(db_file, "자동 백업"))
    finally:
        _state.setdefault(str(db_file), {})["pending"] = False
