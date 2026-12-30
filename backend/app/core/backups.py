"""DB 백업. 파일 형식은 backup_format.py에 있다.

- 서버가 켜질 때와 켜져 있는 동안 한 시간마다, 오늘 백업이 없으면 하나 만든다.
- DB를 메모리에 복사해 검사하고 암호화한 뒤 파일로 쓴다. 평문은 디스크에 남기지 않는다.
- 쓴 파일을 다시 읽어 풀어 보고, 통과해야 백업으로 인정한다. 일주일에 한 번은 지난 백업도 풀어 본다.
- 클라우드 동기화 폴더와 네트워크 폴더에는 쓰지 않는다.
- 백업에 실패해도 서버는 멈추지 않고 상태 화면에 알린다.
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
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path

from sqlalchemy.engine import make_url

from . import backup_format, crypto
from .clock import now_kst
from .config import BACKUP_DIR

log = logging.getLogger("uvicorn.error")

KEEP_DAYS = 14  # 이보다 오래된 백업은 지운다
# 단, 최근 7일치(백업한 날짜 기준)는 남긴다. 방학이 지나도 방학 전 백업이 있게 하기 위해서다
KEEP_LAST_DAYS = 7
KEEP_TODAY = 10  # 오늘 만든 백업은 첫 백업과 최근 10개까지
CHECK_EVERY = timedelta(days=7)  # 백업을 다시 풀어 보는 간격
CHECK_RETRY = timedelta(days=1)
FUTURE_SLACK = timedelta(minutes=10)  # 파일 이름의 시각이 이보다 앞서면 시계가 틀렸던 때의 파일로 본다
ATTENTION_FRESH = 30.0  # 상태를 다시 확인하기까지의 시간(초). 화면이 20초마다 묻는다
ATTENTION_WAIT = 0.5  # 느린 USB 때문에 화면이 기다리지 않게 하는 한도(초)
STALE_AFTER = timedelta(days=2)  # 이보다 오래되면 '확인 필요'
DEADLINE_SECONDS = 30
FREE_MARGIN = 200 * 1024 * 1024  # 백업 때문에 디스크가 차서 일지를 저장하지 못하는 일을 막는다
TEMP_MAX_AGE = 3600  # 이보다 오래된 임시 파일은 쓰다가 멈춘 것으로 본다
REINDEX_KIND = "pre-reindex-raw"  # 인덱스를 다시 만들기 전의 DB를 그대로 보관한 파일
NAME = re.compile(r"^이음노트-(?P<kind>백업|복구전)-(?P<db>.+)-(?P<stamp>\d{8}-\d{6})(?:-(?P<n>\d+))?\.inbak$")
TEMP = re.compile(r"^\.이음노트-.+\.inbak\.\d+\.tmp$")
OLD_JOIN = " · "  # text-ok: 이전 버전은 접속기록의 detail을 이 기호로 이었다
CARRIED = re.compile(rf"^복구 전 기록(?:\([^)]*\))?(?:{OLD_JOIN}|: )")
KIND_LABEL = {"auto": "자동", "manual": "수동", "command": "명령"}

# 상담사에게 보이는 문구. 경로나 키는 싣지 않는다
MESSAGES = {
    "missing_db": "DB 파일이 없습니다. 이음노트 담당자에게 알려 주세요.",
    "unreadable": "DB를 읽지 못했습니다. 이음노트 담당자에게 알려 주세요.",
    "busy_db": "다른 프로그램이 DB를 쓰고 있었습니다. 잠시 뒤 다시 눌러 주세요.",
    "db_check": "기록 파일(DB)에 이상이 있습니다. 이음노트 담당자에게 바로 알려 주세요.",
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
FOLDER_KINDS = ("missing_drive", "refused", "folder")
DB_KINDS = ("missing_db", "unreadable", "db_check", "key", "too_big", "unsupported")


class BackupError(Exception):
    """예상할 수 있는 백업 실패. kind는 원인, message는 상담사에게 보일 문구."""

    def __init__(self, kind: str, where: str = ""):
        self.kind = kind
        self.message = MESSAGES[kind].format(where=where)
        super().__init__(self.message)


class Busy(Exception):
    """백업이 이미 진행 중."""


class _Deadline(Exception):
    pass


def database_file(connection) -> Path | None:
    """이 연결이 실제로 연 DB 파일."""
    if connection.dialect.name != "sqlite":
        return None
    for _seq, name, file in connection.exec_driver_sql("PRAGMA database_list"):
        if name == "main":
            return Path(file) if file else None
    return None


def url_file(url) -> Path | None:
    """DB 주소에서 파일 경로를 꺼낸다. 파일을 쓰지 않는 DB면 None."""
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite" or not parsed.database or parsed.database == ":memory:":
        return None
    return Path(os.path.abspath(parsed.database))


def folder_for(db_file: Path) -> Path:
    """백업 폴더. BACKUP_DIR이 상대 경로면 DB 폴더 기준."""
    if not BACKUP_DIR:
        return db_file.parent / "backups"
    chosen = Path(BACKUP_DIR)
    return chosen if chosen.is_absolute() else db_file.parent / chosen


def file_name(db_stem: str, at: datetime) -> str:
    return f"이음노트-백업-{db_stem}-{at:%Y%m%d-%H%M%S}.inbak"


DRIVE_NO_ROOT_DIR, DRIVE_REMOTE = 1, 4  # GetDriveTypeW의 반환값
NETWORK_FS = ("nfs", "cifs", "smb", "fuse.", "davfs", "9p", "afs", "ceph", "glusterfs", "sshfs")
GOOGLE_NAMES = (
    "google drive",
    "my drive",
    "내 드라이브",
    "shared drives",
    "공유 드라이브",
    "other computers",
    "다른 컴퓨터",
)
SQLITE_CORRUPT = 11  # sqlite3.SQLITE_CORRUPT


@dataclass
class Places:
    """백업 폴더를 판단할 때 보는 이 PC의 정보."""

    # (종류, 폴더): OneDrive, Dropbox, Google Drive
    sync_roots: list[tuple[str, str]] = field(default_factory=list)
    drive_type: Callable[[str], int] | None = None  # Windows의 드라이브 종류
    mounts: list[tuple[str, str]] = field(default_factory=list)  # 리눅스의 (마운트 지점, 파일 시스템)


def refused(real: str, places: Places) -> tuple[str, str] | None:
    """백업을 쓰면 안 되는 폴더인지 확인한다. 괜찮으면 None."""
    if real.startswith("\\\\"):  # \\서버\공유, \\?\UNC\...
        return ("refused", "네트워크 폴더")
    lowered = os.path.normcase(real)
    for kind, root in places.sync_roots:
        try:
            root = os.path.normcase(os.path.realpath(root))
        except OSError:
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
    longest = max(
        (point for point, _fs in places.mounts if real == point or real.startswith(point.rstrip("/") + "/")),
        key=len,
        default=None,
    )
    if longest is not None:
        fs = dict(places.mounts)[longest]
        if fs.startswith(NETWORK_FS):
            return ("refused", "네트워크 폴더")
    return None


def system_places() -> Places:
    """이 PC의 동기화 폴더, 드라이브 종류, 마운트를 모은다."""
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
    try:  # OneDrive 계정별 폴더와 SharePoint, Teams 문서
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
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):  # Google Drive의 가상 드라이브
        for key in (r"Software\Google\DriveFS", r"Software\Policies\Google\DriveFS"):
            try:
                with winreg.OpenKey(hive, key) as drive_fs:
                    mount = winreg.QueryValueEx(drive_fs, "DefaultMountPoint")[0]
            except OSError:
                continue
            if isinstance(mount, str) and mount.strip():
                roots.append(("Google Drive", _mount_root(mount)))
    try:  # Windows에 등록된 클라우드 동기화 폴더
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager"
        ) as manager:
            for index in range(winreg.QueryInfoKey(manager)[0]):
                provider = winreg.EnumKey(manager, index)
                label = (
                    provider.split("!")[0]
                    if re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]{1,30}", provider.split("!")[0])
                    else "클라우드 동기화 폴더"
                )
                roots += [
                    (label, folder) for folder in _registry_folders(manager, provider + r"\UserSyncRoots", names=False)
                ]
    except OSError:
        pass
    for base in (os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")):  # Dropbox
        info = Path(base or "") / "Dropbox" / "info.json"
        try:
            accounts = json.loads(info.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        roots += [
            ("Dropbox", account["path"])
            for account in accounts.values()
            if isinstance(account, dict) and account.get("path")
        ]
    return roots


def _registry_folders(parent, sub: str, names: bool) -> list[str]:
    """레지스트리 키 아래에 적힌 폴더들."""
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
    """Google Drive의 DefaultMountPoint 값을 경로로 바꾼다."""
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
    return [
        (fields[1].replace("\\040", " "), fields[2]) for fields in (line.split() for line in lines) if len(fields) >= 3
    ]


def folder_problem(folder: Path) -> tuple[str, str] | None:
    """지금 이 폴더에 쓸 수 없는 이유. 문제가 없으면 None."""
    places = system_places()
    found = refused(str(folder), places)
    if found is None:
        try:
            found = refused(os.path.realpath(folder), places)
        except OSError:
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
    """쓸 수 없는 폴더면 BackupError."""
    found = folder_problem(folder)
    if found:
        raise BackupError(*found)


def _connect(db_file: Path, timeout: float) -> sqlite3.Connection:
    """있는 DB 파일만 연다. 없는 파일을 새로 만들지 않는다."""
    return sqlite3.connect(db_file.resolve().as_uri() + "?mode=rw", uri=True, timeout=timeout)


def snapshot(db_file: Path) -> tuple[bytes, str | None] | None:
    """DB 전체를 메모리에 복사해 (바이트, 마이그레이션 번호)로 돌려준다."""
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
    if not hasattr(memory, "serialize"):
        source.close()
        memory.close()
        raise BackupError("unsupported")
    kind = "unreadable"
    try:
        return _take(source, memory, db_file)
    except sqlite3.DatabaseError as error:
        if ((getattr(error, "sqlite_errorcode", None) or 0) & 0xFF) == SQLITE_CORRUPT:
            kind = "db_check"  # 잘린 파일처럼 기다려도 낫지 않는 문제
        log.warning(
            "DB를 읽다 오류, 대상 DB: %s, %s", db_file, getattr(error, "sqlite_errorname", None) or type(error).__name__
        )
    finally:
        source.close()
        memory.close()
    raise BackupError(kind)


def _take(source: sqlite3.Connection, memory: sqlite3.Connection, db_file: Path) -> tuple[bytes, str | None]:
    """메모리로 복사하고 검사한 뒤 바이트로 바꾼다."""
    opened = _opened_file(source)
    if not opened or not os.path.samefile(opened, db_file):
        raise BackupError("unreadable")
    if not _copy(source, memory):
        raise BackupError("busy_db")
    problems = integrity_problems(memory)
    if problems:
        log.warning("DB 검사에서 문제, 대상 DB: %s, %s", db_file, " / ".join(problems[:5]))
        raise BackupError("db_check")
    tables = {name for (name,) in memory.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not tables - {"sqlite_sequence"}:
        raise BackupError("unreadable")  # 크기는 있는데 테이블이 없는, 엉뚱한 파일
    if _key_mismatch(memory, tables):
        raise BackupError("key")
    row = memory.execute("SELECT version_num FROM alembic_version").fetchone() if "alembic_version" in tables else None
    return _image(memory), (row[0] if row else None)


def _image(memory: sqlite3.Connection) -> bytes:
    """메모리 DB를 파일 바이트로 바꾼다. WAL 모드였으면 헤더를 보통 모드로 돌린다."""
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
    """PRAGMA integrity_check가 찾은 문제들."""
    rows = [str(row[0]) for row in connection.execute("PRAGMA integrity_check")]
    return [] if rows == ["ok"] else rows


def _opened_file(connection: sqlite3.Connection) -> str | None:
    for _seq, name, file in connection.execute("PRAGMA database_list"):
        if name == "main":
            return file
    return None


def _copy(source: sqlite3.Connection, memory: sqlite3.Connection) -> bool:
    """한 번에 복사한다. 나눠서 복사하면 다른 연결이 커밋할 때마다 처음부터 다시 시작한다."""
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
    """암호문이 있는데 이 키로 하나도 풀리지 않으면 True."""
    tokens = 0
    for table, column in (("students", "concern_group"), ("cases", "risk_level")):
        if table not in tables:
            continue
        row = memory.execute(
            f"SELECT {column} FROM {table} WHERE substr({column}, 1, 7) = 'enc:v1:' LIMIT 1"
        ).fetchone()
        if row is None:
            continue
        tokens += 1
        try:
            crypto.decrypt(row[0], f"{table}.{column}")
            return False
        except crypto.DecryptError:
            pass
    return tokens > 0


def write_sealed(folder: Path, name: str, blob: bytes, digest: bytes, db_file: Path | None = None) -> Path:
    """임시 파일에 쓰고, 다시 읽어 풀어 본 뒤에 정식 이름을 붙인다. 중간에 실패하면 임시 파일을 지운다."""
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
        existed = folder.is_dir()
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        existed = None
    if existed is None:
        raise BackupError("write")
    if not existed and os.name != "nt":
        os.chmod(folder, 0o700)  # 서비스 계정만 읽을 수 있게 한다


def _same_volume(folder: Path, db_file: Path) -> bool:
    """백업 폴더가 DB와 같은 디스크에 있는가."""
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
    """파일을 다시 읽어 풀었을 때 원래 DB와 바이트까지 같은가."""
    try:
        _meta, data = backup_format.open_sealed(path.read_bytes())
    except backup_format.BackupFileError:
        return False
    return hashlib.sha256(data).digest() == digest


def _place(temp: Path, folder: Path, name: str) -> Path:
    """이미 있는 파일을 덮어쓰지 않고 이름을 붙인다."""
    stem = name[: -len(".inbak")]
    for number in range(1, 100):
        final = folder / (name if number == 1 else f"{stem}-{number}.inbak")
        try:
            if os.name == "nt":
                _retry(partial(os.rename, temp, final))
            else:
                os.link(temp, final)
                os.unlink(temp)
            return final
        except FileExistsError:
            continue
    raise OSError("백업 파일 이름을 고르지 못했습니다")


def _retry(action: Callable[[], None]) -> None:
    """백신이나 색인 프로그램이 막 쓴 파일을 잠깐 잡고 있을 때 다시 시도한다."""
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


@dataclass
class BackupFile:
    path: Path
    kind: str  # '백업' | '복구전'
    at: datetime
    mine: bool  # 지금 키로 만든 백업인가
    made_by: str = ""  # auto | manual | command
    n: int = 1  # 같은 초에 만든 순서


def listing(folder: Path, db_stem: str) -> list[BackupFile]:
    """이 DB의 백업 파일들. 새것부터."""
    try:
        if refused(str(folder), system_places()) or not folder.is_dir():
            return []
        paths = list(folder.iterdir())
    except OSError:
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
    """헤더에 적힌 (키 표시, 만든 방법)."""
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
    """오래된 백업을 지우고, 지운 파일들을 돌려준다.

    지난 날짜는 그날의 첫 백업과 마지막 백업만, 오늘은 첫 백업과 최근 KEEP_TODAY개를 남긴다.
    다른 키로 만든 백업과 '복구전' 파일은 지우지 않는다. 복원하면서 사라진 기록이 거기에만 남아 있다.
    """
    try:
        files = listing(folder, db_stem)
    except BackupError:
        return []
    today = now.date()
    mine = [item for item in files if item.kind == "백업" and item.mine and item.made_by != "command"]
    kept_days = sorted({item.at.date() for item in mine if item.at.date() <= today}, reverse=True)[:KEEP_LAST_DAYS]
    oldest_kept = today - timedelta(days=KEEP_DAYS)
    first_of = {item.at.date(): item.path for item in mine}  # 새것부터 덮어쓰므로 그날의 첫 백업이 남는다
    seen: Counter = Counter()
    doomed = []
    for item in mine:
        day = item.at.date()
        seen[day] += 1
        too_many = seen[day] > (KEEP_TODAY if day >= today else 1) and item.path != first_of[day]
        too_old = day < oldest_kept and day not in kept_days
        if too_many or too_old:
            doomed.append(item.path)
    by_age = [
        item
        for item in files
        if item.mine and ((item.kind == "백업" and item.made_by == "command") or item.made_by == REINDEX_KIND)
    ]
    doomed += [item.path for item in by_age if item.at.date() < oldest_kept]
    doomed += _dead_temps(folder)
    for path in doomed:
        _remove(path)
    return doomed


def _dead_temps(folder: Path) -> list[Path]:
    """쓰다가 멈춘 임시 파일들."""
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
    """지금 키로 만든 백업들. 새것부터."""
    limit = now_kst() + FUTURE_SLACK
    return [item for item in listing(folder, db_stem) if item.kind == "백업" and item.mine and item.at <= limit]


def newest(folder: Path, db_stem: str) -> BackupFile | None:
    """지금 키로 만든 가장 최근 백업."""
    return next(iter(_mine(folder, db_stem)), None)


def made_on(folder: Path, db_stem: str, day: date) -> bool:
    return any(item.kind == "백업" and item.mine and item.at.date() == day for item in listing(folder, db_stem))


_lock = threading.Lock()
_attention_lock = threading.Lock()
_state: dict[str, dict] = {}  # DB 파일별 상태: running, pending, failure, ...


def run(db_file: Path, kind: str, counselor_id: int | None = None, ip: str | None = None) -> Path | None:
    """백업을 하나 만든다. 테이블이 없는 새 DB면 None."""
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
    """다른 PC에서 복원할 때 필요한 정보. 학교 이름과, 비밀번호로 감싼 키를 담는다."""
    found: dict = {}
    try:
        with closing(_connect(db_file, timeout=2)) as connection:
            tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "school_settings" in tables:
                row = connection.execute("SELECT name FROM school_settings ORDER BY id LIMIT 1").fetchone()
                if row and row[0]:
                    found["school"] = str(row[0])[:60]
            if "counselors" in tables and "key_wrap" in {
                column[1] for column in connection.execute("PRAGMA table_info(counselors)")
            }:
                wraps = {}
                for email, stored in connection.execute(
                    "SELECT email, key_wrap FROM counselors WHERE key_wrap IS NOT NULL AND key_wrap != ''"
                ):
                    text = str(stored)
                    if ":" in text:
                        wraps[str(email)] = text.split(":", 1)[1]
                if wraps:
                    found["wraps"] = wraps
    except sqlite3.Error:
        return {}
    return found


def _make(db_file: Path, kind: str, counselor_id: int | None, ip: str | None) -> Path | None:
    snap = snapshot(db_file)  # USB를 뺀 날에도 DB 문제를 먼저 알 수 있도록 DB 검사부터 한다
    if snap is None:
        return None
    folder = folder_for(db_file)
    check_folder(folder)
    data, step = snap
    now = now_kst()
    meta = {"made": now.isoformat(), "db": db_file.name, "step": step, "kind": kind, "bytes": len(data)}
    meta.update(restore_meta(db_file))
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
    """그 DB에 접속기록을 한 줄 남긴다."""
    try:
        with closing(_connect(db_file, timeout=5)) as connection, connection:
            connection.execute(
                "INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) "
                "VALUES (?, ?, 'db', NULL, ?, ?, CURRENT_TIMESTAMP)",
                (counselor_id, action, ip, detail[:200]),
            )
    except sqlite3.Error as error:
        log.warning("접속기록을 남기지 못함(%s), 대상 DB: %s, %s", action, db_file, type(error).__name__)


def _fail(db_file: Path, error: BackupError, slot: str = "failure") -> None:
    """실패를 상태에 남긴다. 같은 실패는 로그에 한 번만 적는다."""
    state = _state.setdefault(str(db_file), {})
    state[slot] = (error.kind, error.message, now_kst())
    state["attention_seen"] = ("db" if error.kind == "db_check" else "backup", 0.0)
    if state.get("logged") != error.kind:
        state["logged"] = error.kind
        log.warning("백업하지 못했습니다(%s), 대상 DB: %s, 폴더: %s", error.kind, db_file, folder_for(db_file))


def _unexpected(db_file: Path, what: str) -> BackupError:
    """예상하지 못한 오류를 로그에 남기고 BackupError로 바꾼다."""
    if _state.setdefault(str(db_file), {}).get("logged") != "unexpected":
        log.exception("%s 중 예상하지 못한 오류, 대상 DB: %s", what, db_file)
    return BackupError("unexpected")


def status(db_file: Path) -> dict:
    """설정 화면에 보일 백업 상태."""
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
        failure = None  # 실패한 뒤에 다른 프로세스가 성공했으면 지난 일로 본다
    if reach is not None and not (failure and failure[0] in DB_KINDS):
        failure = (reach[0], BackupError(*reach).message, now_kst())
    failure = failure or state.get("check_failure")
    running = bool(state.get("running") or state.get("pending"))
    attention = None
    if failure:
        attention = "db" if failure[0] == "db_check" else "backup"
    elif last_at and not running and now_kst() - last_at > STALE_AFTER:
        attention = "backup"
    _state.setdefault(str(db_file), {})["attention_seen"] = (attention, time.monotonic())
    return {
        "last_at": last_at,
        "running": running,
        "failed_at": failure[2] if failure else None,
        "failure": failure[1] if failure else None,
        "attention": attention,
    }


def attention(db_file: Path | None) -> str | None:
    """화면 헤더에 표시할 문제가 있는지 알려 준다. 확인이 오래 걸리면 지난 값을 돌려준다."""
    if db_file is None:
        return None
    state = _state.setdefault(str(db_file), {})
    seen = state.get("attention_seen")
    if seen is not None and time.monotonic() - seen[1] < ATTENTION_FRESH:
        return seen[0]
    with _attention_lock:  # 요청이 한꺼번에 와도 확인은 하나만 돈다
        worker = state.get("attention_worker")
        started = worker is None or not worker.is_alive()
        if started:
            worker = threading.Thread(target=_see_attention, args=(db_file,), daemon=True)
            worker.start()
            state["attention_worker"] = worker
    if started:
        worker.join(ATTENTION_WAIT)
    seen = state.get("attention_seen")
    return seen[0] if seen is not None else None


def _stale_mark(state: dict) -> None:
    """다음 요청에서 상태를 새로 확인하게 한다."""
    seen = state.get("attention_seen")
    if seen is not None:
        state["attention_seen"] = (seen[0], 0.0)


def _see_attention(db_file: Path) -> None:
    """status()를 불러 헤더 표시를 갱신한다."""
    try:
        status(db_file)
    except Exception:
        state = _state.setdefault(str(db_file), {})
        state["attention_seen"] = ("backup", time.monotonic())
        if not state.get("attention_logged"):
            state["attention_logged"] = True
            log.exception("백업 상태를 보지 못함(헤더 표시), 대상 DB: %s", db_file)


def verify_file(path: Path) -> str | None:
    """백업 파일을 다시 읽어 DB 검사를 하고, 암호화된 칸이 풀리는지 본다."""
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
    """리눅스에서는 캐시를 버리고 디스크에서 읽는다. 캐시를 읽으면 디스크 문제를 알 수 없다."""
    with open(path, "rb") as handle:
        if hasattr(os, "posix_fadvise"):
            try:
                os.posix_fadvise(handle.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            except OSError:
                pass
        return handle.read()


def _unreadable_values(memory: sqlite3.Connection) -> int:
    from ..check_encryption import encrypted_columns
    from .crypto import DecryptError

    bad = 0
    for table, column, column_type in encrypted_columns():
        present = {row[1] for row in memory.execute(f"PRAGMA table_info({table})")}
        if column not in present:  # 예전 마이그레이션의 백업에는 없는 칸
            continue
        for (value,) in memory.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL"):
            try:
                column_type.process_result_value(value, None)
            except DecryptError:
                bad += 1
    return bad


def check_if_due(db_file: Path) -> str | None:
    """확인할 때가 됐으면 지난 백업 하나를 풀어 본다."""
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
    target = next((item for item in mine if item.path.name == failed), None) or next(
        (item for item in mine if item.at.date() < today), mine[0]
    )
    problem = verify_file(target.path)
    audit(db_file, "check_backup", f"자동, {target.path.name}, " + (f"실패: {problem}" if problem else "이상 없음"))
    if problem:
        _fail(db_file, BackupError("check"), slot="check_failure")
    else:
        _state.setdefault(str(db_file), {})["check_failure"] = None
        _stale_mark(_state[str(db_file)])
    return problem or "이상 없음"


def _last_check(db_file: Path) -> tuple[datetime, str] | None:
    """마지막 확인 기록 (UTC 시각, 내용)."""
    with closing(_connect(db_file, timeout=2)) as connection:
        row = connection.execute(
            "SELECT created_at, detail FROM audit_logs WHERE action = 'check_backup' AND created_at <= datetime('now') "
            "ORDER BY created_at DESC, id DESC LIMIT 1"
        ).fetchone()
    if not row or not row[0]:
        return None
    return datetime.fromisoformat(str(row[0])[:19]), row[1] or ""


def _due(last: tuple[datetime, str] | None) -> bool:
    """다시 확인할 때가 됐는가."""
    if last is None:
        return True
    every = CHECK_RETRY if _failed_name(last) else CHECK_EVERY
    return datetime.now(UTC).replace(tzinfo=None) - last[0] >= every


def _failed_name(last: tuple[datetime, str] | None) -> str | None:
    """마지막 확인에 실패한 파일의 이름."""
    if not last or ("실패: " not in last[1]):
        return None
    parts = re.split(f"{OLD_JOIN}|, ", CARRIED.sub("", last[1]))
    return parts[1] if len(parts) > 2 else None


def check_db(db_file: Path) -> None:
    """백업하지 않고 DB만 검사한다."""
    try:
        snapshot(db_file)
    except BackupError as error:
        if error.kind in DB_KINDS:
            _fail(db_file, error)


def mark_pending(db_file: Path) -> None:
    """서버가 켜진 직후에는 첫 시도가 끝날 때까지 상태를 '진행 중'으로 둔다."""
    state = _state.setdefault(str(db_file), {})
    state["pending"] = True
    try:
        last = _last_check(db_file)
    except sqlite3.Error:
        last = None
    if _failed_name(last):
        # DB의 시각은 UTC다
        state["check_failure"] = ("check", MESSAGES["check"], last[0] + timedelta(hours=9))


async def daily(db_file: Path) -> None:
    """서버가 켜질 때와 그 뒤 한 시간마다 daily_once를 부른다."""
    while True:
        await asyncio.to_thread(daily_once, db_file)
        await asyncio.sleep(3600)


def daily_once(db_file: Path) -> None:
    """오늘 백업이 없으면 만들고, 때가 됐으면 지난 백업을 확인한다. 실패해도 서버를 멈추지 않는다."""
    first = _state.setdefault(str(db_file), {}).get("pending")
    try:
        if first:
            check_db(db_file)  # 백업 폴더를 볼 수 없어도 켤 때 한 번은 DB를 검사한다
        if not made_on(folder_for(db_file), db_file.stem, now_kst().date()):
            run(db_file, "auto")
        check_if_due(db_file)
    except (Busy, BackupError):
        pass
    except Exception:
        _fail(db_file, _unexpected(db_file, "자동 백업"))
    finally:
        _state.setdefault(str(db_file), {})["pending"] = False
