"""학생 기록 DB 복구 (F5-2c) — 명령은 app/restore.py, 파일 형식 · 뜨기는 backup_format.py · backups.py.

- 풀기: 백업 파일 → 메모리 DB → DB 검사 → 이행 단계(옛 단계면 임시 사본을 alembic으로 올린다) → 학생 기록 칸을 모두 이 키로 풀어 본다.
- 지금 DB: 건강 · 상함(읽히지만 DB 검사에서 이상 — 읽히는 표는 쓴다) · 다른 키 · 못 읽음(DB 파일 앞부분이 상함 등) · 없음 · 빔 · 바쁨(다른 프로그램이 쥠).
- 바꿔 넣기 전: '복구 전' 백업(상한 DB는 색인을 다시 만들어 고쳐지면 그 사본, 아니면 바이트 그대로 봉한 보관 파일) · 접속기록 옮겨 붙이기(결정 47) ·
  알림 확인 기록 · 백업 뒤의 홈 메모 · 검사 번호 순번 · 담당 상담사 홈 메모(학생마다 되돌아간 것) — 사람이 한 일은 되돌리지 않는다.
- 바꿔 넣기: 읽히는 DB는 SQLite 백업 API로 그 파일 안에 쓴다 — 열린 연결이 있어도 되고, 남은 저널은 먼저 되감기고, 쓰다 멈추면 원래대로,
  파일 주인 · 권한이 그대로다. 없거나 못 읽는 DB 자리는 옆 임시 파일에 다 쓴 뒤 이름을 바꿔 넣는다(다 쓴 DB만 그 이름을 갖는다).
- 색인만 상한 DB는 복구하지 않고 색인을 다시 만들어 고칠 수 있다(reindex_file) — 백업 뒤의 기록을 잃지 않는다.
평문은 메모리에서 다룬다. 디스크엔 이행이 필요할 때의 임시 사본(DB 폴더, 끝나면 지움)과 바꿔 넣을 DB만 쓴다.
메모리 DB는 secure_delete를 켜고 고친다(앱 연결과 같다) — 고치기 전 값이 빈 페이지에 남아 바꿔 넣은 DB 파일로 가지 않게.
문장은 명령을 돌리는 담당자용이다(상담사 화면 문장인 backups.MESSAGES는 '지금 백업'을 누르라고 한다 — 서버를 끈 명령에는 맞지 않다).
"""
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from . import backup_format, backups
from .clock import now_kst
from .config import APP_ENV
from .crypto import DecryptError, is_token
from .encrypted_types import EncryptedValue
from .restore_changes import FOLD, Changes

BACKEND = Path(__file__).resolve().parents[2]
SWAP_SECONDS = 60            # 다른 프로그램이 지금 DB를 쥐고 있으면 이만큼 기다리다 그만둔다(지금 DB는 그대로)
SEQ_GAP = 1000               # 지금 DB의 순번을 읽지 못하면 백업의 순번에서 이만큼 띄운다 — 사라진 검사 번호를 다시 쓰지 않게
MEMO_MAX = 500               # 홈 메모 한 줄의 길이(schemas/memo.py와 같다)
MARK = "복구 전 기록"         # 옮겨 붙인 접속기록의 detail 머리
MARKED = re.compile(r"^복구 전 기록(?:\((?P<notes>[^)]*)\))?(?:(?: · |: )(?P<core>.*))?$", re.S)   # text-ok: 머리와 원래 detail 사이는 지금 ': ', F18-e 전엔 ' · '(옛 줄도 읽는다)
DETAIL_MAX = 200             # audit_logs.detail 길이(models.py)
RAW_KIND = "pre-restore-raw"     # 상한 DB를 바이트 그대로 봉한 보관 파일 — 복구에 쓰지 않는다
NOT_FOR_RESTORE = (RAW_KIND, backups.REINDEX_KIND)   # 바이트 그대로 봉한 보관 파일(복구 전 · 색인 고치기 전)
SIDES = ("-journal", "-wal", "-shm")   # DB 옆에 생기는 파일 — 남은 저널이 새 DB에 되감기면 섞인다
# DB 검사가 색인 문제만 말하면 색인을 다시 만들어 고칠 수 있다(표의 줄은 멀쩡하다)
INDEX_ONLY = re.compile(r"^(row \d+ missing from index |wrong # of entries in index |non-unique entry in index )")
# 접속기록의 대상이 복구할 DB에서도 같은 것인가 — 번호와 이 칸(만든 시각)이 같아야 같은 것(번호는 복구 뒤 다른 학생이 다시 받을 수 있다)
IDENTITY = {"case": ("cases", "opened_at"), "run": ("assessment_runs", "started_at"),
            "student": ("students", "created_at"), "note": ("session_notes", "created_at")}
WRITE_NOTE = {"disk": "백업 폴더의 디스크 공간이 모자랍니다", "write": "백업 폴더에 쓸 수 없습니다",
              "verify": "쓴 파일을 다시 열어 보지 못했습니다(디스크, USB 상태를 확인하세요)", "too_big": "DB가 너무 큽니다(1GB 넘음)"}
left_behind: list[Path] = []   # 지우지 못한 임시 파일(평문 DB 사본) — 명령이 끝에 알린다


class RestoreError(Exception):
    """복구를 멈춘 까닭 — 담당자가 읽는 문장(경로는 찍어도 값 · 키는 찍지 않는다)"""


class Untouched(RestoreError):
    """바꿔 넣기 전에 멈췄다 — 지금 DB는 그대로(방금 만든 복구 전 파일은 필요 없다)"""


