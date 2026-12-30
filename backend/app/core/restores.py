"""DB 복원. 명령은 app/restore.py, 백업 형식은 backup_format.py에 있다.

- 백업을 메모리에 풀어 검사하고, 예전 구조면 마이그레이션한 뒤 모든 암호화 칸이 풀리는지 확인한다.
- DB를 바꾸기 전에 지금 DB를 '복구전' 파일로 남긴다.
- 접속기록, 알림 확인, 메모처럼 사람이 한 일은 되돌리지 않고 복원한 DB로 옮긴다.
- 읽을 수 있는 DB는 SQLite 백업 API로 덮어쓴다. 중간에 멈추면 원래대로 돌아간다.
- 인덱스만 손상됐으면 복원하지 않고 인덱스를 다시 만든다.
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
SWAP_SECONDS = 60  # 다른 프로그램이 DB를 쓰고 있을 때 기다리는 시간
SEQ_GAP = 1000  # 지금 DB의 순번을 읽지 못하면 이만큼 띄운다. 사라진 번호를 다시 쓰지 않기 위해서다
MEMO_MAX = 500
MARK = "복구 전 기록"  # 옮긴 접속기록의 detail 앞에 붙인다
MARKED = re.compile(rf"^복구 전 기록(?:\((?P<notes>[^)]*)\))?(?:(?:{backups.OLD_JOIN}|: )(?P<core>.*))?$", re.S)
DETAIL_MAX = 200
RAW_KIND = "pre-restore-raw"  # 손상된 DB를 그대로 보관한 파일. 복원에는 쓰지 않는다
NOT_FOR_RESTORE = (RAW_KIND, backups.REINDEX_KIND)
SIDES = ("-journal", "-wal", "-shm")  # 새 DB에 옛 저널이 적용되지 않도록 함께 지운다
# integrity_check가 인덱스 문제만 말하는가
INDEX_ONLY = re.compile(r"^(row \d+ missing from index |wrong # of entries in index |non-unique entry in index )")
# 접속기록의 대상이 복원한 DB에서도 같은 것인지 만든 시각으로 확인한다. 번호는 다시 쓰일 수 있다
IDENTITY = {
    "case": ("cases", "opened_at"),
    "run": ("assessment_runs", "started_at"),
    "student": ("students", "created_at"),
    "note": ("session_notes", "created_at"),
}
WRITE_NOTE = {
    "disk": "백업 폴더의 디스크 공간이 모자랍니다",
    "write": "백업 폴더에 쓸 수 없습니다",
    "verify": "쓴 파일을 다시 열어 보지 못했습니다(디스크, USB 상태를 확인하세요)",
    "too_big": "DB가 너무 큽니다(1GB 넘음)",
}
left_behind: list[Path] = []  # 지우지 못한 임시 파일. 명령이 끝날 때 알린다


class RestoreError(Exception):
    """복원을 멈춘 이유. 담당자가 읽는 문장이다."""


class Untouched(RestoreError):
    """DB를 바꾸기 전에 멈췄다. 지금 DB는 그대로다."""


class _Deadline(Exception):
    pass


@dataclass
class Opened:
    meta: dict
    db: sqlite3.Connection  # 복원할 내용 (메모리 DB)
    size: int


def open_backup(path: Path) -> Opened:
    """백업 파일을 메모리 DB로 연다. 형식, 키, 손상 여부를 확인한다."""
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
    """(최신 마이그레이션, 코드가 아는 마이그레이션들)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    heads = script.get_heads()
    if len(heads) != 1:
        raise RestoreError(
            f"코드의 마이그레이션 단계가 하나가 아닙니다({', '.join(heads)}). 코드를 최신으로 받은 뒤 다시 하세요."
        )
    return heads[0], {revision.revision for revision in script.walk_revisions()}


def step_of(db: sqlite3.Connection) -> str | None:
    """DB의 마이그레이션 번호."""
    try:
        if not _has_table(db, "alembic_version"):
            return None
        rows = db.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.DatabaseError:
        return None
    return rows[0][0] if len(rows) == 1 else None


