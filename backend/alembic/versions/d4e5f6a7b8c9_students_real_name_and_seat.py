"""students: real name + seat (school_year · grade · class_no · number · optional birth_date); display_code column dropped (4-9, 결정 10 · 19)

학생 코드 '2-1-07'은 이제 저장하지 않고 자리에서 계산한다(models.Student.display_code). 옛 코드('중2-A-07')는 자리로 풀어 옮긴다 —
못 푸는 코드는 학년(있으면) · 0반 · 번호=id, 이름=옛 코드. 옛 코드 둘이 같은 자리로 풀리면 아무것도 바꾸지 않고 멈춘다(어느 코드인지 출력).
실제 배포 데이터는 아직 없고 개발 · 시연 DB는 seed를 다시 돌린다.
downgrade는 자리를 옛 코드로 되돌리는데 학년도가 둘 이상이거나 0반 · 27반 이상이면 코드가 겹칠 수 있다 — 겹치면 역시 바꾸지 않고 멈춘다.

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
revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c1f3a2d4e5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_CODE = re.compile(r"^중?(\d+)-([A-Za-z])-(\d+)$")  # 예: 중2-A-07 → 학년 2 · 반 A=1 · 번호 7


def _school_year_now() -> int:
    today = datetime.now(timezone(timedelta(hours=9))).date()  # 한국 날짜 — 학년도는 3월 1일 시작
    return today.year if today.month >= 3 else today.year - 1


def _seat_of(code: str | None, grade: int | None, row_id: int) -> tuple[int, int, int]:
    found = LEGACY_CODE.match(code or "")
    if found:
        return (int(found.group(1)), ord(found.group(2).upper()) - 64, int(found.group(3)))
    return (grade or 0, 0, row_id)


def upgrade() -> None:
    conn = op.get_bind()
    # 1) 표를 건드리기 전에 옛 코드를 전부 자리로 풀어 보고, 겹치면 멈춘다 (SQLite의 DDL은 되돌릴 수 없으므로 검사가 먼저)
    plan = [(row_id, code, _seat_of(code, grade, row_id))
            for row_id, code, grade in conn.execute(sa.text("SELECT id, display_code, grade FROM students")).fetchall()]
    first_at: dict[tuple[int, int, int], tuple[int, str]] = {}
    clashes = []
    for row_id, code, seat in plan:
        if seat in first_at:
            other_id, other_code = first_at[seat]
            clashes.append(f"{other_code}(id {other_id}) · {code}(id {row_id}) → {seat[0]}-{seat[1]}-{seat[2]:02d}")
        else:
            first_at[seat] = (row_id, code)
    if clashes:
        raise RuntimeError("옛 학생 코드가 같은 자리로 겹칩니다 — 아무것도 바꾸지 않았습니다. 코드를 고친 뒤 다시 돌리세요: " + "; ".join(clashes))

    # 2) 새 칸을 비어 있는 채로 더한다
    with op.batch_alter_table("students") as batch:
        batch.add_column(sa.Column("name", sa.String(length=30), nullable=True))
        batch.add_column(sa.Column("school_year", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("class_no", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("number", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("birth_date", sa.Date(), nullable=True))

    # 3) 옛 코드를 자리로 채운다 — 이름은 옛 코드 그대로(실제 명단은 seed · 등록으로 다시 넣는다)
    school_year = _school_year_now()
    for row_id, code, seat in plan:
        conn.execute(
            sa.text("UPDATE students SET name = :name, school_year = :year, grade = :grade, class_no = :class_no, number = :number WHERE id = :id"),
            {"name": code or "", "year": school_year, "grade": seat[0], "class_no": seat[1], "number": seat[2], "id": row_id},
        )

    # 4) 필수로 바꾸고, 옛 칸을 지우고(옛 유니크 제약도 같이 사라진다), 자리 유니크를 건다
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
    # 자리 → 옛 코드. 학년도는 코드에 못 담으므로 겹치면 되돌릴 수 없다 — 표를 건드리기 전에 검사
    plan = []
    first_at: dict[str, int] = {}
    clashes = []
    for row_id, grade, class_no, number in conn.execute(sa.text("SELECT id, grade, class_no, number FROM students")).fetchall():
        letter = chr(64 + class_no) if 1 <= class_no <= 26 else "Z"
        code = f"중{grade}-{letter}-{number:02d}"
        if code in first_at:
            clashes.append(f"{code}: id {first_at[code]} · id {row_id}")
        else:
            first_at[code] = row_id
        plan.append((row_id, code))
    if clashes:
        raise RuntimeError("옛 코드가 겹쳐 되돌릴 수 없습니다(학년도가 둘 이상이거나 0반 · 27반 이상) — 아무것도 바꾸지 않았습니다: " + "; ".join(clashes))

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
