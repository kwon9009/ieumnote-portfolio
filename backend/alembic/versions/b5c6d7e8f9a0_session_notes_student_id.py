"""session_notes에 student_id, pre_intake 추가

케이스가 없는 학생의 기록도 저장할 수 있게 case_id에 NULL을 허용한다.
이미 있는 일지의 student_id는 케이스에서 채운다. 케이스를 찾을 수 없는 일지가 있으면 아무것도 바꾸지 않고 멈춘다.
케이스 없이 적은 기록이 있으면 downgrade하지 않는다.

Revision ID: b5c6d7e8f9a0
Revises: a4b5c6d7e8f9
Create Date: 2026-11-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b5c6d7e8f9a0"
down_revision: Union[str, Sequence[str], None] = "a4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_session_notes_student_id_students"


def columns_of(conn) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns("session_notes")}


def upgrade() -> None:
    conn = op.get_bind()
    # SQLite의 DDL은 되돌리지 못할 수 있어 바꾸기 전에 확인한다
    orphans = conn.execute(
        sa.text(
            "SELECT COUNT(*) FROM session_notes WHERE case_id IS NOT NULL AND case_id NOT IN (SELECT id FROM cases)"
        )
    ).scalar()
    if orphans:
        raise RuntimeError(
            f"케이스를 찾을 수 없는 일지가 {orphans}건 있어 아무것도 바꾸지 않았습니다. "
            "PRAGMA foreign_key_check로 찾아 고친 뒤 다시 실행하세요."
        )
    existing = columns_of(conn)
    if "student_id" not in existing:
        # 아래에서 채운 뒤 NOT NULL로 바꾼다
        op.add_column("session_notes", sa.Column("student_id", sa.Integer(), nullable=True))
    if "pre_intake" not in existing:
        op.add_column(
            "session_notes", sa.Column("pre_intake", sa.Boolean(), nullable=False, server_default=sa.text("0"))
        )
    conn.execute(
        sa.text(
            "UPDATE session_notes SET student_id = (SELECT student_id FROM cases WHERE cases.id = session_notes.case_id) WHERE student_id IS NULL"
        )
    )
    with op.batch_alter_table("session_notes") as batch:
        batch.alter_column("case_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("student_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(FK_NAME, "students", ["student_id"], ["id"])


def downgrade() -> None:
    conn = op.get_bind()
    free = conn.execute(sa.text("SELECT COUNT(*) FROM session_notes WHERE case_id IS NULL")).scalar()
    if free:
        raise RuntimeError(
            f"케이스 없이 적은 기록이 {free}건 있어 되돌릴 수 없습니다. 그 학생을 접수해 기록을 케이스에 붙인 뒤 다시 실행하세요."
        )
    existing = columns_of(conn)
    with op.batch_alter_table("session_notes") as batch:
        if "student_id" in existing:
            batch.drop_constraint(FK_NAME, type_="foreignkey")
            batch.drop_column("student_id")
        if "pre_intake" in existing:
            batch.drop_column("pre_intake")
        batch.alter_column("case_id", existing_type=sa.Integer(), nullable=False)
