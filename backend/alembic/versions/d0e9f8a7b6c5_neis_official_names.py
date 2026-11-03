"""나이스 분류 값을 공식 가이드 글자로 (F9-b-②b, 결정 75): schedule_items의 평문 중분류 · 상담구분 가운데 다른 상담 도구에서 가져온 글자를
「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.79의 글자로 바꾼다.

바뀌는 것: 중분류 '프로그램운영 · 자기계발 · 직무계발 · 교내외의뢰' → '프로그램 운영 · 자기 계발 · 직무 계발 · 교내외 의뢰'(띄어쓰기),
상담구분 '개인심리검사 · 집단심리검사 · 상담프로그램개발 · 상담 연간계획서작성 · 외부전문가에게 상담의뢰 · 교내 교사에게 상담의뢰' → 가이드 글자,
집단상담의 '성격' · '대인관계' → '성격/대인관계'(가이드는 한 값). 일지의 상담구분(암호 칸)은 개인상담 · 학부모상담 · 교원 자문 목록이 이미 가이드와 같아 손대지 않는다.
내릴 땐 거꾸로 — 집단상담 '성격/대인관계'는 '대인관계'로(둘 중 하나로 돌아간다).

Revision ID: d0e9f8a7b6c5
Revises: c9d8e7f6a5b4
Create Date: 2026-11-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd0e9f8a7b6c5'
down_revision: Union[str, Sequence[str], None] = 'c9d8e7f6a5b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GROUPS = {"프로그램운영": "프로그램 운영", "자기계발": "자기 계발", "직무계발": "직무 계발", "교내외의뢰": "교내외 의뢰"}
TYPES = {"개인심리검사": "개인 심리검사", "집단심리검사": "집단 심리검사", "상담프로그램개발": "상담 프로그램 개발", "상담 연간계획서작성": "상담 연간계획서 작성",
         "외부전문가에게 상담의뢰": "외부 전문가 상담의뢰", "교내 교사에게 상담의뢰": "교내 교사 상담의뢰"}
GROUP_TYPES = {"성격": "성격/대인관계", "대인관계": "성격/대인관계"}   # 집단상담만


def _rename(conn, column: str, mapping: dict, where_group: str | None = None) -> None:
    for old, new in mapping.items():
        if where_group is None:
            conn.execute(sa.text(f"UPDATE schedule_items SET {column} = :new WHERE {column} = :old"), {"new": new, "old": old})
        else:
            conn.execute(sa.text(f"UPDATE schedule_items SET {column} = :new WHERE {column} = :old AND neis_group = :group"), {"new": new, "old": old, "group": where_group})


def upgrade() -> None:
    conn = op.get_bind()
    _rename(conn, "neis_group", GROUPS)
    _rename(conn, "neis_type", TYPES)
    _rename(conn, "neis_type", GROUP_TYPES, where_group="집단상담")


def downgrade() -> None:
    conn = op.get_bind()
    _rename(conn, "neis_group", {new: old for old, new in GROUPS.items()})
    _rename(conn, "neis_type", {new: old for old, new in TYPES.items()})
    _rename(conn, "neis_type", {"성격/대인관계": "대인관계"}, where_group="집단상담")
