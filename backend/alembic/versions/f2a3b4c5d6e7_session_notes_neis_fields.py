"""session_notes: 나이스 칸 — 방법(method) · 걸린 시간(minutes) · 상담구분(neis_type, 암호화) · 나이스 한 줄(neis_line, 암호화) ·
그날의 자리(school_year · grade · class_no) (F9-a, 결정 37 · 38)

새 암호 칸은 sa.Text()로 선언한다(이행 e1f2a3b4c5d6의 관례 — 값은 'enc:v1:…' 글자). 상담구분은 값 칸(결정 32)이라 비어 있음도 암호문이어야 한다 —
있던 일지마다 '없음'을 암호화해 넣는다(서버 시작 검사가 값 칸의 NULL을 '암호화 안 됨'으로 본다). 줄마다 새로 암호화한다(같은 값도 매번 다른 암호문).
그날의 자리: 학년도는 그 일지의 상담 일시에서, 학년 · 반은 그 학년도가 학생의 지금 학년도와 같을 때만 지금 자리로(지난 학년도 일지는 비워 둔다 —
진급한 자리를 거짓으로 적지 않게). 라우터(routers/notes.seat_of_the_day)와 같은 규칙.
다시 돌려도 안전하다(e1f2a3b4c5d6의 관례): 없는 칸만 더하고, 아직 빈 줄만 채운다 — 채우다 멈춰도 같은 명령으로 이어진다(SQLite의 ALTER는 바로 확정된다).
키는 앱 설정의 DATA_KEY — 없으면 env.py가 불러올 때 멈추고, 이 DB를 암호화한 키가 아니면 아무것도 바꾸기 전에 멈춘다(다른 키로 쓴 '없음'이 섞이면
서버가 '일부 칸이 손상'이라고 할 뿐 길을 못 찾는다).

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-10-31

"""
from datetime import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core import crypto   # 암호화 함수만 쓴다 — 모델(ORM)은 쓰지 않는다(이행 관례)
from app.core.clock import school_year_of

# revision identifiers, used by Alembic.
revision: str = 'f2a3b4c5d6e7'
down_revision: Union[str, Sequence[str], None] = 'e1f2a3b4c5d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEIS_TYPE_AAD = "session_notes.neis_type"
NEIS_TYPE_BLOCK = 64   # 모델의 EncryptedValue 채움 크기와 같게('컴퓨터 및 스마트폰 과사용'까지 한 크기 — 시험이 비교한다)
ADDED = (
    ("method", sa.Column("method", sa.String(length=12), nullable=False, server_default="in_person")),   # 있던 일지는 대면으로(추측하지 않는다 — README에 적음)
    ("minutes", sa.Column("minutes", sa.Integer(), nullable=True)),        # 있던 일지는 비어 있다 — 내보내기의 '채울 줄'
    ("neis_type", sa.Column("neis_type", sa.Text(), nullable=True)),       # 암호 칸(값)
    ("neis_line", sa.Column("neis_line", sa.Text(), nullable=True)),       # 암호 칸(자유 글) — 비어 있으면 NULL 그대로
    ("school_year", sa.Column("school_year", sa.Integer(), nullable=True)),
    ("grade", sa.Column("grade", sa.Integer(), nullable=True)),
    ("class_no", sa.Column("class_no", sa.Integer(), nullable=True)),
)
# 이 DB를 암호화한 키인지 볼 암호문 하나 — 이 가운데 먼저 찾은 것
PROBES = (("session_notes", "content"), ("cases", "risk_level"), ("students", "suicide_risk"), ("memos", "content"))


def upgrade() -> None:
    conn = op.get_bind()
    _check_key(conn)   # 아무것도 바꾸기 전에
    existing = {column["name"] for column in sa.inspect(conn).get_columns("session_notes")}
    for name, column in ADDED:
        if name not in existing:
            op.add_column("session_notes", column)

    rows = conn.execute(sa.text(
        "SELECT n.id, n.held_at, s.school_year, s.grade, s.class_no FROM session_notes n "
        "LEFT JOIN cases c ON c.id = n.case_id LEFT JOIN students s ON s.id = c.student_id WHERE n.neis_type IS NULL ORDER BY n.id"
    )).fetchall()
    for note_id, held_at, school_year, grade, class_no in rows:
        year = _school_year(held_at)
        same_year = year is not None and year == school_year
        conn.execute(sa.text("UPDATE session_notes SET neis_type = :token, school_year = :year, grade = :grade, class_no = :class_no WHERE id = :id"),
                     {"token": crypto.encrypt(crypto.pack(None, NEIS_TYPE_BLOCK), NEIS_TYPE_AAD), "id": note_id,
                      "year": year, "grade": grade if same_year else None, "class_no": class_no if same_year else None})


def downgrade() -> None:
    # 나이스 칸은 F9-a에서 처음 생긴 것 — 내리면 그 뒤에 적은 상담구분 · 한 줄 · 시간이 사라진다(시험 · 문제 해결용). 있는 칸만 지운다
    conn = op.get_bind()
    existing = {column["name"] for column in sa.inspect(conn).get_columns("session_notes")}
    with op.batch_alter_table("session_notes") as batch:
        for name, _column in ADDED:
            if name in existing:
                batch.drop_column(name)


def _check_key(conn) -> None:
    """이 DB의 암호문 하나를 이 키로 풀어 본다 — 안 풀리면 아무것도 바꾸지 않고 멈춘다(오류 문장엔 값이 없다). 암호문이 하나도 없는 DB(빈 DB)는 통과"""
    for table, column in PROBES:
        token = conn.execute(sa.text(f"SELECT {column} FROM {table} WHERE {column} LIKE 'enc:v1:%' LIMIT 1")).scalar()
        if token is None:
            continue
        try:
            crypto.decrypt(token, f"{table}.{column}")
        except crypto.DecryptError:
            raise RuntimeError(f"풀 수 없는 암호문({table}.{column}) — .env의 DATA_KEY가 이 DB를 암호화할 때의 키인지 확인하세요. 아무것도 바꾸지 않았습니다.") from None
        return


def _school_year(held_at) -> int | None:
    """일지의 학년도 — 상담 일시('2026-05-12 14:00:00' 글자)에서. 못 읽으면 None(자리를 채우지 않는다)"""
    try:
        return school_year_of(datetime.fromisoformat(str(held_at)[:19]).date())
    except (TypeError, ValueError):
        return None