def bring_to_head(opened: Opened, db_file: Path) -> tuple[str, str]:
    """예전 구조의 백업을 최신 마이그레이션까지 올린다."""
    head, known = code_head()
    step = step_of(opened.db)
    if step == head:
        return head, "지금 코드와 같음"
    if step is None:
        raise RestoreError("이 백업에는 마이그레이션 단계가 없습니다. 이 백업은 쓰지 말고 다른 백업을 고르세요.")
    if step not in known:
        raise RestoreError(
            f"지금 코드가 모르는 마이그레이션 단계({step})의 백업입니다. 코드를 그 판 이상으로 받은 뒤 다시 하세요."
        )
    temp = temp_file(db_file)
    try:
        write_db(opened.db, temp)
        done = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "DATABASE_URL": f"sqlite:///{temp.as_posix()}", "PYTHONUTF8": "1"},
        )
        if done.returncode != 0:
            tail = [line for line in (done.stderr + done.stdout).splitlines() if line.strip()][-4:]
            raise RestoreError(
                "백업의 마이그레이션 단계를 올리지 못했습니다. 지금 DB는 그대로입니다.\n"
                + "\n".join("    " + line for line in tail)
            )
        upgraded = read_db(temp)
    finally:
        remove_temp(temp)
    opened.db.close()
    opened.db = upgraded
    if step_of(upgraded) != head:
        raise RestoreError(f"마이그레이션 단계를 올렸는데 {head}가 아닙니다. 이 백업은 쓰지 말고 다른 백업을 고르세요.")
    return head, f"{step} → {head}(지금 코드에 맞춰 올림)"


def value_problems(db: sqlite3.Connection) -> tuple[int, list[str]]:
    """모든 암호화 칸을 지금 키로 풀어 보고, 풀리지 않는 것을 돌려준다."""
    from ..check_encryption import encrypted_columns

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


@dataclass
class Current:
    state: str  # ok | damaged | other_key | unreadable | missing | empty | busy
    db: sqlite3.Connection | None = None  # 메모리 사본. 손상됐으면 읽을 수 있는 테이블만 쓴다
    data: bytes = b""
    sides: list[Path] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # integrity_check가 찾은 문제

    @property
    def index_only(self) -> bool:
        """인덱스만 손상됐는가. 그러면 다시 만들어 고칠 수 있다."""
        return self.state == "damaged" and bool(self.problems) and all(INDEX_ONLY.match(line) for line in self.problems)


def current(db_file: Path) -> Current:
    """지금 DB를 메모리로 읽고 상태를 판단한다."""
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
        raise RestoreError(
            {
                "too_big": "지금 DB가 너무 큽니다(1GB 넘음). 복구 전 백업을 만들 수 없어 바꾸지 않았습니다.",
                "unsupported": "이 PC의 SQLite가 백업 기능(serialize)을 지원하지 않습니다.",
            }.get(error.kind, error.message)
        ) from None
    if snap is None:
        return Current("empty", sides=side_files(db_file))
    data, _step = snap
    memory = sqlite3.connect(":memory:")
    _fill(memory, data)
    return Current("ok", db=memory, data=data)


def _loose(db_file: Path, kind: str) -> Current:
    """검사를 통과하지 못한 DB를 읽을 수 있는 만큼 읽는다."""
    try:
        data = db_file.read_bytes()
    except OSError:
        raise RestoreError(
            f"지금 DB 파일을 읽지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {db_file}"
        ) from None
    sides = side_files(db_file)
    memory = sqlite3.connect(":memory:")
    try:
        _fill(memory, data)
        tables = memory.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    except sqlite3.DatabaseError:
        tables = 0
    if not tables:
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


def seal_before(cur: Current, db_file: Path, when: datetime) -> tuple[Path | None, bool]:
    """바꾸기 전에 지금 DB를 '복구전' 파일로 남긴다. (파일, 이 파일로 되돌릴 수 있는가)를 돌려준다."""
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
    return _seal(
        folder,
        db_file,
        data,
        {"step": None, "kind": RAW_KIND, "parts": [[name, len(chunk)] for name, chunk in parts]},
        when,
    ), False


