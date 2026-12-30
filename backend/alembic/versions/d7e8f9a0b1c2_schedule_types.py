"""일정 유형을 네 가지로 정리

counseling, guardian, retest는 student로, class_test는 program으로, meeting은 admin으로 바꾸고 관계(relation) 칸을 더한다.
session_notes.schedule_id는 함께 쓴 일정이다.

Revision ID: d7e8f9a0b1c2
Revises: c6d7e8f9a0b1
Create Date: 2026-11-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7e8f9a0b1c2"
down_revision: Union[str, Sequence[str], None] = "c6d7e8f9a0b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TO_NEW = {
    "counseling": ("student", "student"),
    "guardian": ("student", "guardian"),
    "retest": ("student", "student"),
    "class_test": ("program", None),
    "meeting": ("admin", None),
}


def columns_of(conn, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()
    if "relation" not in columns_of(conn, "schedule_items"):
        op.add_column("schedule_items", sa.Column("relation", sa.String(length=10), nullable=True))
    if "schedule_id" not in columns_of(conn, "session_notes"):
        with op.batch_alter_table("session_notes") as batch:
            batch.add_column(sa.Column("schedule_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                "fk_session_notes_schedule_id_schedule_items", "schedule_items", ["schedule_id"], ["id"]
            )
            batch.create_unique_constraint("uq_session_notes_schedule_id", ["schedule_id"])
    for old, (kind, relation) in OLD_TO_NEW.items():
        conn.execute(
            sa.text("UPDATE schedule_items SET kind = :kind, relation = :relation WHERE kind = :old"),
            {"kind": kind, "relation": relation, "old": old},
        )
    conn.execute(sa.text("UPDATE schedule_items SET relation = 'student' WHERE kind = 'student' AND relation IS NULL"))
    # 같은 학생의 같은 시각에 완료한 일정과 일지가 하나씩일 때만 연결한다
    pairs = (
        conn.execute(
            sa.text(
                "SELECT n.id AS note_id, s.id AS item_id FROM session_notes n JOIN schedule_items s "
                "ON s.student_id = n.student_id AND s.starts_at = n.held_at AND s.kind = 'student' AND s.status = 'done' "
                "WHERE n.schedule_id IS NULL AND n.discarded_at IS NULL"
            )
        )
        .mappings()
        .all()
    )
    by_note: dict[int, list[int]] = {}
    by_item: dict[int, list[int]] = {}
    for row in pairs:
        by_note.setdefault(row["note_id"], []).append(row["item_id"])
        by_item.setdefault(row["item_id"], []).append(row["note_id"])
    for note_id, items in by_note.items():
        if len(items) == 1 and len(by_item[items[0]]) == 1:
            conn.execute(
                sa.text(
                    "UPDATE schedule_items SET relation = (SELECT kind FROM session_notes WHERE id = :note) WHERE id = :item"
                ),
                {"note": note_id, "item": items[0]},
            )
            conn.execute(
                sa.text("UPDATE session_notes SET schedule_id = :item WHERE id = :note"),
                {"item": items[0], "note": note_id},
            )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text("UPDATE schedule_items SET kind = 'guardian' WHERE kind = 'student' AND relation = 'guardian'")
    )
    conn.execute(
        sa.text("UPDATE schedule_items SET kind = 'retest' WHERE kind = 'student' AND assessment_id IS NOT NULL")
    )
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'counseling' WHERE kind = 'student'"))
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'class_test' WHERE kind = 'program'"))
    conn.execute(
        sa.text("UPDATE schedule_items SET kind = 'meeting' WHERE kind = 'admin' AND neis_group = '교내외의뢰'")
    )
    with op.batch_alter_table("session_notes") as batch:
        batch.drop_constraint("uq_session_notes_schedule_id", type_="unique")
        batch.drop_constraint("fk_session_notes_schedule_id_schedule_items", type_="foreignkey")
        batch.drop_column("schedule_id")
    with op.batch_alter_table("schedule_items") as batch:
        batch.drop_column("relation")
