"""cases: one active (not closed) case per student — partial unique index (4-5 review)

진행 중(open · monitoring)인 케이스는 학생당 하나라는 규칙을 코드(접수 주소의 검사)만이 아니라 DB가 지킨다.
접수 요청 둘이 같은 순간에 오면 둘 다 '없음'을 보고 넣을 수 있는데, 이 인덱스가 둘째를 막는다(접수 주소는 그 오류를 409로 바꾼다).
종결(closed)한 케이스는 인덱스에 들어가지 않으므로 여럿 둘 수 있다.

Revision ID: c1f3a2d4e5b6
Revises: 80721e58a67a
Create Date: 2026-10-24
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c1f3a2d4e5b6'
down_revision: Union[str, Sequence[str], None] = '80721e58a67a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_cases_one_active_per_student", "cases", ["student_id"], unique=True,
        sqlite_where=sa.text("status != 'closed'"), postgresql_where=sa.text("status != 'closed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_cases_one_active_per_student", table_name="cases")
