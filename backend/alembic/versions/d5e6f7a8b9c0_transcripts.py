"""축어록 (F12, 결정 23): transcripts 표(회기마다 하나 — 음성 파일 자리 · 상태 · 발화 목록(암호) · 검수 · 확정)와
students의 녹음 동의 두 칸(recording_consent_at 보호자 동의일 · recording_consent_note 목적 · 범위 · 보관 기간 한 줄(암호)) — 가이드 p.18.
새 칸은 비어 있어도 되는 칸이라 데이터를 옮기지 않는다. 내릴 땐 표를 지우고 두 칸을 뺀다(SQLite는 batch).

Revision ID: d5e6f7a8b9c0
Revises: f2a1b0c9d8e7
Create Date: 2026-11-05

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd5e6f7a8b9c0'
down_revision: Union[str, Sequence[str], None] = 'f2a1b0c9d8e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'transcripts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('note_id', sa.Integer(), nullable=False),
        sa.Column('counselor_id', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(length=8), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('file_name', sa.Text(), nullable=True),
        sa.Column('audio_path', sa.String(length=255), nullable=True),
        sa.Column('audio_seconds', sa.Integer(), nullable=True),
        sa.Column('audio_deleted_at', sa.DateTime(), nullable=True),
        sa.Column('progress', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error', sa.String(length=200), nullable=True),
        sa.Column('segments', sa.Text(), nullable=True),
        sa.Column('language', sa.String(length=8), nullable=False, server_default='ko'),
        sa.Column('model_name', sa.String(length=60), nullable=True),
        sa.Column('transcribed_at', sa.DateTime(), nullable=True),
        sa.Column('confirmed_at', sa.DateTime(), nullable=True),
        sa.Column('confirmed_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['note_id'], ['session_notes.id']),
        sa.ForeignKeyConstraint(['counselor_id'], ['counselors.id']),
        sa.ForeignKeyConstraint(['confirmed_by'], ['counselors.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('note_id', name='uq_transcripts_note'),
    )
    op.add_column('students', sa.Column('recording_consent_at', sa.Date(), nullable=True))
    op.add_column('students', sa.Column('recording_consent_note', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('students') as batch:
        batch.drop_column('recording_consent_note')
        batch.drop_column('recording_consent_at')
    op.drop_table('transcripts')
