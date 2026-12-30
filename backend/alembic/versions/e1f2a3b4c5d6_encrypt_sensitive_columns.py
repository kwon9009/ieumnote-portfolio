"""학생 기록 16칸 암호화(AES-256-GCM)

칸의 타입은 그대로 두고 값만 암호문으로 바꾼다. 한 트랜잭션이라 하나라도 실패하면 아무것도 바뀌지 않는다.
앞뒤로 VACUUM을 실행해 파일에 남은 평문까지 지운다. 이미 암호문인 값은 건너뛰므로 다시 실행해도 된다.
오류 문구에는 칸과 줄 번호만 넣고 값은 넣지 않는다.
downgrade하면 평문으로 돌아간다(테스트와 문제 해결용). SQLite 전용이다.

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-10-29
"""

import json
import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core import crypto

# revision identifiers, used by Alembic.
revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, Sequence[str], None] = "d0e1f2a3b4c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXT, JSON = "text", "json"
# 이 마이그레이션에서 암호화하는 칸. 모델이 바뀌어도 그대로 둔다
# (값 타입, 블록 크기, NULL 허용, 길면 블록을 늘리는지)는 EncryptedValue의 인자와 같다
COLUMNS = [
    ("session_notes", "content", TEXT),
    ("session_notes", "next_plan", TEXT),
    ("cases", "summary", TEXT),
    ("cases", "risk_level", (str, 16, False, False)),
    ("assessment_runs", "responses", JSON),
    ("assessment_runs", "total_score", (int, 16, True, False)),
    ("assessment_runs", "band_label", (str, 160, True, True)),
    ("assessment_runs", "crisis_flag", (bool, 16, False, False)),
    ("risk_alerts", "detail", (str, 512, False, True)),
    ("memos", "content", TEXT),
    ("schedule_items", "note", TEXT),
    ("schedule_items", "title", TEXT),  # 학생 이름이 들어갈 수 있다
    ("students", "concern_group", (str, 16, True, False)),
    ("students", "suicide_risk", (bool, 16, False, False)),
    ("external_results", "summary", TEXT),
    ("external_results", "scores", JSON),
]
JSON_BLOCK = 256  # core/encrypted_types.JSON_BLOCK과 같은 값
SHOWN = 20  # 오류 문구에 적는 줄의 수
_BAD = object()  # 읽을 수 없는 값


def upgrade() -> None:
    conn = op.get_bind()
    _sqlite_only(conn)
    print(f"학생 기록 암호화, 대상 DB: {_db_path(conn)}", flush=True)
    _vacuum(
        "파일 정리(VACUUM)를 시작하지 못해 아무것도 바꾸지 않았습니다. 이 DB를 연 다른 프로그램을 닫고 "
        "디스크에 DB 크기만큼 여유가 있는지 확인한 뒤 다시 실행하세요."
    )
    _lock(conn)
    plans, problems = [], []
    for table, column, kind in COLUMNS:  # 바꾸기 전에 모두 읽어 확인한다
        aad = f"{table}.{column}"
        updates = []
        for row_id, value in conn.execute(sa.text(f"SELECT id, {column} FROM {table}")):
            sealed, why = _seal(kind, value, aad)
            if why:
                problems.append(f"{aad} id {row_id}: {why}")
            elif sealed is not None:
                updates.append({"v": sealed, "id": row_id})
        plans.append((table, column, updates))
    if problems:
        _refuse(
            "암호화할 수 없는 값이 있어 멈췄습니다. '풀 수 없는 암호문'이면 .env의 DATA_KEY가 이 DB를 암호화할 때의 키가 아닙니다",
            problems,
        )
    changed = _write(conn, plans)
    _vacuum(
        "암호화는 저장됐지만 마지막 파일 정리(VACUUM)에서 멈췄습니다. 이 DB를 연 다른 프로그램을 닫고 다시 실행하세요"
        "(이미 암호문인 값은 그대로 두므로 두 번 암호화되지 않습니다)."
    )
    print(f"암호화한 값 {changed}개 (칸 {len(COLUMNS)}개)", flush=True)


def downgrade() -> None:
    conn = op.get_bind()
    _sqlite_only(conn)
    print(f"학생 기록 암호화 되돌리기, 대상 DB: {_db_path(conn)}", flush=True)
    _lock(conn)
    plans, problems = [], []
    for table, column, kind in COLUMNS:  # 하나라도 풀 수 없으면 아무것도 바꾸지 않는다
        aad = f"{table}.{column}"
        updates = []
        for row_id, value in conn.execute(sa.text(f"SELECT id, {column} FROM {table}")):
            if not crypto.is_token(value):
                continue  # NULL이거나 평문으로 들어간 DB 기본값
            plain = _open(kind, value, aad)
            if plain is _BAD:
                problems.append(f"{aad} id {row_id}: 풀 수 없는 암호문")
            else:
                # BOOLEAN 칸에는 0이나 1을 넣는다
                updates.append({"v": int(plain) if type(plain) is bool else plain, "id": row_id})
        plans.append((table, column, updates))
    if problems:
        _refuse(
            "풀 수 없는 암호문이 있어 되돌리지 않았습니다. .env의 DATA_KEY가 이 DB를 암호화할 때의 키인지 확인하세요",
            problems,
        )
    changed = _write(conn, plans)
    print(f"평문으로 되돌린 값 {changed}개", flush=True)


