"""assessment_runs.session_id에 외래 키 (F25-k): 학급 실시로 만든 실시가 가리키는 세션 번호를 DB가 지킨다.

전에는 번호만 적는 칸이었다(F7 이행 b8c7d6e5f4a3이 AUTOINCREMENT를 지키려고 ALTER로 칸만 더했다). 그래서 없는 세션의 번호가 들어가도 DB가 막지 못했다.
SQLite는 ALTER로 외래 키를 더할 수 없어 표를 다시 만들어 옮겨 담는다(batch, recreate="always"). 줄과 번호, 다른 외래 키, AUTOINCREMENT는 그대로다.
표를 다시 만들면 '다음에 줄 번호'(sqlite_sequence)가 남아 있는 줄의 가장 큰 번호로 돌아간다. 마지막 실시를 지운 적이 있으면 그 번호가 다시 쓰이게 되므로,
옮기기 전의 값을 기억했다가 되돌린다(지운 실시 번호를 다시 쓰지 않는다는 약속, 이행 80721e58a67a).
세션을 찾을 수 없는 번호를 가진 실시가 있으면 아무것도 바꾸지 않고 멈춘다(앱은 세션을 지우지 않으므로 있어서는 안 되는 자료다. 값을 지어내거나 지우지 않는다).
값을 풀지 않으니 키 검사는 없다. PostgreSQL에서는 외래 키만 더한다.

Revision ID: e9f0a1b2c3d4
Revises: d8e9f0a1b2c3
Create Date: 2026-12-09
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e9f0a1b2c3d4'
down_revision: Union[str, Sequence[str], None] = 'd8e9f0a1b2c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_assessment_runs_session_id_class_sessions"


def has_fk(conn) -> bool:
    return any(key["referred_table"] == "class_sessions" for key in sa.inspect(conn).get_foreign_keys("assessment_runs"))


def next_number(conn) -> int | None:
    """SQLite가 기억하는 '지금까지 준 가장 큰 번호'. 표에 줄을 넣은 적이 없으면 None."""
    return conn.execute(sa.text("SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'")).scalar()


def keep_number(conn, before: int | None) -> None:
    """표를 다시 만든 뒤 '지금까지 준 가장 큰 번호'가 줄었으면 되돌린다."""
    if before is None:
        return
    after = next_number(conn)
    if after is None:
        conn.execute(sa.text("INSERT INTO sqlite_sequence (name, seq) VALUES ('assessment_runs', :seq)"), {"seq": before})
    elif after < before:
        conn.execute(sa.text("UPDATE sqlite_sequence SET seq = :seq WHERE name = 'assessment_runs'"), {"seq": before})


def upgrade() -> None:
    conn = op.get_bind()
    if has_fk(conn):
        return  # 다시 돌려도 그대로
    orphans = conn.execute(sa.text("SELECT COUNT(*) FROM assessment_runs WHERE session_id IS NOT NULL AND session_id NOT IN (SELECT id FROM class_sessions)")).scalar()
    if orphans:
        raise RuntimeError(f"세션을 찾을 수 없는 실시가 {orphans}건 있습니다(class_sessions에 없는 session_id). 아무것도 바꾸지 않았습니다. "
                           "DB 검사(PRAGMA foreign_key_check)로 그 실시를 먼저 바로잡은 뒤 다시 돌리세요.")
    if conn.dialect.name != "sqlite":
        op.create_foreign_key(FK_NAME, "assessment_runs", "class_sessions", ["session_id"], ["id"])
        return
    before = next_number(conn)
    with op.batch_alter_table("assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}) as batch:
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
    with op.batch_alter_table("assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}) as batch:
        batch.drop_constraint(FK_NAME, type_="foreignkey")
    keep_number(conn, before)
