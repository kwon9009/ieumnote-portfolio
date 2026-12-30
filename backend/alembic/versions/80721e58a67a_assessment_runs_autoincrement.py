"""assessment_runs에 AUTOINCREMENT 적용

지운 실시의 번호를 다시 쓰면 접속기록(audit_logs.target_id)이 다른 실시를 가리키게 된다.
SQLite는 ALTER로 바꿀 수 없어 테이블을 다시 만든다. autogenerate가 찾지 못하는 차이라 직접 작성했다.

Revision ID: 80721e58a67a
Revises: ac57a131c4bd
Create Date: 2026-10-23 14:37:50.533737
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '80721e58a67a'
down_revision: Union[str, Sequence[str], None] = 'ac57a131c4bd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """assessment_runs를 AUTOINCREMENT 테이블로 다시 만든다."""
    if op.get_bind().dialect.name != "sqlite":
        return  # PostgreSQL은 원래 지운 번호를 다시 쓰지 않는다
    with op.batch_alter_table("assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}):
        pass  # 칸은 그대로 두고 테이블만 다시 만든다


def downgrade() -> None:
    """AUTOINCREMENT 없는 테이블로 되돌린다."""
    if op.get_bind().dialect.name != "sqlite":
        return
    with op.batch_alter_table("assessment_runs", recreate="always"):
        pass
