"""schedule_items: 유형 4(student · program · admin · other)와 관계(relation), session_notes.schedule_id — 일정과 일지가 한 벌 (결정 64, 다른 상담 도구와 같다).

옛 종류 일곱을 넷으로 접는다: counseling · guardian · retest → student(관계 student · guardian · student), class_test → program, meeting → admin
(나이스 중분류 '교내외의뢰'는 행정 업무 목록에 있어 그대로), admin · other는 그대로. 재검사는 검사가 붙은 내담자별 일정으로 남는다.
일지에는 짝이 되는 일정 칸(schedule_id)을 더하고, 같은 학생의 같은 시각에 완료한 내담자별 일정이 꼭 하나 있는 일지는 그 일정에 잇는다
(일정에서 '상담일지 작성'으로 쓴 일지는 일시가 일정 시각과 같다). 짝이 없는 옛 일지는 비어 있는 채로 둔다 — 앱은 비어 있어도 된다.
내리기: 관계 · 검사 · 중분류로 옛 종류를 되살린 뒤 두 칸을 지운다.

Revision ID: d7e8f9a0b1c2
Revises: c6d7e8f9a0b1
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd7e8f9a0b1c2'
down_revision: Union[str, Sequence[str], None] = 'c6d7e8f9a0b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TO_NEW = {"counseling": ("student", "student"), "guardian": ("student", "guardian"), "retest": ("student", "student"), "class_test": ("program", None), "meeting": ("admin", None)}


def columns_of(conn, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()
    if "relation" not in columns_of(conn, "schedule_items"):
        op.add_column("schedule_items", sa.Column("relation", sa.String(length=10), nullable=True))
    if "schedule_id" not in columns_of(conn, "session_notes"):
        with op.batch_alter_table("session_notes") as batch:
            batch.add_column(sa.Column("schedule_id", sa.Integer(), nullable=True))
            batch.create_foreign_key("fk_session_notes_schedule_id_schedule_items", "schedule_items", ["schedule_id"], ["id"])
            batch.create_unique_constraint("uq_session_notes_schedule_id", ["schedule_id"])
    for old, (kind, relation) in OLD_TO_NEW.items():
        conn.execute(sa.text("UPDATE schedule_items SET kind = :kind, relation = :relation WHERE kind = :old"), {"kind": kind, "relation": relation, "old": old})
    conn.execute(sa.text("UPDATE schedule_items SET relation = 'student' WHERE kind = 'student' AND relation IS NULL"))
    # 일지 ↔ 일정 잇기: 같은 학생 · 같은 시각에 완료한 내담자별 일정이 꼭 하나, 그 시각의 일지도 꼭 하나일 때만
    pairs = conn.execute(sa.text(
        "SELECT n.id AS note_id, s.id AS item_id FROM session_notes n JOIN schedule_items s "
        "ON s.student_id = n.student_id AND s.starts_at = n.held_at AND s.kind = 'student' AND s.status = 'done' "
        "WHERE n.schedule_id IS NULL AND n.discarded_at IS NULL")).mappings().all()
    by_note: dict[int, list[int]] = {}
    by_item: dict[int, list[int]] = {}
    for row in pairs:
        by_note.setdefault(row["note_id"], []).append(row["item_id"])
        by_item.setdefault(row["item_id"], []).append(row["note_id"])
    for note_id, items in by_note.items():
        if len(items) == 1 and len(by_item[items[0]]) == 1:
            conn.execute(sa.text("UPDATE schedule_items SET relation = (SELECT kind FROM session_notes WHERE id = :note) WHERE id = :item"), {"note": note_id, "item": items[0]})
            conn.execute(sa.text("UPDATE session_notes SET schedule_id = :item WHERE id = :note"), {"item": items[0], "note": note_id})


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'guardian' WHERE kind = 'student' AND relation = 'guardian'"))
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'retest' WHERE kind = 'student' AND assessment_id IS NOT NULL"))
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'counseling' WHERE kind = 'student'"))
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'class_test' WHERE kind = 'program'"))
    conn.execute(sa.text("UPDATE schedule_items SET kind = 'meeting' WHERE kind = 'admin' AND neis_group = '교내외의뢰'"))
    with op.batch_alter_table("session_notes") as batch:
        batch.drop_constraint("uq_session_notes_schedule_id", type_="unique")
        batch.drop_constraint("fk_session_notes_schedule_id_schedule_items", type_="foreignkey")
        batch.drop_column("schedule_id")
    with op.batch_alter_table("schedule_items") as batch:
        batch.drop_column("relation")
