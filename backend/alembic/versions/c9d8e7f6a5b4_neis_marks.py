"""나이스 내보내기 표시 (F9-b, 결정 39 · 56): session_notes · schedule_items에 상담제목(neis_title)과 올린 시각(neis_uploaded_at),
counselors에 상담관리대장 '결재 올림'까지의 날짜(ledger_until).

상담제목 '날짜_번호'(20261029_1)는 파일을 만들 때 한 번 매기고 고정한다(파일과 DB가 같은 번호). 올린 시각은 상담사가 '나이스에 올렸음'을 누를 때 —
내려받기만으로는 찍지 않는다(업로드가 실패할 수 있다). 셋 다 평문: 번호 · 시각 · 날짜뿐이고 '아직 안 올린 줄'을 SQL로 걸러야 한다.
값을 채우는 줄이 없으므로(새 칸은 전부 비어 있음) 키 검사 · 채우기가 없다. 없는 칸만 더해 다시 돌려도 안전하다.

Revision ID: c9d8e7f6a5b4
Revises: b8c7d6e5f4a3
Create Date: 2026-11-03

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c9d8e7f6a5b4'
down_revision: Union[str, Sequence[str], None] = 'b8c7d6e5f4a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADDED = {
    "session_notes": (
        ("neis_title", sa.Column("neis_title", sa.String(length=12), nullable=True)),       # 나이스 상담제목 '20261029_1' — 파일을 만들 때 매김
        ("neis_uploaded_at", sa.Column("neis_uploaded_at", sa.DateTime(), nullable=True)),  # '나이스에 올렸음'을 누른 시각
    ),
    "schedule_items": (
        ("neis_title", sa.Column("neis_title", sa.String(length=12), nullable=True)),
        ("neis_uploaded_at", sa.Column("neis_uploaded_at", sa.DateTime(), nullable=True)),
    ),
    "counselors": (
        ("ledger_until", sa.Column("ledger_until", sa.Date(), nullable=True)),              # 상담관리대장을 '결재 올림'한 기간의 끝 — 다음 대장은 그 다음 날부터
    ),
}


def upgrade() -> None:
    conn = op.get_bind()
    for table, columns in ADDED.items():
        existing = {column["name"] for column in sa.inspect(conn).get_columns(table)}
        for name, column in columns:
            if name not in existing:
                op.add_column(table, column)


def downgrade() -> None:
    conn = op.get_bind()
    for table, columns in ADDED.items():
        existing = {column["name"] for column in sa.inspect(conn).get_columns(table)}
        with op.batch_alter_table(table) as batch:   # SQLite는 칸 지우기를 표 다시 만들기로 한다 (세 표 모두 AUTOINCREMENT가 아니다)
            for name, _column in columns:
                if name in existing:
                    batch.drop_column(name)
