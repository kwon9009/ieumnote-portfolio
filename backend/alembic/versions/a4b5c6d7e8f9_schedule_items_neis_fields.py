"""schedule_items: 학생 없는 일정의 나이스 한 줄 — 중분류(neis_group) · 상담구분(neis_type) · 걸린 시간(minutes) · 상담인원(headcount) ·
나이스 한 줄(neis_line, 암호화) (F9-a2-①a, 결정 40 · 52 · 55)

학급 검사 · 연계 회의 · 행정 업무를 '완료'할 때 적는 칸 — 한 일정 = 나이스 줄 하나(결정 40). 학생 일정의 나이스 칸은 상담일지에 있다(F9-a).
중분류 · 상담구분 · 시간 · 인원은 평문이다: 학생 한 명의 기록이 아니라 모둠 · 교사 · 기관 일의 분류와 수이고(집단상담 '학업', 연수 '교직원 상담연수'),
나중에 통계가 SQL로 세야 한다. 한 줄(neis_line)만 암호 칸 — 자유 글이라 학생 이름 · 사연이 섞일 수 있다(결정 25 · 31의 schedule_items.note와 같은 까닭).
값을 채우는 줄이 없으므로(새 칸은 전부 비어 있음) 키 검사 · 채우기가 없다. 없는 칸만 더해 다시 돌려도 안전하다.

Revision ID: a4b5c6d7e8f9
Revises: f2a3b4c5d6e7
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a4b5c6d7e8f9'
down_revision: Union[str, Sequence[str], None] = 'f2a3b4c5d6e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADDED = (
    ("neis_group", sa.Column("neis_group", sa.String(length=20), nullable=True)),   # 나이스 중분류 — 학급 검사 '심리검사' · 연계 회의 '교내외의뢰' · 행정 업무는 고른다
    ("neis_type", sa.Column("neis_type", sa.String(length=64), nullable=True)),     # 나이스 상담구분 — 그 중분류의 목록에서
    ("minutes", sa.Column("minutes", sa.Integer(), nullable=True)),                 # 걸린 시간(분)
    ("headcount", sa.Column("headcount", sa.Integer(), nullable=True)),             # 상담인원(명)
    ("neis_line", sa.Column("neis_line", sa.Text(), nullable=True)),                # 암호 칸(자유 글) — 비어 있으면 NULL 그대로
)


def upgrade() -> None:
    conn = op.get_bind()
    existing = {column["name"] for column in sa.inspect(conn).get_columns("schedule_items")}
    for name, column in ADDED:
        if name not in existing:
            op.add_column("schedule_items", column)


def downgrade() -> None:
    conn = op.get_bind()
    existing = {column["name"] for column in sa.inspect(conn).get_columns("schedule_items")}
    with op.batch_alter_table("schedule_items") as batch:   # SQLite는 칸 지우기를 표 다시 만들기로 한다
        for name, _column in ADDED:
            if name in existing:
                batch.drop_column(name)
