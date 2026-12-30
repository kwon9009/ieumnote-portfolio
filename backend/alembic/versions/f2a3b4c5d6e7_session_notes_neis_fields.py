"""session_notes에 나이스 칸 추가

상담 방법, 시간, 상담구분, 상담내용과 그날의 자리(학년도, 학년, 반).
이미 있는 일지의 자리는 학생의 지금 학년도와 같은 학년도에 쓴 일지만 채운다.
다시 실행해도 빈 줄만 채운다. DATA_KEY가 이 DB의 키가 아니면 바꾸기 전에 멈춘다.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-10-31
"""

from datetime import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core import crypto
from app.core.clock import school_year_of

# revision identifiers, used by Alembic.
revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, Sequence[str], None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEIS_TYPE_AAD = "session_notes.neis_type"
NEIS_TYPE_BLOCK = 64  # models.py의 블록 크기와 같은 값
ADDED = (
    # 이미 있는 일지는 대면으로 둔다
    ("method", sa.Column("method", sa.String(length=12), nullable=False, server_default="in_person")),
    ("minutes", sa.Column("minutes", sa.Integer(), nullable=True)),
    ("neis_type", sa.Column("neis_type", sa.Text(), nullable=True)),  # 암호화
    ("neis_line", sa.Column("neis_line", sa.Text(), nullable=True)),  # 암호화
    ("school_year", sa.Column("school_year", sa.Integer(), nullable=True)),
    ("grade", sa.Column("grade", sa.Integer(), nullable=True)),
    ("class_no", sa.Column("class_no", sa.Integer(), nullable=True)),
)
# DATA_KEY를 확인할 때 풀어 볼 칸
PROBES = (("session_notes", "content"), ("cases", "risk_level"), ("students", "suicide_risk"), ("memos", "content"))


def upgrade() -> None:
    conn = op.get_bind()
    _check_key(conn)
    existing = {column["name"] for column in sa.inspect(conn).get_columns("session_notes")}
    for name, column in ADDED:
        if name not in existing:
            op.add_column("session_notes", column)

    rows = conn.execute(
        sa.text(
            "SELECT n.id, n.held_at, s.school_year, s.grade, s.class_no FROM session_notes n "
            "LEFT JOIN cases c ON c.id = n.case_id LEFT JOIN students s ON s.id = c.student_id WHERE n.neis_type IS NULL ORDER BY n.id"
        )
    ).fetchall()
    for note_id, held_at, school_year, grade, class_no in rows:
        year = _school_year(held_at)
        same_year = year is not None and year == school_year
        conn.execute(
            sa.text(
                "UPDATE session_notes SET neis_type = :token, school_year = :year, grade = :grade, class_no = :class_no WHERE id = :id"
            ),
            {
                "token": crypto.encrypt(crypto.pack(None, NEIS_TYPE_BLOCK), NEIS_TYPE_AAD),
                "id": note_id,
                "year": year,
                "grade": grade if same_year else None,
                "class_no": class_no if same_year else None,
            },
        )


def downgrade() -> None:
    # 여기에 적은 값은 downgrade하면 사라진다(테스트와 문제 해결용)
    conn = op.get_bind()
    existing = {column["name"] for column in sa.inspect(conn).get_columns("session_notes")}
    with op.batch_alter_table("session_notes") as batch:
        for name, _column in ADDED:
            if name in existing:
                batch.drop_column(name)


def _check_key(conn) -> None:
    """DB의 암호문 하나를 풀어 DATA_KEY가 맞는지 확인한다. 암호문이 없으면 통과한다."""
    for table, column in PROBES:
        token = conn.execute(sa.text(f"SELECT {column} FROM {table} WHERE {column} LIKE 'enc:v1:%' LIMIT 1")).scalar()
        if token is None:
            continue
        try:
            crypto.decrypt(token, f"{table}.{column}")
        except crypto.DecryptError:
            raise RuntimeError(
                f"풀 수 없는 암호문이 있어 아무것도 바꾸지 않았습니다({table}.{column}). .env의 DATA_KEY가 이 DB를 암호화할 때의 키인지 확인하세요."
            ) from None
        return


def _school_year(held_at) -> int | None:
    """상담 일시('2026-05-12 14:00:00')의 학년도. 읽을 수 없으면 None."""
    try:
        return school_year_of(datetime.fromisoformat(str(held_at)[:19]).date())
    except (TypeError, ValueError):
        return None
