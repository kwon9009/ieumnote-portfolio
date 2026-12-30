"""students에 phone, guardians, agencies 추가

학생 연락처와 보호자(여러 명), 연계기관 이력. 모두 암호화한다.
연락처를 적은 학생이 있으면 downgrade하지 않는다.

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
Create Date: 2026-11-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c6d7e8f9a0b1"
down_revision: Union[str, Sequence[str], None] = "b5c6d7e8f9a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADDED = ("phone", "guardians", "agencies")


def columns_of(conn) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns("students")}


def upgrade() -> None:
    conn = op.get_bind()
    existing = columns_of(conn)
    for name in ADDED:
        if name not in existing:
            op.add_column("students", sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    existing = columns_of(conn)
    present = [name for name in ADDED if name in existing]
    if present:
        written = conn.execute(
            sa.text("SELECT COUNT(*) FROM students WHERE " + " OR ".join(f"{name} IS NOT NULL" for name in present))
        ).scalar()
        if written:
            raise RuntimeError(
                f"연락처가 적힌 학생이 {written}명 있어 되돌릴 수 없습니다. 학생 정보에서 연락처를 비운 뒤 다시 실행하세요."
            )
    with op.batch_alter_table("students") as batch:  # SQLite는 칸을 지울 때도 테이블을 다시 만든다
        for name in present:
            batch.drop_column(name)