def seal_reindex(data: bytes, db_file: Path) -> Path:
    """인덱스를 다시 만들기 전의 DB를 보관한다."""
    folder = backups.folder_for(db_file)
    problem = folder_note(folder)
    if problem:
        raise RestoreError(f"고치기 전 보관 파일을 만들지 못해 바꾸지 않았습니다. {problem}")
    return _seal(
        folder,
        db_file,
        data,
        {"step": None, "kind": backups.REINDEX_KIND, "parts": [[db_file.name, len(data)]]},
        now_kst(),
    )


def undoable(cur: Current) -> bool:
    """복원한 뒤에 다시 되돌릴 수 있는가."""
    if cur.state in ("unreadable",) or (cur.state == "damaged" and cur.sides):
        return False
    return cur.state != "damaged" or repaired(cur.data) is not None


def repaired(data: bytes) -> tuple[bytes, str | None] | None:
    """손상된 DB의 사본에서 인덱스를 다시 만들어 본다. 고쳐지지 않으면 None."""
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
        raise RestoreError(
            f"DB 옆 파일을 읽지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {path}"
        ) from None


def _seal(folder: Path, db_file: Path, data: bytes, meta: dict, now: datetime) -> Path:
    meta = {"made": now.isoformat(), "db": db_file.name, "bytes": len(data), **meta}
    try:
        blob = backup_format.seal(data, meta)
    except backup_format.BackupFileError:
        raise RestoreError(f"복구 전 백업을 만들지 못해 바꾸지 않았습니다. {WRITE_NOTE['too_big']}.") from None
    try:
        return backups.write_sealed(
            folder,
            f"이음노트-복구전-{db_file.stem}-{now:%Y%m%d-%H%M%S}.inbak",
            blob,
            hashlib.sha256(data).digest(),
            db_file,
        )
    except backups.BackupError as error:
        note = WRITE_NOTE.get(error.kind) or folder_note(folder) or error.message
        raise RestoreError(f"복구 전 백업을 만들지 못해 바꾸지 않았습니다. {note}: {folder}") from None


def folder_note(folder: Path) -> str | None:
    """백업 폴더 문제를 명령줄용 문장으로 바꾼다."""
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
    """USB의 드라이브 문자가 바뀌었을 때의 안내."""
    text = str(folder)
    drive = text[:2].upper() if len(text) > 2 and text[1] == ":" else "E:"
    other = "F:" if drive != "F:" else "G:"
    example = other + text[2:] if text[1:2] == ":" else other + "\\이음노트백업"
    return (
        f"\n드라이브 글자가 바뀌었으면(예: {drive} → {other}) 이 창에서만 새 경로를 넣은 뒤 같은 명령을 다시 하세요: "
        f"$env:BACKUP_DIR='{example}'"
    )


def carry_audit(cur: sqlite3.Connection, new: sqlite3.Connection) -> int | None:
    """복원할 DB에 없는 접속기록을 지금 DB에서 옮긴다. 접속기록은 2년 동안 보관해야 한다.

    대상이 복원한 DB에서도 같은 것일 때만 번호를 그대로 두고, 아니면 비운다.
    """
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
        new.execute(
            "INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (who_now, action, kind, target_now, ip, _marked(notes, core), at),
        )
        moved += 1
    return moved


def _emails(cur: sqlite3.Connection, new: sqlite3.Connection) -> dict[int, str]:
    """계정 번호별 이메일."""
    try:
        return dict(cur.execute("SELECT id, email FROM counselors NOT INDEXED"))
    except sqlite3.DatabaseError:
        return dict(new.execute("SELECT id, email FROM counselors"))


def _split(detail: str | None) -> tuple[list[str], str | None]:
    """detail을 (앞에 붙인 표시, 원래 내용)으로 나눈다."""
    if detail is None:
        return [], None
    found = MARKED.match(detail)
    if not found:
        return [], detail
    notes = re.split(f"{backups.OLD_JOIN}|, ", found["notes"] or "")
    return [note for note in notes if note], found["core"]


def _same(core: str | None, other: str | None) -> bool:
    """원래 내용이 같은가."""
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
    """(대상 종류, 번호)별 만든 시각."""
    found = {}
    for kind, (table, column) in IDENTITY.items():
        try:
            for number, at in db.execute(f"SELECT id, {column} FROM {table} NOT INDEXED"):
                found[(kind, number)] = (at,)
        except sqlite3.DatabaseError:
            continue
    return found


