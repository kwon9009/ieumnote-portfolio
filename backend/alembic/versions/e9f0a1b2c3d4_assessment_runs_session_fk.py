"""assessment_runs.session_id에 외래 키 추가

SQLite는 ALTER로 외래 키를 더할 수 없어 테이블을 다시 만든다.
그러면 sqlite_sequence가 남아 있는 줄의 가장 큰 번호로 돌아가므로, 지운 실시의 번호를 다시 쓰지 않도록 이전 값으로 되돌린다.
없는 세션을 가리키는 실시가 있으면 아무것도 바꾸지 않고 멈춘다.

Revision ID: e9f0a1b2c3d4
Revises: d8e9f0a1b2c3
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e9f0a1b2c3d4"
down_revision: Union[str, Sequence[str], None] = "d8e9f0a1b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_assessment_runs_session_id_class_sessions"


def has_fk(conn) -> bool:
    return any(
        key["referred_table"] == "class_sessions" for key in sa.inspect(conn).get_foreign_keys("assessment_runs")
    )


def next_number(conn) -> int | None:
    """지금까지 쓴 가장 큰 번호(sqlite_sequence). 줄을 넣은 적이 없으면 None."""
    return conn.execute(sa.text("SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'")).scalar()


def keep_number(conn, before: int | None) -> None:
    """번호가 줄었으면 이전 값으로 되돌린다."""
    if before is None:
        return
    after = next_number(conn)
    if after is None:
        conn.execute(
            sa.text("INSERT INTO sqlite_sequence (name, seq) VALUES ('assessment_runs', :seq)"), {"seq": before}
        )
    elif after < before:
        conn.execute(sa.text("UPDATE sqlite_sequence SET seq = :seq WHERE name = 'assessment_runs'"), {"seq": before})


def upgrade() -> None:
    conn = op.get_bind()
    if has_fk(conn):
        return
    orphans = conn.execute(
        sa.text(
            "SELECT COUNT(*) FROM assessment_runs WHERE session_id IS NOT NULL AND session_id NOT IN (SELECT id FROM class_sessions)"
        )
    ).scalar()
    if orphans:
        raise RuntimeError(
            f"세션을 찾을 수 없는 실시가 {orphans}건 있습니다(class_sessions에 없는 session_id). 아무것도 바꾸지 않았습니다. "
            "DB 검사(PRAGMA foreign_key_check)로 그 실시를 먼저 바로잡은 뒤 다시 돌리세요."
        )
    if conn.dialect.name != "sqlite":
        op.create_foreign_key(FK_NAME, "assessment_runs", "class_sessions", ["session_id"], ["id"])
        return
    before = next_number(conn)
    with op.batch_alter_table(
        "assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch:
        batch.create_foreign_key(FK_NAME, "class_sessions", ["session_id"], ["id"])
    keep_number(conn, before)


def downgrade() -> None:
    conn = op.get_bind()
    if not has_fk(conn):
        return
    if conn.dialect.name != "sqlite":
        op.drop_constraint(FK_NAME, "assessment_runs", type_="foreignkey")
        return
    before = next_number(conn)
    with op.batch_alter_table(
        "assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch:
        batch.drop_constraint(FK_NAME, type_="foreignkey")
    keep_number(conn, before)
