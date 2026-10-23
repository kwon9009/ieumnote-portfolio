"""assessment_runs autoincrement (P4 4-2-c)

지운 실시 번호를 다시 쓰지 않게 assessment_runs에 SQLite AUTOINCREMENT를 붙인다 — 열람 기록(audit_logs.target_id) · 검사 모드 탭 잠금이
실시 번호로 가리키므로, 빈 실시를 지운 뒤 다음 실시가 같은 번호를 받으면 기록이 다른 실시를 가리키게 된다.
SQLite는 ALTER로 바꿀 수 없어 표를 다시 만들어 옮겨 담는다(batch, recreate="always") — 번호 · 외래 키는 그대로, sqlite_sequence에 현재 최대 번호가 남는다.
autogenerate · `alembic check`는 이 차이를 보지 못하므로 손으로 쓴 이행이다. PostgreSQL은 원래 번호를 다시 쓰지 않는다(그때는 아무것도 바꾸지 않아도 된다).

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
    """assessment_runs를 AUTOINCREMENT 표로 다시 만든다(행 보존)."""
    if op.get_bind().dialect.name != "sqlite":
        return  # AUTOINCREMENT는 SQLite 얘기 — PostgreSQL은 원래 지운 번호를 다시 쓰지 않는다
    with op.batch_alter_table("assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}):
        pass  # 칸은 그대로 — 표를 다시 만드는 것 자체가 목적


def downgrade() -> None:
    """AUTOINCREMENT 없는 표로 되돌린다(행 보존)."""
    if op.get_bind().dialect.name != "sqlite":
        return  # AUTOINCREMENT는 SQLite 얘기 — PostgreSQL은 원래 지운 번호를 다시 쓰지 않는다
    with op.batch_alter_table("assessment_runs", recreate="always"):
        pass