def keep_acks(cur: sqlite3.Connection, new: sqlite3.Connection) -> int | None:
    """백업한 뒤에 확인한 알림을 복원한 DB에도 확인한 것으로 남긴다."""
    try:
        acked = cur.execute(
            "SELECT id, created_at, acknowledged_by, acknowledged_at FROM risk_alerts NOT INDEXED WHERE acknowledged_at IS NOT NULL"
        ).fetchall()
    except sqlite3.DatabaseError:
        return None
    email_of = _emails(cur, new)
    id_of = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    kept = 0
    for number, at, who, when in acked:
        row = new.execute("SELECT created_at, acknowledged_at FROM risk_alerts WHERE id = ?", (number,)).fetchone()
        if row is None or row[0] != at or row[1] is not None:
            continue
        new.execute(
            "UPDATE risk_alerts SET acknowledged_by = ?, acknowledged_at = ? WHERE id = ?",
            (id_of.get(email_of.get(who)), when, number),
        )
        kept += 1
    return kept


def keep_memos(
    cur: sqlite3.Connection, new: sqlite3.Connection, skip: str | None = None
) -> tuple[int, int, int] | None:
    """백업한 뒤에 쓰거나 고친 메모를 복원한 DB로 옮긴다.

    (옮긴 수, 계정이 없어 옮기지 못한 수, 건너뛴 수). 메모 테이블을 읽지 못하면 None.
    """
    try:
        rows = cur.execute(
            "SELECT id, counselor_id, content, done_at, created_at FROM memos NOT INDEXED ORDER BY id"
        ).fetchall()
    except sqlite3.DatabaseError:
        return None
    email_of = _emails(cur, new)
    id_of = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    then = {
        number: (at, content, done)
        for number, at, content, done in new.execute("SELECT id, created_at, content, done_at FROM memos")
    }
    copies = {
        (at, owner, content): number
        for number, owner, content, at in new.execute("SELECT id, counselor_id, content, created_at FROM memos")
    }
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
        new.execute(
            "INSERT INTO memos (counselor_id, content, done_at, created_at) VALUES (?, ?, ?, ?)",
            (owner, content, done, at),
        )
        kept += 1
    return kept, lost, skipped


def keep_sequences(cur: sqlite3.Connection | None, new: sqlite3.Connection, unknown: bool = False) -> None:
    """검사 번호가 다시 쓰이지 않도록 AUTOINCREMENT 순번을 지금 DB보다 뒤로 맞춘다."""
    if cur is None and not unknown:
        return
    tables = [
        name
        for (name,) in new.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%AUTOINCREMENT%'")
    ]
    for name in tables:
        row = new.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
        mine = row[0] if row else 0
        theirs = _seq_of(cur, name)
        target = (
            max(mine, theirs)
            if theirs is not None
            else max(mine, new.execute(f"SELECT coalesce(max(id), 0) FROM {name}").fetchone()[0]) + SEQ_GAP
        )
        if row is None:
            new.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, target))
        else:
            new.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = ?", (target, name))


