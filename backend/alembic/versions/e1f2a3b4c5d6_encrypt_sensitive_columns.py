"""encrypt sensitive columns — 학생 기록 칸 16개를 칸마다 암호화 (AES-256-GCM 'enc:v1:', F5-1b · 결정 25 · 31 · 32 · 35)

칸의 DB 선언(VARCHAR · BOOLEAN · INTEGER · JSON)은 그대로 두고 값만 암호문 글자로 바꾼다 — 표를 다시 만들지 않고 UPDATE만이라 한 트랜잭션:
하나라도 못 바꾸면 아무것도 바뀌지 않는다(SQLite는 칸 선언과 상관없이 글자를 그대로 담는다). alembic check는 env.py가 이 칸들의 타입 비교를 뺀다.
앞으로 손으로 쓰는 이행에서 새 암호 칸은 sa.Text()로 선언한다.

순서: ① 파일 정리(VACUUM) — 잠금 · 빈 디스크 문제를 아무것도 바꾸기 전에 만난다 ② 쓰기 잠금 ③ 모든 값을 먼저 읽어 바꿀 값을 만든다(검사)
④ 바꾸기 ⑤ 다시 파일 정리 — 바꾼 칸의 옛 평문 조각까지 파일에서 없앤다(이행 연결은 secure_delete도 켠다, env.py).
키는 앱 설정의 DATA_KEY — 없으면 env.py가 불러올 때 멈춘다(아무것도 안 바뀜). 이미 암호문인 값은 풀어 보고 되면 그대로 두고(다시 돌려도 안전),
안 풀리면 멈춘다. 오류 문장엔 표.칸 · 행 번호만 — 값은 싣지 않는다.
되돌리기(downgrade)는 푼 값을 옛 모양(글자 · JSON 글자 · 0/1 · 정수) 그대로 돌려놓는다 — 시험 · 문제 해결용이고, 되돌린 DB는 평문이다.
SQLite 전용 — PostgreSQL로 옮길 때 이 칸들을 TEXT로 바꾸는 이행과 함께 다시 쓴다.

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-10-29
"""
import json
import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core import crypto   # 암호화 함수만 쓴다 — 모델(ORM)은 쓰지 않는다(이행 관례: 칸 목록은 아래에 고정)

# revision identifiers, used by Alembic.
revision: str = 'e1f2a3b4c5d6'
down_revision: Union[str, Sequence[str], None] = 'd0e1f2a3b4c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXT, JSON = "text", "json"
# 이행 시점의 암호 칸 — 이 파일에 고정한다(모델이 나중에 바뀌어도 이 이행이 하는 일은 그대로). models.py의 칸 타입과 같아야 한다(시험이 비교한다).
# 값 칸(결정 32)은 (값 타입, 채움 크기, 비울 수 있나, 넘으면 늘리나) — core/encrypted_types.EncryptedValue와 같은 뜻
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
    ("schedule_items", "title", TEXT),   # 결정 35 — 학생 없는 일정의 이름에도 학생 이름이 들어갈 수 있다
    ("students", "concern_group", (str, 16, True, False)),
    ("students", "suicide_risk", (bool, 16, False, False)),
    ("external_results", "summary", TEXT),
    ("external_results", "scores", JSON),
]
JSON_BLOCK = 256   # core/encrypted_types.JSON_BLOCK과 같게(시험이 비교한다)
SHOWN = 20         # 오류 문장에 보이는 문제 줄 수
_BAD = object()    # 읽을 수 없다는 표시 — 어떤 값과도 같지 않다


def upgrade() -> None:
    conn = op.get_bind()
    _sqlite_only(conn)
    print(f"칸 암호화 이행 · 대상 DB: {_db_path(conn)}", flush=True)   # 어느 DB인지 눈으로 확인하게(경로만, 값은 없음). 출력 줄엔 긴 줄표를 쓰지 않는다(아래 _db_path)
    _vacuum("파일 정리(VACUUM)를 시작하지 못해 아무것도 바꾸지 않았습니다 — 이 DB를 연 다른 프로그램(켜 둔 서버 · DB 보기 도구)을 닫고 "
            "빈 디스크(DB 크기만큼)를 확인한 뒤 같은 명령을 다시 돌리세요.")
    _lock(conn)
    plans, problems = [], []
    for table, column, kind in COLUMNS:   # ③ 바꾸기 전에 전부 읽어 검사한다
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
        _refuse("암호화할 수 없는 값이 있어 멈췄습니다. '풀 수 없는 암호문'이면 .env의 DATA_KEY가 이 DB를 암호화할 때의 키가 아닙니다", problems)
    changed = _write(conn, plans)
    _vacuum("암호화는 저장됐지만 마지막 파일 정리(VACUUM)에서 멈췄습니다 — 이 DB를 연 다른 프로그램을 닫고 같은 명령을 다시 돌리세요"
            "(이미 암호문인 값은 그대로 두므로 두 번 암호화되지 않습니다).")   # ⑤ 블록에 들어가며 ④를 먼저 확정한다
    print(f"암호화한 값 {changed}개 (칸 {len(COLUMNS)}개)", flush=True)


