"""transcripts 테이블과 녹음 동의 칸 추가

축어록은 상담일지마다 하나다. 발화는 암호화해 저장한다.

Revision ID: d5e6f7a8b9c0
Revises: f2a1b0c9d8e7
Create Date: 2026-11-05
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "f2a1b0c9d8e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "transcripts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("note_id", sa.Integer(), nullable=False),
        sa.Column("counselor_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=True),
        sa.Column("audio_path", sa.String(length=255), nullable=True),
        sa.Column("audio_seconds", sa.Integer(), nullable=True),
        sa.Column("audio_deleted_at", sa.DateTime(), nullable=True),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.String(length=200), nullable=True),
        sa.Column("segments", sa.Text(), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="ko"),
        sa.Column("model_name", sa.String(length=60), nullable=True),
        sa.Column("transcribed_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["note_id"], ["session_notes.id"]),
        sa.ForeignKeyConstraint(["counselor_id"], ["counselors.id"]),
        sa.ForeignKeyConstraint(["confirmed_by"], ["counselors.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("note_id", name="uq_transcripts_note"),
    )
    op.add_column("students", sa.Column("recording_consent_at", sa.Date(), nullable=True))
    op.add_column("students", sa.Column("recording_consent_note", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("students") as batch:
        batch.drop_column("recording_consent_note")
        batch.drop_column("recording_consent_at")
    op.drop_table("transcripts")