class _Deadline(Exception):
    pass


# ── 백업 풀기 · 이행 단계 · 칸 풀어 보기 ───────────────────────

@dataclass
class Opened:
    meta: dict                # 헤더 메타(만든 시각 · DB 이름 · 이행 단계 · 만든 방법 · 크기) — 태그로 확인된 값
    db: sqlite3.Connection    # 복구할 내용(메모리 DB)
    size: int                 # DB 바이트 수


def open_backup(path: Path) -> Opened:
    """백업 파일 → 메모리 DB. 형식 · 키 · 손상 · 보관 파일 · DB 검사에서 멈춘다"""
    try:
        if path.stat().st_size > backup_format.MAX_BYTES + backup_format.HEAD_MAX:
            raise RestoreError("이음노트 백업 파일이 아닙니다(너무 큽니다).")
        blob = path.read_bytes()
    except FileNotFoundError:
        raise RestoreError(f"백업 파일이 없습니다: {path}") from None
    except OSError:
        raise RestoreError(f"백업 파일을 읽지 못했습니다: {path}") from None
    try:
        meta, data = backup_format.open_sealed(blob)
    except backup_format.BackupFileError as error:
        raise RestoreError(str(error)) from None
    if meta.get("kind") in NOT_FOR_RESTORE:
        raise RestoreError("상한 DB를 그대로 담아 둔 보관 파일입니다. 복구에는 쓰지 않습니다. 다른 백업을 고르세요.")
    memory = sqlite3.connect(":memory:")
    try:
        _fill(memory, data)
        damaged = bool(backups.integrity_problems(memory))
    except sqlite3.DatabaseError:
        damaged = True
    if damaged:
        memory.close()
        raise RestoreError("백업 안의 DB에 이상이 있습니다. 다른 백업을 고르세요.")
    return Opened(meta, memory, len(data))


def code_head() -> tuple[str, set[str]]:
    """코드의 이행 목록 — (head, 아는 단계 전부). 이력이 한 줄이라 '아는 단계'는 head이거나 그 조상이다"""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    heads = script.get_heads()
    if len(heads) != 1:
        raise RestoreError(f"코드의 이행 단계가 하나가 아닙니다({', '.join(heads)}). 코드를 최신으로 받은 뒤 다시 하세요.")
    return heads[0], {revision.revision for revision in script.walk_revisions()}


def step_of(db: sqlite3.Connection) -> str | None:
    """이행 단계(alembic_version) — 표가 없거나 줄이 하나가 아니면 None"""
    try:
        if not _has_table(db, "alembic_version"):
            return None
        rows = db.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.DatabaseError:
        return None
    return rows[0][0] if len(rows) == 1 else None


def bring_to_head(opened: Opened, db_file: Path) -> tuple[str, str]:
    """이행 단계를 코드에 맞춘다 — (head, 결과 한 줄). 같으면 그대로, 옛 단계면 임시 사본(DB 폴더)을 하위 프로세스 alembic으로 올려 다시 메모리로.
    alembic은 앱 설정의 DATABASE_URL을 쓰므로(env.py) 하위 프로세스에 임시 파일 주소를 준다 — 이 프로세스에서 돌리면 지금 DB를 건드린다"""
    head, known = code_head()
    step = step_of(opened.db)
    if step == head:
        return head, "지금 코드와 같음"
    if step is None:
        raise RestoreError("이 백업에는 이행 단계가 없습니다. 이 백업은 쓰지 말고 다른 백업을 고르세요.")
    if step not in known:
        raise RestoreError(f"지금 코드가 모르는 이행 단계({step})의 백업입니다. 코드를 그 판 이상으로 받은 뒤 다시 하세요.")
    temp = temp_file(db_file)
    try:
        write_db(opened.db, temp)
        done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "DATABASE_URL": f"sqlite:///{temp.as_posix()}", "PYTHONUTF8": "1"})
        if done.returncode != 0:
            tail = [line for line in (done.stderr + done.stdout).splitlines() if line.strip()][-4:]
            raise RestoreError("백업의 이행 단계를 올리지 못했습니다. 지금 DB는 그대로입니다.\n" + "\n".join("    " + line for line in tail))
        upgraded = read_db(temp)
    finally:
        remove_temp(temp)
    opened.db.close()
    opened.db = upgraded
    if step_of(upgraded) != head:
        raise RestoreError(f"이행 단계를 올렸는데 {head}가 아닙니다. 이 백업은 쓰지 말고 다른 백업을 고르세요.")
    return head, f"{step} → {head}(지금 코드에 맞춰 올림)"


def value_problems(db: sqlite3.Connection) -> tuple[int, list[str]]:
    """학생 기록 칸을 모두 이 키로 풀어 본다 — (풀린 값 수, 문제 '표.칸 N개' 목록).
    문제: 안 풀림(다른 키 · 손상) · 암호화 안 됨 · 값 칸의 빈 값(앱은 None도 암호문으로 쓴다). 값은 찍지 않는다"""
    from ..check_encryption import encrypted_columns   # 모델의 암호 칸 — 늦게 불러 순환을 피한다

    good, problems = 0, []
    for table, column, column_type in encrypted_columns():
        if column not in _columns(db, table):
            continue
        bad = 0
        for (value,) in db.execute(f"SELECT {column} FROM {table}"):
            if value is None:
                bad += isinstance(column_type, EncryptedValue)
                continue
            if not is_token(value):
                bad += 1
                continue
            try:
                column_type.process_result_value(value, None)
                good += 1
            except DecryptError:
                bad += 1
        if bad:
            problems.append(f"{table}.{column} {bad}개")
    return good, problems


