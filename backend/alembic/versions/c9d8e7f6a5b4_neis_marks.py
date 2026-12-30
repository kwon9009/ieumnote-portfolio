"""나이스 업로드 표시 칸 추가

상담제목(neis_title), 올린 시각(neis_uploaded_at), 상담관리대장의 결재를 올린 날짜(ledger_until).
상담제목은 파일을 만들 때 한 번 매기고 바꾸지 않는다.

Revision ID: c9d8e7f6a5b4
Revises: b8c7d6e5f4a3
Create Date: 2026-11-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c9d8e7f6a5b4"
down_revision: Union[str, Sequence[str], None] = "b8c7d6e5f4a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADDED = {
    "session_notes": (
        ("neis_title", sa.Column("neis_title", sa.String(length=12), nullable=True)),  # 예: 20261029_1
        # 상담사가 업로드 완료로 표시한 시각
        ("neis_uploaded_at", sa.Column("neis_uploaded_at", sa.DateTime(), nullable=True)),
    ),
    "schedule_items": (
        ("neis_title", sa.Column("neis_title", sa.String(length=12), nullable=True)),
        ("neis_uploaded_at", sa.Column("neis_uploaded_at", sa.DateTime(), nullable=True)),
    ),
    "counselors": (
        ("ledger_until", sa.Column("ledger_until", sa.Date(), nullable=True)),  # 결재를 올린 기간의 마지막 날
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
        with op.batch_alter_table(table) as batch:  # SQLite는 칸을 지울 때도 테이블을 다시 만든다
            for name, _column in columns:
                if name in existing:
                    batch.drop_column(name)
