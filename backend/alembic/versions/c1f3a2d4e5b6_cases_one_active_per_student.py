"""학생마다 진행 중인 케이스를 하나로 제한

접수 요청 둘이 동시에 오면 코드의 검사만으로는 막을 수 없어 부분 유니크 인덱스를 건다.
종결한 케이스는 인덱스에 들어가지 않으므로 여럿 둘 수 있다.

Revision ID: c1f3a2d4e5b6
Revises: 80721e58a67a
Create Date: 2026-10-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c1f3a2d4e5b6"
down_revision: Union[str, Sequence[str], None] = "80721e58a67a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_cases_one_active_per_student",
        "cases",
        ["student_id"],
        unique=True,
        sqlite_where=sa.text("status != 'closed'"),
        postgresql_where=sa.text("status != 'closed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_cases_one_active_per_student", table_name="cases")
