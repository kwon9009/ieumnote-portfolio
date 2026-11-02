"""session_notes: 케이스 없는 학생의 '기록 한 줄' — 일지가 늘 학생을 알게(student_id) · 케이스는 비울 수 있게(case_id NULL) · 접수 전 기록 표시(pre_intake)
(F9-a2-①b, 결정 38 · 53)

담임 상의 · 보호자 전화 · 복도에서 잠깐 — 케이스를 열 일은 아니지만 나이스 줄은 되는 기록을 케이스 없이 저장하려고. 나중에 접수하면 그 케이스에 붙고(case_id가 채워진다),
pre_intake가 남아 '접수 전 기록'으로 보이며 회기를 세지 않는다. 권한 검사(deps.get_my_note) · 최근 상담(services/student_rows)은 이제 케이스가 아니라 학생으로 찾는다.

올리기: student_id 칸을 더하고 옛 일지는 케이스의 학생으로 채운 뒤 NOT NULL로, case_id는 NULL 허용으로, pre_intake(기본 0)를 더한다. 값을 풀지 않으니 키 검사는 없다.
케이스를 찾을 수 없는 일지(cases에 없는 case_id)가 있으면 아무것도 바꾸지 않고 멈춘다 — 학생을 거짓으로 채우지 않게.
내리기: 케이스 없이 적은 기록이 있으면 되돌리지 않는다(기록은 앱이 지우지 않는다 — 그 학생을 접수해 붙인 뒤에). 없으면 두 칸을 지우고 case_id를 다시 NOT NULL로.
SQLite는 칸의 NULL 허용 · 외래 키를 표 다시 만들기(batch)로 바꾼다 — 다른 이행(a7b8c9d0e1f2 · d4e5f6a7b8c9)과 같은 방식.

Revision ID: b5c6d7e8f9a0
Revises: a4b5c6d7e8f9
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b5c6d7e8f9a0'
down_revision: Union[str, Sequence[str], None] = 'a4b5c6d7e8f9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_session_notes_student_id_students"


def columns_of(conn) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns("session_notes")}


def upgrade() -> None:
    conn = op.get_bind()
    # 먼저 검사 — 케이스가 없는 일지가 있으면 학생을 채울 수 없다. 바꾸기 전에 멈춘다(SQLite의 DDL은 되돌려지지 않을 수 있다)
    orphans = conn.execute(sa.text("SELECT COUNT(*) FROM session_notes WHERE case_id IS NOT NULL AND case_id NOT IN (SELECT id FROM cases)")).scalar()
    if orphans:
        raise RuntimeError(f"케이스를 찾을 수 없는 일지가 {orphans}건 있습니다(cases에 없는 case_id) — 아무것도 바꾸지 않았습니다. "
                           "DB 검사(PRAGMA foreign_key_check)로 그 일지를 먼저 바로잡은 뒤 다시 돌리세요.")
    existing = columns_of(conn)
    if "student_id" not in existing:
        op.add_column("session_notes", sa.Column("student_id", sa.Integer(), nullable=True))   # 우선 비울 수 있게 더하고 아래에서 채운다
    if "pre_intake" not in existing:
        op.add_column("session_notes", sa.Column("pre_intake", sa.Boolean(), nullable=False, server_default=sa.text("0")))   # 옛 일지는 전부 케이스에 쓴 것
    conn.execute(sa.text("UPDATE session_notes SET student_id = (SELECT student_id FROM cases WHERE cases.id = session_notes.case_id) WHERE student_id IS NULL"))
    with op.batch_alter_table("session_notes") as batch:   # SQLite: 표를 다시 만들어 NULL 허용과 외래 키를 바꾼다
        batch.alter_column("case_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("student_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(FK_NAME, "students", ["student_id"], ["id"])


def downgrade() -> None:
    conn = op.get_bind()
    free = conn.execute(sa.text("SELECT COUNT(*) FROM session_notes WHERE case_id IS NULL")).scalar()
    if free:
        raise RuntimeError(f"케이스 없이 적은 기록이 {free}건 있어 되돌릴 수 없습니다 — 그 학생을 접수해 기록을 케이스에 붙인 뒤에 내리세요(기록은 앱이 지우지 않습니다).")
    existing = columns_of(conn)
    with op.batch_alter_table("session_notes") as batch:
        if "student_id" in existing:
            batch.drop_constraint(FK_NAME, type_="foreignkey")
            batch.drop_column("student_id")
        if "pre_intake" in existing:
            batch.drop_column("pre_intake")
        batch.alter_column("case_id", existing_type=sa.Integer(), nullable=False)
