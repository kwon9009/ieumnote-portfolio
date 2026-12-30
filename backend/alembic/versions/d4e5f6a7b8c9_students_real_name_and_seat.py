"""students에 이름과 자리(학년도, 학년, 반, 번호) 추가

display_code는 저장하지 않고 자리에서 계산한다. 옛 코드('중2-A-07')는 자리로 바꿔 옮긴다.
읽을 수 없는 코드는 0반에 id를 번호로 넣고 이름에 옛 코드를 적는다.
자리가 겹치면 아무것도 바꾸지 않고 멈춘다. downgrade할 때도 같다.

Revision ID: d4e5f6a7b8c9
Revises: c1f3a2d4e5b6
Create Date: 2026-10-26
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c1f3a2d4e5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_CODE = re.compile(r"^중?(\d+)-([A-Za-z])-(\d+)$")  # '중2-A-07'은 2학년 1반 7번


def _school_year_now() -> int:
    today = datetime.now(timezone(timedelta(hours=9))).date()  # 학년도는 한국 시간으로 3월 1일에 시작한다
    return today.year if today.month >= 3 else today.year - 1


def _seat_of(code: str | None, grade: int | None, row_id: int) -> tuple[int, int, int]:
    found = LEGACY_CODE.match(code or "")
    if found:
        return (int(found.group(1)), ord(found.group(2).upper()) - 64, int(found.group(3)))
    return (grade or 0, 0, row_id)


def upgrade() -> None:
    conn = op.get_bind()
    # SQLite의 DDL은 되돌릴 수 없어 겹치는 자리를 먼저 확인한다
    plan = [
        (row_id, code, _seat_of(code, grade, row_id))
        for row_id, code, grade in conn.execute(sa.text("SELECT id, display_code, grade FROM students")).fetchall()
    ]
    first_at: dict[tuple[int, int, int], tuple[int, str]] = {}
    clashes = []
    for row_id, code, seat in plan:
        if seat in first_at:
            other_id, other_code = first_at[seat]
            clashes.append(f"{seat[0]}-{seat[1]}-{seat[2]:02d}: {other_code}(id {other_id}), {code}(id {row_id})")
        else:
            first_at[seat] = (row_id, code)
    if clashes:
        raise RuntimeError(
            "옛 학생 코드가 같은 자리로 겹쳐 아무것도 바꾸지 않았습니다. 코드를 고친 뒤 다시 실행하세요: "
            + "; ".join(clashes)
        )

    with op.batch_alter_table("students") as batch:
        batch.add_column(sa.Column("name", sa.String(length=30), nullable=True))
        batch.add_column(sa.Column("school_year", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("class_no", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("number", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("birth_date", sa.Date(), nullable=True))

    # 이름에는 옛 코드를 넣는다. 실제 명단은 다시 등록한다
    school_year = _school_year_now()
    for row_id, code, seat in plan:
        conn.execute(
            sa.text(
                "UPDATE students SET name = :name, school_year = :year, grade = :grade, class_no = :class_no, number = :number WHERE id = :id"
            ),
            {
                "name": code or "",
                "year": school_year,
                "grade": seat[0],
                "class_no": seat[1],
                "number": seat[2],
                "id": row_id,
            },
        )

    with op.batch_alter_table("students") as batch:
        batch.alter_column("name", existing_type=sa.String(length=30), nullable=False)
        batch.alter_column("school_year", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("grade", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("class_no", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("number", existing_type=sa.Integer(), nullable=False)
        batch.drop_column("display_code")
        batch.create_unique_constraint("uq_students_seat", ["school_year", "grade", "class_no", "number"])


def downgrade() -> None:
    conn = op.get_bind()
    # 옛 코드에는 학년도가 없어 겹칠 수 있다
    plan = []
    first_at: dict[str, int] = {}
    clashes = []
    for row_id, grade, class_no, number in conn.execute(
        sa.text("SELECT id, grade, class_no, number FROM students")
    ).fetchall():
        letter = chr(64 + class_no) if 1 <= class_no <= 26 else "Z"
        code = f"중{grade}-{letter}-{number:02d}"
        if code in first_at:
            clashes.append(f"{code}(id {first_at[code]}, id {row_id})")
        else:
            first_at[code] = row_id
        plan.append((row_id, code))
    if clashes:
        raise RuntimeError("옛 코드가 겹쳐 되돌릴 수 없습니다: " + "; ".join(clashes))

    with op.batch_alter_table("students") as batch:
        batch.drop_constraint("uq_students_seat", type_="unique")
        batch.add_column(sa.Column("display_code", sa.String(length=30), nullable=True))
    for row_id, code in plan:
        conn.execute(sa.text("UPDATE students SET display_code = :code WHERE id = :id"), {"code": code, "id": row_id})
    with op.batch_alter_table("students") as batch:
        batch.alter_column("display_code", existing_type=sa.String(length=30), nullable=False)
        batch.create_unique_constraint("uq_students_display_code", ["display_code"])
        batch.alter_column("grade", existing_type=sa.Integer(), nullable=True)
        batch.drop_column("birth_date")
        batch.drop_column("number")
        batch.drop_column("class_no")
        batch.drop_column("school_year")
        batch.drop_column("name")