# ── 지금 DB ──────────────────────────────────────────────────

@dataclass
class Current:
    state: str                 # ok · damaged · other_key · unreadable · missing · empty · busy
    db: sqlite3.Connection | None = None   # ok · damaged · other_key: 메모리 사본(상했으면 읽히는 표만 쓴다)
    data: bytes = b""          # ok: 일관된 스냅숏 바이트 / 그 밖: 파일 바이트 그대로(보관 파일 · 색인 다시 만들기에 쓴다)
    sides: list[Path] = field(default_factory=list)      # DB 옆에 남은 -journal · -wal · -shm
    problems: list[str] = field(default_factory=list)    # damaged: DB 검사가 말한 문제 줄(색인 이름 · 줄 번호, 값 없음)

    @property
    def index_only(self) -> bool:
        """색인만 상했다 — 복구하지 않고 색인을 다시 만들어 고칠 수 있다(백업 뒤의 기록을 잃지 않는다)"""
        return self.state == "damaged" and bool(self.problems) and all(INDEX_ONLY.match(line) for line in self.problems)


def current(db_file: Path) -> Current:
    """지금 DB를 메모리로 뜬다(백업과 같은 스냅숏 — 남은 저널은 여는 순간 되감긴다). 검사를 통과하지 못하면 파일 바이트를 그대로 올려 본다"""
    if not db_file.exists():
        return Current("missing", sides=side_files(db_file))
    try:
        snap = backups.snapshot(db_file)
    except backups.BackupError as error:
        if error.kind == "missing_db":
            return Current("missing", sides=side_files(db_file))
        if error.kind == "busy_db":
            return Current("busy")
        if error.kind in ("db_check", "unreadable", "key"):
            return _loose(db_file, error.kind)
        raise RestoreError({"too_big": "지금 DB가 너무 큽니다(1GB 넘음). 복구 전 백업을 만들 수 없어 바꾸지 않았습니다.",
                            "unsupported": "이 PC의 SQLite가 백업 기능(serialize)을 지원하지 않습니다."}.get(error.kind, error.message)) from None
    if snap is None:
        return Current("empty", sides=side_files(db_file))
    data, _step = snap
    memory = sqlite3.connect(":memory:")
    _fill(memory, data)
    return Current("ok", db=memory, data=data)


def _loose(db_file: Path, kind: str) -> Current:
    """검사를 통과하지 못한 지금 DB — 파일 바이트를 그대로 메모리에 올린다. 표가 읽히면 상함(읽히는 표는 견주고 옮긴다), 아니면 못 읽음"""
    try:
        data = db_file.read_bytes()
    except OSError:
        raise RestoreError(f"지금 DB 파일을 읽지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {db_file}") from None
    sides = side_files(db_file)
    memory = sqlite3.connect(":memory:")
    try:
        _fill(memory, data)
        tables = memory.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    except sqlite3.DatabaseError:
        tables = 0
    if not tables:   # DB 파일 앞부분이 상했거나 DB가 아닌 파일
        memory.close()
        return Current("unreadable", data=data, sides=sides)
    try:
        problems = backups.integrity_problems(memory)
    except sqlite3.DatabaseError as error:
        problems = [f"DB 검사가 끝까지 돌지 못함({type(error).__name__})"]
    if kind == "key" and not problems:
        return Current("other_key", db=memory, data=data, sides=sides)
    return Current("damaged", db=memory, data=data, sides=sides, problems=problems)


def side_files(db_file: Path) -> list[Path]:
    return [side for side in (db_file.with_name(db_file.name + suffix) for suffix in SIDES) if side.exists()]


# ── 복구 전 백업 ─────────────────────────────────────────────

def seal_before(cur: Current, db_file: Path, when: datetime) -> tuple[Path | None, bool]:
    """바꿔 넣기 전에 지금 DB를 남긴다 — (파일, 되돌리기에 쓸 수 있나). '복구전' 파일은 앱이 지우지 않는다(backups.prune).
    when: 이 복구의 시각 — 파일의 만든 시각이자 홈 메모 머리의 시각(되돌리기가 이 복구의 메모를 알아본다, keep_memos)
    건강 → 그 스냅숏. 상함(옆 파일 없음) → 메모리 사본에 색인을 다시 만들어 DB 검사를 통과하면 그 사본(되돌리기에 쓸 수 있다).
    고쳐지지 않거나 못 읽거나 옆 파일이 남았으면 바이트 그대로 봉한 보관 파일(복구에는 쓰지 않는다 — 손으로 옮긴 평문 사본이 남지 않게).
    없거나 비었으면 남길 것이 없다"""
    folder = backups.folder_for(db_file)
    problem = folder_note(folder)
    if problem:
        raise RestoreError(f"복구 전 백업을 만들지 못해 바꾸지 않았습니다. {problem}")
    if cur.state == "ok":
        return _seal(folder, db_file, cur.data, {"step": step_of(cur.db), "kind": "pre-restore"}, when), True
    if cur.state == "damaged" and not cur.sides:
        fixed = repaired(cur.data)
        if fixed is not None:
            data, step = fixed
            return _seal(folder, db_file, data, {"step": step, "kind": "pre-restore", "repaired": True}, when), True
    parts = ([(db_file.name, cur.data)] if cur.data else []) + [(side.name, _read(side)) for side in cur.sides]
    if not parts:
        return None, False
    data = b"".join(chunk for _name, chunk in parts)
    return _seal(folder, db_file, data, {"step": None, "kind": RAW_KIND, "parts": [[name, len(chunk)] for name, chunk in parts]}, when), False