def downgrade() -> None:
    conn = op.get_bind()
    _sqlite_only(conn)
    print(f"칸 암호화 되돌리기(평문으로) · 대상 DB: {_db_path(conn)}", flush=True)
    _lock(conn)
    plans, problems = [], []
    for table, column, kind in COLUMNS:   # 모든 암호문을 먼저 풀어 본다 — 하나라도 안 되면(키가 다름) 아무것도 바꾸지 않는다
        aad = f"{table}.{column}"
        updates = []
        for row_id, value in conn.execute(sa.text(f"SELECT id, {column} FROM {table}")):
            if not crypto.is_token(value):
                continue   # 비어 있음 · 이행 뒤 원문 SQL로 넣은 평문(예: suicide_risk의 DB 기본값 0)은 그대로 둔다
            plain = _open(kind, value, aad)
            if plain is _BAD:
                problems.append(f"{aad} id {row_id}: 풀 수 없는 암호문")
            else:
                updates.append({"v": int(plain) if type(plain) is bool else plain, "id": row_id})   # True/False → 옛 BOOLEAN 칸의 1/0
        plans.append((table, column, updates))
    if problems:
        _refuse("풀 수 없는 암호문이 있어 되돌리지 않았습니다 — .env의 DATA_KEY가 이 DB를 암호화할 때의 키인지 확인하세요", problems)
    changed = _write(conn, plans)
    print(f"평문으로 되돌린 값 {changed}개", flush=True)


def _seal(kind, value, aad: str):
    """지금 값 하나 → (암호문, None) · 바꿀 것 없음 (None, None) · 바꿀 수 없음 (None, 까닭). 까닭엔 값을 싣지 않는다."""
    if crypto.is_token(value):   # 이미 암호문(다시 돌릴 때 · 마지막 정리 전에 끊겼을 때) — 이 키로 풀리면 그대로
        return None, (None if _open(kind, value, aad) is not _BAD else "풀 수 없는 암호문")
    if kind == TEXT or kind == JSON:
        if value is None:
            return None, None   # 비어 있음은 NULL 그대로 — 빈 실시 지우기가 SQL로 'responses IS NULL'을 본다
        if not isinstance(value, str):
            return None, f"글자가 아닌 값({type(value).__name__})"
        if kind == TEXT:
            return crypto.encrypt(value.encode("utf-8"), aad), None
        if not _is_json(value):
            return None, "JSON이 아닌 글자"
        return crypto.encrypt(crypto.pad(value.encode("utf-8"), JSON_BLOCK), aad), None   # 옛 JSON 칸의 글자 그대로 — 되돌리면 바이트까지 같다
    value_type, block, nullable, grow = kind
    if value is None and not nullable:
        return None, "비어 있으면 안 되는 칸"
    plain = None if value is None else _plain_value(value_type, value)
    if plain is _BAD:
        return None, f"{value_type.__name__}로 읽을 수 없는 값({type(value).__name__})"
    try:
        return crypto.encrypt(crypto.pack(plain, block, grow=grow), aad), None   # 비어 있음(None)도 암호문 — '관심군 아님'이 NULL로 보이지 않게
    except ValueError:
        return None, f"채움 크기({block}바이트)보다 긴 값"


def _plain_value(value_type: type, value):
    """옛 칸에서 읽은 값 → 값 칸이 쓰는 파이썬 값. SQLite는 BOOLEAN을 0/1 정수로 담는다(원문 SQL이면 '0' 글자일 수도)."""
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
    """암호문 하나 → 옛 모양의 값(글자 · JSON 글자 · 파이썬 값). 풀 수 없거나 모양이 다르면 _BAD — 예외는 이 안에서 끝낸다."""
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
            text = data.decode("utf-8").rstrip(" ")   # 채운 공백만 뗀다 — json.dumps의 글자는 공백으로 끝나지 않는다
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
    """④ 칸마다 executemany 한 번 — 바꾼 값 수를 돌려준다"""
    for table, column, updates in plans:
        if updates:
            conn.execute(sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :id"), updates)
    return sum(len(updates) for _table, _column, updates in plans)


def _lock(conn) -> None:
    """② 제자리 UPDATE 한 줄로 트랜잭션과 쓰기 잠금을 먼저 잡는다 — pysqlite는 SELECT 앞에선 트랜잭션을 열지 않아서,
    읽기와 쓰기 사이에 다른 연결(켜 둔 서버)이 쓴 값을 옛 값의 암호문으로 덮을 수 있다"""
    conn.execute(sa.text("UPDATE alembic_version SET version_num = version_num"))


def _vacuum(when_failed: str) -> None:
    """파일 정리(VACUUM) — 지우거나 고친 값의 옛 조각까지 파일에서 없앤다. 트랜잭션 안에선 돌지 않아 autocommit 블록에서(블록이 앞의 바꾸기를 먼저 확정한다)."""
    failed = False
    with op.get_context().autocommit_block():
        try:
            op.execute("VACUUM")
        except sa.exc.OperationalError:   # 잠금(다른 프로그램이 DB를 열어 둠) · 빈 디스크 부족
            failed = True
    if failed:
        raise RuntimeError(when_failed)   # except 밖에서 — 영어 원인 대신 할 일을 말한다


def _refuse(what: str, problems: list[str]) -> None:
    more = f" 외 {len(problems) - SHOWN}건" if len(problems) > SHOWN else ""
    raise RuntimeError(f"{what} — 아무것도 바꾸지 않았습니다(값은 싣지 않음): " + "; ".join(problems[:SHOWN]) + more)


def _sqlite_only(conn) -> None:
    if conn.dialect.name != "sqlite":
        raise RuntimeError("SQLite 전용 이행입니다 — PostgreSQL로 옮길 때 이 칸들을 TEXT로 바꾸는 이행과 함께 다시 씁니다.")


def _db_path(conn) -> str:
    """출력 줄의 글자는 윈도 한국어 기본 인코딩(cp949)에 있는 것만 — 출력을 파일로 돌리면(> 결과.txt) cp949로 쓰는데, 긴 줄표처럼
    없는 글자가 있으면 print가 멈춘다(암호화를 저장한 뒤라면 이행 단계 기록 전에). 오류 문장(예외)은 파이썬이 없는 글자를 바꿔 찍어(backslashreplace) 멈추지 않는다"""
    return os.path.abspath(conn.engine.url.database or "")