def _seal(kind, value, aad: str):
    """값 하나를 암호화한다. (암호문, 오류)를 돌려주고, 바꿀 것이 없으면 둘 다 None이다."""
    if crypto.is_token(value):  # 이미 암호문이면 풀리는지만 확인한다
        return None, (None if _open(kind, value, aad) is not _BAD else "풀 수 없는 암호문")
    if kind == TEXT or kind == JSON:
        if value is None:
            return None, None  # 빈 실시를 지우는 SQL이 NULL을 찾는다
        if not isinstance(value, str):
            return None, f"글자가 아닌 값({type(value).__name__})"
        if kind == TEXT:
            return crypto.encrypt(value.encode("utf-8"), aad), None
        if not _is_json(value):
            return None, "JSON이 아닌 글자"
        return crypto.encrypt(crypto.pad(value.encode("utf-8"), JSON_BLOCK), aad), None
    value_type, block, nullable, grow = kind
    if value is None and not nullable:
        return None, "비어 있으면 안 되는 칸"
    plain = None if value is None else _plain_value(value_type, value)
    if plain is _BAD:
        return None, f"{value_type.__name__}로 읽을 수 없는 값({type(value).__name__})"
    try:
        # 값이 없다는 것도 드러나지 않게 None도 암호화한다
        return crypto.encrypt(crypto.pack(plain, block, grow=grow), aad), None
    except ValueError:
        return None, f"채움 크기({block}바이트)보다 긴 값"


def _plain_value(value_type: type, value):
    """DB에서 읽은 값을 파이썬 값으로 바꾼다. SQLite의 BOOLEAN은 0이나 1이다."""
    if value_type is bool:
        if type(value) is int and value in (0, 1):
            return value == 1
        if value in ("0", "1"):
            return value == "1"
        return _BAD
    if value_type is int:
        return value if type(value) is int else _BAD
    return value if isinstance(value, str) else _BAD


def _open(kind, token: str, aad: str):
    """암호문을 풀어 원래 형식의 값으로 돌려준다. 풀 수 없으면 _BAD."""
    try:
        data = crypto.decrypt(token, aad)
    except crypto.DecryptError:
        return _BAD
    if kind == TEXT:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return _BAD
    if kind == JSON:
        try:
            text = data.decode("utf-8").rstrip(" ")  # 블록 크기에 맞춰 채운 공백
        except UnicodeDecodeError:
            return _BAD
        return text if _is_json(text) else _BAD
    value_type, _block, nullable, _grow = kind
    try:
        value = crypto.unpack(data)
    except ValueError:
        return _BAD
    return value if (value is None and nullable) or type(value) is value_type else _BAD


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _write(conn, plans) -> int:
    """바꾼 값의 수를 돌려준다."""
    for table, column, updates in plans:
        if updates:
            conn.execute(sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :id"), updates)
    return sum(len(updates) for _table, _column, updates in plans)


def _lock(conn) -> None:
    """쓰기 잠금을 먼저 얻는다.

    pysqlite는 SELECT에서 트랜잭션을 시작하지 않아, 읽고 쓰는 사이에 다른 연결이 값을 바꿀 수 있다.
    """
    conn.execute(sa.text("UPDATE alembic_version SET version_num = version_num"))


def _vacuum(when_failed: str) -> None:
    """트랜잭션 안에서는 VACUUM을 실행할 수 없어 autocommit 블록을 쓴다."""
    failed = False
    with op.get_context().autocommit_block():
        try:
            op.execute("VACUUM")
        except sa.exc.OperationalError:  # 다른 프로그램이 DB를 쓰는 중이거나 디스크가 부족하다
            failed = True
    if failed:
        raise RuntimeError(when_failed)


def _refuse(what: str, problems: list[str]) -> None:
    more = f" 외 {len(problems) - SHOWN}건" if len(problems) > SHOWN else ""
    raise RuntimeError(f"{what}. 아무것도 바꾸지 않았습니다: " + "; ".join(problems[:SHOWN]) + more)


def _sqlite_only(conn) -> None:
    if conn.dialect.name != "sqlite":
        raise RuntimeError("SQLite에서만 실행할 수 있습니다.")


def _db_path(conn) -> str:
    return os.path.abspath(conn.engine.url.database or "")