def seal_reindex(data: bytes, db_file: Path) -> Path:
    """--reindex 전 바이트 그대로 봉한 보관 파일 — 색인만 다시 만들어 잃는 기록이 없으니 날마다의 백업처럼 14일 뒤 솎는다(backups.prune)"""
    folder = backups.folder_for(db_file)
    problem = folder_note(folder)
    if problem:
        raise RestoreError(f"고치기 전 보관 파일을 만들지 못해 바꾸지 않았습니다. {problem}")
    return _seal(folder, db_file, data, {"step": None, "kind": backups.REINDEX_KIND, "parts": [[db_file.name, len(data)]]}, now_kst())


def undoable(cur: Current) -> bool:
    """복구한 뒤 되돌릴 수 있나(지금 DB를 복구에 쓸 수 있는 백업으로 남기나) — 못 읽거나, 옆 파일이 남았거나, 색인을 다시 만들어도
    검사를 통과하지 못하는 상한 DB면 바이트 그대로 봉한 보관 파일로만 남는다. 지금 DB가 없거나 비었으면 잃을 것이 없다"""
    if cur.state in ("unreadable",) or (cur.state == "damaged" and cur.sides):
        return False
    return cur.state != "damaged" or repaired(cur.data) is not None


def repaired(data: bytes) -> tuple[bytes, str | None] | None:
    """상한 DB 바이트의 메모리 사본에 색인을 다시 만들어 본다 — DB 검사를 통과하면 (그 바이트, 이행 단계), 아니면 None"""
    memory = sqlite3.connect(":memory:")
    try:
        _fill(memory, data)
        memory.execute("REINDEX")
        memory.commit()
        if backups.integrity_problems(memory):
            return None
        return backups._image(memory), step_of(memory)
    except sqlite3.DatabaseError:
        return None
    finally:
        memory.close()


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise RestoreError(f"DB 옆 파일을 읽지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {path}") from None


def _seal(folder: Path, db_file: Path, data: bytes, meta: dict, now: datetime) -> Path:
    meta = {"made": now.isoformat(), "db": db_file.name, "bytes": len(data), **meta}
    try:
        blob = backup_format.seal(data, meta)
    except backup_format.BackupFileError:
        raise RestoreError(f"복구 전 백업을 만들지 못해 바꾸지 않았습니다. {WRITE_NOTE['too_big']}.") from None
    try:
        return backups.write_sealed(folder, f"이음노트-복구전-{db_file.stem}-{now:%Y%m%d-%H%M%S}.inbak", blob, hashlib.sha256(data).digest(), db_file)
    except backups.BackupError as error:
        note = WRITE_NOTE.get(error.kind) or folder_note(folder) or error.message
        raise RestoreError(f"복구 전 백업을 만들지 못해 바꾸지 않았습니다. {note}: {folder}") from None


def folder_note(folder: Path) -> str | None:
    """백업 폴더 문제를 명령용 문장으로 — 문제없으면 None. 경로를 싣는다(드라이브 글자가 바뀐 USB를 알아보게)"""
    found = backups.folder_problem(folder)
    if found is None:
        return None
    kind, where = found
    if kind == "missing_drive":
        hint = "" if APP_ENV == "demo" else _drive_hint(folder)
        return f"백업 폴더가 보이지 않습니다(USB를 뺐거나 드라이브 글자가 바뀌었을 수 있습니다): {folder}\nUSB를 꽂고 같은 명령을 다시 하세요.{hint}"
    if kind == "refused":
        return f"백업 폴더가 {where} 안이라 쓰지 않습니다: {folder}"
    return f"백업 폴더를 열어 볼 수 없습니다(권한): {folder}"


def _drive_hint(folder: Path) -> str:
    """USB 드라이브 글자가 바뀐 날: 이 창에서만 새 경로를 넣는 명령 — 실제 폴더 경로에서 드라이브 글자만 바꿔 보인다"""
    text = str(folder)
    drive = text[:2].upper() if len(text) > 2 and text[1] == ":" else "E:"
    other = "F:" if drive != "F:" else "G:"
    example = other + text[2:] if text[1:2] == ":" else other + "\\이음노트백업"
    return (f"\n드라이브 글자가 바뀌었으면(예: {drive} → {other}) 이 창에서만 새 경로를 넣은 뒤 같은 명령을 다시 하세요: "
            f"$env:BACKUP_DIR='{example}'")


# ── 사람이 한 일은 되돌리지 않는다: 접속기록 · 알림 확인 · 순번 · 홈 메모 ──

