"""students: 연락처 묶음 — 학생 연락처(phone) · 보호자 여러 명(guardians, JSON) · 연계기관 이력(agencies, JSON), 전부 암호 칸 (F9-a2-②, 결정 54)

다른 상담 도구 조사에서 이음노트에 없던 칸 셋 — 상담확인서 · 의뢰서 · 위기 명단 · 정행특 대장(F9-b)이 전부 여기서 나온다.
세 칸 다 암호 칸(자유 글 칸과 같은 성격: 전화번호 · 관계 · 기관 · 메모, SQL이 거르지 않는다). 비어 있으면 NULL — 값을 채우는 줄이 없으므로 키 검사 · 채우기가 없다.
없는 칸만 더해 다시 돌려도 안전하다. 내리기: 연락처가 적힌 학생이 있으면 되돌리지 않는다(적은 연락처를 앱이 지우지 않는다).

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c6d7e8f9a0b1'
down_revision: Union[str, Sequence[str], None] = 'b5c6d7e8f9a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADDED = ("phone", "guardians", "agencies")   # 암호 칸 — DB 선언은 TEXT(암호문 'enc:v1:…')


def columns_of(conn) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns("students")}


def upgrade() -> None:
    conn = op.get_bind()
    existing = columns_of(conn)
    for name in ADDED:
        if name not in existing:
            op.add_column("students", sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    existing = columns_of(conn)
    present = [name for name in ADDED if name in existing]
    if present:
        written = conn.execute(sa.text("SELECT COUNT(*) FROM students WHERE " + " OR ".join(f"{name} IS NOT NULL" for name in present))).scalar()
        if written:
            raise RuntimeError(f"연락처가 적힌 학생이 {written}명 있어 되돌릴 수 없습니다 — 적은 연락처는 앱이 지우지 않습니다(학생 정보 창에서 비운 뒤에 내리세요).")
    with op.batch_alter_table("students") as batch:   # SQLite는 칸 지우기를 표 다시 만들기로 한다
        for name in present:
            batch.drop_column(name)
