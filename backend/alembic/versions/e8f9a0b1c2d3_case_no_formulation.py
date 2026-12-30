"""cases에 case_no, formulation 추가

고유번호(학년도-순번)와 사례개념화. students에는 성별과 메모를 더한다.
이미 있는 케이스에는 시작한 순서로 번호를 붙인다.
사례개념화나 메모를 적은 줄이 있으면 downgrade하지 않는다.

Revision ID: e8f9a0b1c2d3
Revises: d7e8f9a0b1c2
Create Date: 2026-11-03
"""

from datetime import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8f9a0b1c2d3"
down_revision: Union[str, Sequence[str], None] = "d7e8f9a0b1c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def columns_of(conn, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns(table)}


def school_year_of(value: str) -> int:
    when = datetime.fromisoformat(value.replace(" ", "T"))
    return when.year if when.month >= 3 else when.year - 1


def upgrade() -> None:
    conn = op.get_bind()
    cases = columns_of(conn, "cases")
    if "case_no" not in cases:
        with op.batch_alter_table("cases") as batch:
            batch.add_column(sa.Column("case_no", sa.String(length=12), nullable=True))
            batch.create_unique_constraint("uq_cases_case_no", ["case_no"])
    if "formulation" not in cases:
        op.add_column("cases", sa.Column("formulation", sa.Text(), nullable=True))
    students = columns_of(conn, "students")
    if "gender" not in students:
        op.add_column("students", sa.Column("gender", sa.String(length=1), nullable=True))
    if "memo" not in students:
        op.add_column("students", sa.Column("memo", sa.Text(), nullable=True))
    # 이미 붙은 번호는 건너뛴다
    rows = conn.execute(sa.text("SELECT id, opened_at, case_no FROM cases ORDER BY opened_at, id")).fetchall()
    counters: dict[int, int] = {}
    for _, _, case_no in rows:
        if case_no:
            year, seq = case_no.split("-")
            counters[int(year)] = max(counters.get(int(year), 0), int(seq))
    for case_id, opened_at, case_no in rows:
        if case_no or not opened_at:
            continue
        year = school_year_of(opened_at)
        counters[year] = counters.get(year, 0) + 1
        conn.execute(
            sa.text("UPDATE cases SET case_no = :no WHERE id = :id"),
            {"no": f"{year}-{counters[year]:03d}", "id": case_id},
        )


def downgrade() -> None:
    conn = op.get_bind()
    written = conn.execute(
        sa.text(
            "SELECT (SELECT COUNT(*) FROM cases WHERE formulation IS NOT NULL) + (SELECT COUNT(*) FROM students WHERE memo IS NOT NULL)"
        )
    ).scalar()
    if written:
        raise RuntimeError(
            f"사례개념화나 메모가 적힌 줄이 {written}건 있어 되돌릴 수 없습니다. 앱에서 비운 뒤 다시 내리세요."
        )
    with op.batch_alter_table("cases") as batch:
        batch.drop_constraint("uq_cases_case_no", type_="unique")
        batch.drop_column("formulation")
        batch.drop_column("case_no")
    with op.batch_alter_table("students") as batch:
        batch.drop_column("memo")
        batch.drop_column("gender")