def carry_audit(cur: sqlite3.Connection, new: sqlite3.Connection) -> int | None:
    """지금 DB의 접속기록 가운데 복구할 DB에 없는 줄을 지금 DB의 순서대로 옮겨 붙인다(결정 47 — 접속기록은 2년 보관) — 붙인 줄 수,
    지금 DB의 접속기록 표를 읽지 못하면 None(보관 파일에 남는다).
    같은 줄인지: 시각 · 행동 · 대상 종류 · 접속지 · detail('복구 전 기록' 머리를 뗀 것). 되돌리기(복구 전 파일로 다시 복구)에서
    이미 옮겨 붙였던 줄이 원래 줄과 짝을 이뤄 두 번 생기지 않게. 같은 줄이 여럿이면 수로 맞춘다.
    누구 · 대상 번호는 복구할 DB에서도 같은 것일 때만 그대로 — 아니면 비우고 머리에 적는다(번호는 복구 뒤 다른 사람 · 학생이 다시 받는다)"""
    columns = "created_at, counselor_id, action, target_type, target_id, ip, detail"
    try:
        rows = cur.execute(f"SELECT {columns} FROM audit_logs NOT INDEXED ORDER BY id").fetchall()
    except sqlite3.DatabaseError:
        return None
    email_of = _emails(cur, new)
    pool = defaultdict(list)
    for at, _who, action, kind, _target, ip, detail in new.execute(f"SELECT {columns} FROM audit_logs"):
        pool[(at, action, kind, ip)].append(_split(detail)[1])
    id_of = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    before, after = _identities(cur), _identities(new)
    moved = 0
    for at, who, action, kind, target, ip, detail in rows:
        notes, core = _split(detail)
        cores = pool[(at, action, kind, ip)]
        match = next((index for index, other in enumerate(cores) if _same(core, other)), None)
        if match is not None:
            cores.pop(match)
            continue
        who_now = None
        if who is not None:
            who_now = id_of.get(email_of.get(who))
            if who_now is None:
                notes.append(f"계정 {email_of.get(who, '#' + str(who))}")
        target_now = target
        if target is not None and kind == "counselor":
            target_now = id_of.get(email_of.get(target))
        elif target is not None and kind in IDENTITY:
            then, now = before.get((kind, target)), after.get((kind, target))
            target_now = target if now is not None and then in (None, now) else None
        if target is not None and target_now is None:
            notes.append(f"{kind} #{target} 없음")
        new.execute("INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (who_now, action, kind, target_now, ip, _marked(notes, core), at))
        moved += 1
    return moved


def _emails(cur: sqlite3.Connection, new: sqlite3.Connection) -> dict[int, str]:
    """지금 DB의 계정 번호 → 이메일. 상담사 표를 읽지 못하면 복구할 DB의 것 — 계정 번호는 복구해도 그대로다(계정을 지우는 길이 없다)"""
    try:
        return dict(cur.execute("SELECT id, email FROM counselors NOT INDEXED"))
    except sqlite3.DatabaseError:
        return dict(new.execute("SELECT id, email FROM counselors"))


def _split(detail: str | None) -> tuple[list[str], str | None]:
    """detail → (머리에 적어 둔 것들, 원래 detail) — 머리가 없으면 그대로"""
    if detail is None:
        return [], None
    found = MARKED.match(detail)
    if not found:
        return [], detail
    return [note for note in re.split(r" · |, ", found["notes"] or "") if note], found["core"]   # text-ok: 머리 안 나열은 지금 ', ', F18-e 전엔 ' · '


def _same(core: str | None, other: str | None) -> bool:
    """원래 detail이 같은가 — 옮겨 붙이며 200자에 맞춰 자른 것('…'로 끝남)은 앞부분이 같으면 같다(어느 쪽이 잘렸든)"""
    if core == other:
        return True
    if core is None or other is None:
        return False
    return (core.endswith("…") and other.startswith(core[:-1])) or (other.endswith("…") and core.startswith(other[:-1]))


def _marked(notes: list[str], core: str | None) -> str:
    head = MARK + (f"({', '.join(dict.fromkeys(notes))})" if notes else "")
    if core is None:
        return head[:DETAIL_MAX]
    room = DETAIL_MAX - len(head) - len(": ")
    if len(core) > room:
        core = core[: max(room - 1, 0)] + "…"
    return f"{head}: {core}"


def _identities(db: sqlite3.Connection) -> dict:
    """(대상 종류, 번호) → (만든 시각,) — 표가 없거나 읽히지 않으면 빈 것"""
    found = {}
    for kind, (table, column) in IDENTITY.items():
        try:
            for number, at in db.execute(f"SELECT id, {column} FROM {table} NOT INDEXED"):
                found[(kind, number)] = (at,)
        except sqlite3.DatabaseError:
            continue
    return found


def keep_acks(cur: sqlite3.Connection, new: sqlite3.Connection) -> int | None:
    """백업 뒤에 누른 알림 '확인하기'(누가 · 언제)를 복구한 DB에도 — 다시 누르면 첫 확인 시각이 복구 뒤로 바뀌니 되돌리지 않는다.
    같은 알림 = 번호와 만든 시각이 같다. 옮긴 수, 지금 DB의 알림 표를 읽지 못하면 None"""
    try:
        acked = cur.execute("SELECT id, created_at, acknowledged_by, acknowledged_at FROM risk_alerts NOT INDEXED WHERE acknowledged_at IS NOT NULL").fetchall()
    except sqlite3.DatabaseError:
        return None
    email_of = _emails(cur, new)
    id_of = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    kept = 0
    for number, at, who, when in acked:
        row = new.execute("SELECT created_at, acknowledged_at FROM risk_alerts WHERE id = ?", (number,)).fetchone()
        if row is None or row[0] != at or row[1] is not None:
            continue
        new.execute("UPDATE risk_alerts SET acknowledged_by = ?, acknowledged_at = ? WHERE id = ?", (id_of.get(email_of.get(who)), when, number))
        kept += 1
    return kept


def keep_memos(cur: sqlite3.Connection, new: sqlite3.Connection, skip: str | None = None) -> tuple[int, int, int] | None:
    """백업 뒤에 쓰거나 고친 홈 메모(상담사의 할 일 — 앞선 복구가 남긴 메모도)는 복구해도 그대로 — (옮긴 수, 계정이 없어 옮기지 못한 수,
    건너뛴 메모 수), 지금 DB의 메모 표를 읽지 못하면 None. 같은 메모: 번호와 만든 시각이 같다 — 아니면 만든 시각 · 주인 · 내용(암호문)이
    같은 것(앞선 복구가 옮겨 붙인 사본 — 되돌리기에서 두 번 생기지 않게).
    skip: 되돌리기일 때 그 복구가 남긴 메모의 머리('복구(시각)') — 되돌리면 기록이 돌아오므로 옮기지 않는다.
    복구한 DB에 없는 계정의 메모는 옮기지 못한다(그 계정은 로그인할 수 없다). 백업 뒤에 지운 메모는 복구하면 다시 나타난다(미리 보기가 알린다)"""
    try:
        rows = cur.execute("SELECT id, counselor_id, content, done_at, created_at FROM memos NOT INDEXED ORDER BY id").fetchall()
    except sqlite3.DatabaseError:
        return None
    email_of = _emails(cur, new)
    id_of = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    then = {number: (at, content, done) for number, at, content, done in new.execute("SELECT id, created_at, content, done_at FROM memos")}
    copies = {(at, owner, content): number for number, owner, content, at in new.execute("SELECT id, counselor_id, content, created_at FROM memos")}
    text = _memo_type()
    kept = lost = skipped = 0
    for number, who, content, done, at in rows:
        owner = id_of.get(email_of.get(who))
        if owner is None:
            lost += 1
            continue
        if skip is not None and _plain_starts(text, content, skip):
            skipped += 1
            continue
        old = then.get(number)
        same = number if old is not None and old[0] == at else copies.get((at, owner, content))
        if same is not None:
            if then[same][1:] != (content, done):
                new.execute("UPDATE memos SET content = ?, done_at = ? WHERE id = ?", (content, done, same))
                kept += 1
            continue
        new.execute("INSERT INTO memos (counselor_id, content, done_at, created_at) VALUES (?, ?, ?, ?)", (owner, content, done, at))
        kept += 1
    return kept, lost, skipped


def keep_sequences(cur: sqlite3.Connection | None, new: sqlite3.Connection, unknown: bool = False) -> None:
    """AUTOINCREMENT 표(검사 실시)의 순번을 지금 DB 이상으로 — 복구 뒤 새 검사가 사라진 검사 번호를 다시 받지 않게
    (결정 14: 열람 기록 · 검사 모드 탭이 번호로 가리킨다). 지금 DB가 있었는데 순번을 모르면(unknown — 못 읽음) SEQ_GAP만큼 띄운다.
    지금 DB가 없거나 비었으면(cur None, unknown 아님) 백업의 순번 그대로"""
    if cur is None and not unknown:
        return
    tables = [name for (name,) in new.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%AUTOINCREMENT%'")]
    for name in tables:
        row = new.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
        mine = row[0] if row else 0
        theirs = _seq_of(cur, name)
        target = max(mine, theirs) if theirs is not None else max(mine, new.execute(f"SELECT coalesce(max(id), 0) FROM {name}").fetchone()[0]) + SEQ_GAP
        if row is None:
            new.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, target))
        else:
            new.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = ?", (target, name))