def _seq_of(cur: sqlite3.Connection | None, name: str) -> int | None:
    """지금 DB의 순번. 알 수 없으면 None."""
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
    """되돌아간 기록을 담당 상담사의 메모에 학생별로 한 줄씩 남긴다."""
    content = _memo_type()
    ids = {email: number for number, email in new.execute("SELECT id, email FROM counselors")}
    everyone = tuple(ids.values())
    stamp = f"복구({when:%m-%d %H:%M})"
    first: list[tuple[tuple, str]] = []
    rest: list[tuple[tuple, str]] = []
    back: list[tuple[tuple, str]] = []
    folded: dict[tuple, list] = defaultdict(list)
    for change in sorted(changes.students, key=lambda change: change.order):
        owners = (ids[change.email],) if change.email in ids else everyone
        if change.new_only:
            folded[owners].append(change)
        elif change.back_only:
            back.append(
                (
                    owners,
                    f"{stamp}로 다시 나타난 기록, {change.line(after=True)}. 복구 뒤에 다시 적었다면 겹친 것을 지우세요.",
                )
            )
        else:
            (first if change.urgent else rest).append(
                (owners, f"{stamp}로 되돌아간 기록, {change.line(after=True)}. 다시 맞춘 뒤 체크하세요.")
            )
    if changes.unread:
        names = ", ".join(changes.unread_names)
        first.append(
            (
                everyone,
                f"{stamp} 때 지금 DB의 {names} 표를 읽지 못했습니다. 백업({made}) 뒤에 생긴 {names} 기록은 확인하지 못했으니, "
                "그 뒤에 적은 것은 다시 적으세요.",
            )
        )
    for owners, group in folded.items():
        named = f"({', '.join(f'{change.seat} {change.name}' for change in group)})" if len(group) <= FOLD else ""
        back.append(
            (
                owners,
                f"{stamp}로 되돌아간 기록, 백업 뒤에 등록한 학생 {len(group)}명{named}이 명단에서 빠졌습니다. "
                "필요한 학생이면 다시 등록하세요(잘못 올린 명단이었다면 그대로 두면 됩니다).",
            )
        )
    texts: dict[int, list[str]] = defaultdict(list)
    for owners, line in first + rest + back:
        for owner in owners:
            texts[owner].append(line if len(line) <= MEMO_MAX else line[: MEMO_MAX - 1] + "…")
    for owner, lines in texts.items():
        oldest = new.execute(
            "SELECT min(created_at) FROM memos WHERE counselor_id = ? AND done_at IS NULL", (owner,)
        ).fetchone()[0]
        for index, line in enumerate(lines):
            new.execute(
                "INSERT INTO memos (counselor_id, content, created_at) VALUES (?, ?, datetime(coalesce(?, CURRENT_TIMESTAMP), ?))",
                (owner, content.process_bind_param(line, None), oldest, f"-{len(lines) - index} seconds"),
            )
    return {owner: len(lines) for owner, lines in texts.items()}


def _memo_type():
    from ..check_encryption import encrypted_columns

    return {f"{table}.{column}": column_type for table, column, column_type in encrypted_columns()}["memos.content"]


def _plain_starts(column_type, value, head: str) -> bool:
    try:
        return str(column_type.process_result_value(value, None)).startswith(head)
    except DecryptError:
        return False


def note_restore(new: sqlite3.Connection, detail: str, ip: str | None = None) -> None:
    """복원했다는 접속기록을 남긴다."""
    new.execute(
        "INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, detail, created_at) "
        "VALUES (NULL, 'restore_db', 'db', NULL, ?, ?, CURRENT_TIMESTAMP)",
        (ip, detail[:DETAIL_MAX]),
    )


def swap_in_place(new: sqlite3.Connection, db_file: Path) -> None:
    """지금 DB 파일 안에 SQLite 백업 API로 덮어쓴다."""
    new.commit()  # 커밋하지 않은 연결은 백업 API의 원본으로 쓸 수 없다
    deadline = time.monotonic() + SWAP_SECONDS

    def progress(status, _remaining, _total):
        # 복사가 끝난 단계(SQLITE_DONE)에도 불린다. 이미 바뀐 뒤이므로 멈추지 않는다
        if status != sqlite3.SQLITE_DONE and time.monotonic() > deadline:
            raise _Deadline

    try:
        with closing(backups._connect(db_file, timeout=2)) as target:
            new.backup(target, pages=-1, progress=progress, sleep=0.25)
    except _Deadline:
        raise Untouched(
            "다른 프로그램이 DB를 열고 있습니다(DB 보기 프로그램 등). 닫고 같은 명령을 다시 하세요. 지금 DB는 그대로입니다."
        ) from None


def unchanged(cur: Current, db_file: Path) -> bool:
    """바꾸다가 멈춘 뒤 지금 DB가 정말 그대로인지 확인한다."""
    try:
        now = backups.snapshot(db_file) if cur.state == "ok" else (db_file.read_bytes(), None)
    except (backups.BackupError, OSError):
        return False
    return now is not None and now[0] == cur.data


def swap_new(new: sqlite3.Connection, db_file: Path, remove: list[Path]) -> None:
    """DB가 없거나 읽을 수 없을 때, 임시 파일에 다 쓴 뒤 이름을 바꿔 넣는다."""
    new.commit()
    for path in remove:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            raise RestoreError(
                f"DB 옆 파일을 지우지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {path}"
            ) from None
    temp = temp_file(db_file)
    try:
        write_db(new, temp)
        os.replace(temp, db_file)
    except PermissionError:
        raise RestoreError(
            f"DB 파일을 바꾸지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {db_file}"
        ) from None
    finally:
        remove_temp(temp)


def check_restored(db_file: Path, head: str | None) -> None:
    """바꾼 파일을 다시 열어 확인한다."""
    from ..check_encryption import startup_check

    with closing(backups._connect(db_file, timeout=5)) as db:
        if backups.integrity_problems(db):
            raise RestoreError("바꾼 DB에 이상이 있습니다(DB 검사).")
        if head is not None and step_of(db) != head:
            raise RestoreError(f"바꾼 DB의 마이그레이션 단계가 {head}가 아닙니다.")
    engine = create_engine(URL.create("sqlite", database=str(db_file)))
    try:
        with engine.connect() as connection:
            startup_check(connection)
    except RuntimeError as error:
        raise RestoreError(f"바꾼 DB가 서버 시작 검사를 통과하지 못했습니다: {str(error).splitlines()[0]}") from None
    finally:
        engine.dispose()


def reindex_file(db_file: Path) -> None:
    """인덱스를 다시 만든다. 테이블의 내용은 그대로다."""
    try:
        with closing(backups._connect(db_file, timeout=5)) as db, db:
            _secure(db)
            db.execute("REINDEX")
    except sqlite3.DatabaseError as error:
        reason = str(error) if isinstance(error, sqlite3.IntegrityError) else type(error).__name__
        raise RestoreError(
            f"색인을 다시 만들지 못했습니다({reason}). 지금 DB는 그대로입니다. 백업으로 복구하세요. 백업 목록:\n"
            "    " + _list_command()
        ) from None


def temp_file(db_file: Path) -> Path:
    """마이그레이션과 교체에 쓰는 임시 DB."""
    return db_file.with_name(f"{db_file.stem}-복구중-{os.getpid()}.db")


def remove_stale(db_file: Path) -> None:
    """이전 복원이 남긴 임시 파일(평문 DB)을 지운다."""
    for item in db_file.parent.glob(f"{db_file.stem}-복구중-*.db*"):
        try:
            if time.time() - item.stat().st_mtime > backups.TEMP_MAX_AGE:
                item.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            left_behind.append(item)


def leftovers(db_file: Path) -> list[Path]:
    """다른 프로세스가 남긴 임시 DB들."""
    mine = temp_file(db_file).name
    return sorted(
        item for item in db_file.parent.glob(f"{db_file.stem}-복구중-*.db*") if not item.name.startswith(mine)
    )


def write_db(source: sqlite3.Connection, path: Path) -> None:
    """메모리 DB를 새 파일로 쓴다. 권한은 0600."""
    if remove_temp(path):
        raise RestoreError(
            f"지난 복구가 남긴 임시 파일을 지우지 못했습니다. 다른 프로그램이 열고 있으면 닫고 같은 명령을 다시 하세요: {path}"
        )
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
    """임시 DB와 저널을 지운다."""
    left = []
    for item in [path] + [path.with_name(path.name + suffix) for suffix in SIDES]:
        try:
            item.unlink(missing_ok=True)
        except OSError:
            left.append(item)
    left_behind.extend(item for item in left if item not in left_behind)
    return left


def _fill(memory: sqlite3.Connection, data: bytes) -> None:
    """DB 바이트를 메모리 DB에 올린다."""
    memory.deserialize(data)
    _secure(memory)


def _secure(db: sqlite3.Connection) -> None:
    """지운 값이 빈 페이지에 남지 않도록 secure_delete를 켠다."""
    db.execute("PRAGMA secure_delete=ON")


def _list_command() -> str:
    from ..check_encryption import command

    return command("app.restore")


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