def _seq_of(cur: sqlite3.Connection | None, name: str) -> int | None:
    """지금 DB의 순번 — 순번 표, 못 읽으면 그 표의 가장 큰 번호. 둘 다 못 읽으면 None"""
    if cur is None:
        return None
    try:
        row = cur.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
        if row is not None:
            return row[0]
    except sqlite3.DatabaseError:
        pass
    try:
        return cur.execute(f"SELECT coalesce(max(id), 0) FROM {name} NOT INDEXED").fetchone()[0]
    except sqlite3.DatabaseError:
        return None


def leave_memos(new: sqlite3.Connection, changes: Changes, when: datetime, made: str) -> dict[int, int]:
    """복구로 되돌아간 것을 담당 상담사의 홈 메모(체크 목록)에 학생마다 한 줄 — 터미널 목록은 창을 닫으면 사라진다. 상담사 번호 → 남긴 메모 수.
    메모는 그 상담사만 보고 암호화된다. 상담사는 이메일로 맞추고, 담당이 없거나 복구한 DB에 없는 계정이면 모든 상담사에게.
    그 상담사의 안 한 메모 맨 앞에 선다 — 홈은 안 한 메모를 만든 시각 순으로 세우니, 만든 시각을 가장 오래된 안 한 메모보다 앞으로 넣는다
    (홈은 메모의 시각을 보여 주지 않는다). 먼저 볼 학생 → 못 읽은 표 → 그 밖의 학생 → 다시 나타나기만 한 학생 → '새로 등록'만 있는 학생 순.
    made: 백업의 만든 시각(못 읽은 표 문장에 쓴다)"""
    content = _memo_type()
    ids = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    everyone = tuple(ids.values())
    stamp = f"복구({when:%m-%d %H:%M})"
    first: list[tuple[tuple, str]] = []
    rest: list[tuple[tuple, str]] = []
    back: list[tuple[tuple, str]] = []
    folded: dict[tuple, list] = defaultdict(list)
    for change in sorted(changes.students, key=lambda change: change.order):   # 먼저 볼 학생은 아래에서 앞으로(first)
        owners = (ids[change.email],) if change.email in ids else everyone
        if change.new_only:
            folded[owners].append(change)
        elif change.back_only:
            back.append((owners, f"{stamp}로 다시 나타난 기록, {change.line(after=True)}. 복구 뒤에 다시 적었다면 겹친 것을 지우세요."))
        else:
            (first if change.urgent else rest).append((owners, f"{stamp}로 되돌아간 기록, {change.line(after=True)}. 다시 맞춘 뒤 체크하세요."))
    if changes.unread:
        names = ", ".join(changes.unread_names)
        first.append((everyone, f"{stamp} 때 지금 DB의 {names} 표를 읽지 못했습니다. 백업({made}) 뒤에 생긴 {names} 기록은 확인하지 못했으니, "
                                "그 뒤에 적은 것은 다시 적으세요."))
    for owners, group in folded.items():
        named = f"({', '.join(f'{change.seat} {change.name}' for change in group)})" if len(group) <= FOLD else ""
        back.append((owners, f"{stamp}로 되돌아간 기록, 백업 뒤에 등록한 학생 {len(group)}명{named}이 명단에서 빠졌습니다. "
                             "필요한 학생이면 다시 등록하세요(잘못 올린 명단이었다면 그대로 두면 됩니다)."))
    texts: dict[int, list[str]] = defaultdict(list)
    for owners, line in first + rest + back:
        for owner in owners:
            texts[owner].append(line if len(line) <= MEMO_MAX else line[: MEMO_MAX - 1] + "…")
    for owner, lines in texts.items():
        oldest = new.execute("SELECT min(created_at) FROM memos WHERE counselor_id = ? AND done_at IS NULL", (owner,)).fetchone()[0]
        for index, line in enumerate(lines):
            new.execute("INSERT INTO memos (counselor_id, content, created_at) VALUES (?, ?, datetime(coalesce(?, CURRENT_TIMESTAMP), ?))",
                        (owner, content.process_bind_param(line, None), oldest, f"-{len(lines) - index} seconds"))
    return {owner: len(lines) for owner, lines in texts.items()}


def _memo_type():
    from ..check_encryption import encrypted_columns   # 모델의 암호 칸 — 늦게 불러 순환을 피한다

    return {f"{table}.{column}": column_type for table, column, column_type in encrypted_columns()}["memos.content"]


def _plain_starts(column_type, value, head: str) -> bool:
    try:
        return str(column_type.process_result_value(value, None)).startswith(head)
    except DecryptError:
        return False


def note_restore(new: sqlite3.Connection, detail: str, ip: str | None = None) -> None:
    """복구한 DB에 restore_db 한 줄(상담사 계정 비움 · 대상 db · 누가는 detail의 OS 계정, 어디서는 SSH 접속지) — 바꿔 넣기와 함께 한 번에 들어간다.
    서버는 켜질 때 가장 새 이 줄의 시각을 읽어, 그 전에 연 화면의 요청을 거절한다(restore_mark)"""
    new.execute("INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) "
                "VALUES (NULL, 'restore_db', 'db', NULL, ?, ?, CURRENT_TIMESTAMP)", (ip, detail[:DETAIL_MAX]))


# ── 바꿔 넣기 · 다시 검사 · 색인 다시 만들기 ─────────────────────

def swap_in_place(new: sqlite3.Connection, db_file: Path) -> None:
    """읽히는 지금 DB 안에 쓴다(SQLite 백업 API) — 한 트랜잭션이라 쓰다 멈추면 원래대로. 상한 페이지 위에도 쓴다(1번 페이지가 멀쩡하면).
    다른 프로그램이 DB를 쥐고 있으면 SWAP_SECONDS 뒤 그만둔다(지금 DB는 그대로)"""
    new.commit()   # 옮겨 붙인 줄까지 확정 — 쓰는 중인 연결은 백업 API의 원본이 되지 못한다(BUSY)
    deadline = time.monotonic() + SWAP_SECONDS

    def progress(status, _remaining, _total):
        # 다 쓴 단계(SQLITE_DONE)에도 불린다 — 그때는 이미 바뀌었으니 멈추지 않는다('그대로'라고 하며 복구 전 파일을 지우게 된다)
        if status != sqlite3.SQLITE_DONE and time.monotonic() > deadline:
            raise _Deadline

    try:
        with closing(backups._connect(db_file, timeout=2)) as target:
            new.backup(target, pages=-1, progress=progress, sleep=0.25)
    except _Deadline:
        raise Untouched("다른 프로그램이 DB를 열고 있습니다(DB 보기 프로그램 등). 닫고 같은 명령을 다시 하세요. 지금 DB는 그대로입니다.") from None


def unchanged(cur: Current, db_file: Path) -> bool:
    """바꿔 넣다 멈춘 뒤 지금 DB가 정말 그대로인가 — 봉해 둔 바이트와 같을 때만 참(아니면 복구 전 파일을 지우지 않는다)"""
    try:
        now = backups.snapshot(db_file) if cur.state == "ok" else (db_file.read_bytes(), None)
    except (backups.BackupError, OSError):
        return False
    return now is not None and now[0] == cur.data


def swap_new(new: sqlite3.Connection, db_file: Path, remove: list[Path]) -> None:
    """없거나 못 읽는 DB 자리에: 남은 저널 등을 먼저 지우고(새 DB에 되감기면 섞인다 — 미리 보관 파일에 봉해 두었다)
    옆 임시 파일에 다 쓴 뒤 이름을 바꿔 넣는다. 서버는 잠금을 잡기 전엔 DB 파일을 열지 않는다(main.lifespan)"""
    new.commit()
    for path in remove:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            raise RestoreError(f"DB 옆 파일을 지우지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {path}") from None
    temp = temp_file(db_file)
    try:
        write_db(new, temp)
        os.replace(temp, db_file)
    except PermissionError:
        raise RestoreError(f"DB 파일을 바꾸지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {db_file}") from None
    finally:
        remove_temp(temp)


def check_restored(db_file: Path, head: str | None) -> None:
    """바꾼 뒤 그 파일을 다시 열어 DB 검사 · 이행 단계(head를 주면) · 서버 시작 검사(F5-1b) — 서버가 서는 DB인가"""
    from ..check_encryption import startup_check

    with closing(backups._connect(db_file, timeout=5)) as db:
        if backups.integrity_problems(db):
            raise RestoreError("바꾼 DB에 이상이 있습니다(DB 검사).")
        if head is not None and step_of(db) != head:
            raise RestoreError(f"바꾼 DB의 이행 단계가 {head}가 아닙니다.")
    engine = create_engine(URL.create("sqlite", database=str(db_file)))   # 경로를 주소로 다시 읽지 않는다('#' · '%'가 든 폴더)
    try:
        with engine.connect() as connection:
            startup_check(connection)
    except RuntimeError as error:
        raise RestoreError(f"바꾼 DB가 서버 시작 검사를 통과하지 못했습니다: {str(error).splitlines()[0]}") from None
    finally:
        engine.dispose()


def reindex_file(db_file: Path) -> None:
    """지금 DB의 색인을 다시 만든다(표의 줄은 그대로) — 같은 값이 둘인 줄 등으로 실패하면 지금 DB는 그대로"""
    try:
        with closing(backups._connect(db_file, timeout=5)) as db, db:
            _secure(db)
            db.execute("REINDEX")
    except sqlite3.DatabaseError as error:
        reason = str(error) if isinstance(error, sqlite3.IntegrityError) else type(error).__name__   # 'UNIQUE constraint failed: 표.칸' — 값은 없다
        raise RestoreError(f"색인을 다시 만들지 못했습니다({reason}). 지금 DB는 그대로입니다. 백업으로 복구하세요. 백업 목록:\n"
                           "    " + _list_command()) from None


# ── 임시 파일 · 작은 도우미 ───────────────────────────────────

def temp_file(db_file: Path) -> Path:
    """이행 · 바꿔 넣기에 쓰는 임시 DB — DB와 같은 폴더(같은 디스크 · 같은 보호), 이름이 *.db라 git에 오르지 않는다.
    프로세스 번호를 붙인다 — 서버를 켠 채 돌린 미리 보기가 도는 복구의 임시 파일을 건드리지 않게"""
    return db_file.with_name(f"{db_file.stem}-복구중-{os.getpid()}.db")


def remove_stale(db_file: Path) -> None:
    """죽은 복구가 남긴 임시 파일(평문 DB 사본)을 지운다 — 한 시간 넘은 것만(다른 프로세스가 쓰는 중인 것은 건드리지 않게)"""
    for item in db_file.parent.glob(f"{db_file.stem}-복구중-*.db*"):
        try:
            if time.time() - item.stat().st_mtime > backups.TEMP_MAX_AGE:
                item.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            left_behind.append(item)


def leftovers(db_file: Path) -> list[Path]:
    """다른 프로세스(죽었거나 아직 도는 미리 보기)가 남긴 임시 DB 사본 — 이 프로세스의 것은 빼고. 명령 끝 · 서버 시작에 한 줄씩 알린다"""
    mine = temp_file(db_file).name
    return sorted(item for item in db_file.parent.glob(f"{db_file.stem}-복구중-*.db*") if not item.name.startswith(mine))


def write_db(source: sqlite3.Connection, path: Path) -> None:
    """메모리 DB → 새 파일(0600 — 리눅스에선 서비스 계정만). 지난 복구가 남긴 것은 먼저 지운다"""
    if remove_temp(path):
        raise RestoreError(f"지난 복구가 남긴 임시 파일을 지우지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {path}")
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    with closing(sqlite3.connect(path)) as target:
        source.backup(target)


def read_db(path: Path) -> sqlite3.Connection:
    memory = sqlite3.connect(":memory:")
    with closing(backups._connect(path, timeout=5)) as source:
        source.backup(memory)
    _secure(memory)
    return memory


def remove_temp(path: Path) -> list[Path]:
    """임시 DB와 그 저널을 지운다 — 지우지 못한 것(평문 사본) 목록. 명령이 끝에 한 줄씩 알린다(left_behind)"""
    left = []
    for item in [path] + [path.with_name(path.name + suffix) for suffix in SIDES]:
        try:
            item.unlink(missing_ok=True)
        except OSError:
            left.append(item)
    left_behind.extend(item for item in left if item not in left_behind)
    return left


def _fill(memory: sqlite3.Connection, data: bytes) -> None:
    """메모리 DB에 DB 바이트를 올린다 — 복구가 고치는 메모리 DB는 모두 여기로(secure_delete를 켠다)"""
    memory.deserialize(data)
    _secure(memory)


def _secure(db: sqlite3.Connection) -> None:
    """지우거나 고친 값을 빈 페이지에 남기지 않는다(앱 연결과 같다, database.py) — deserialize · backup이 이 설정을 끄므로 그 뒤에 켠다"""
    db.execute("PRAGMA secure_delete=ON")


def _list_command() -> str:
    from ..check_encryption import command

    return command("app.restore")


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
