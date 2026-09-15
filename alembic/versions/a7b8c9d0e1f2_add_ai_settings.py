"""add ai_settings table

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
Create Date: 2026-09-08 00:00:02.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import BIGINT

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_settings",
        sa.Column("id", BIGINT(unsigned=True), primary_key=True),
        sa.Column("user_id", BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false()),
        sa.Column("business_context", sa.Text(), nullable=True),
        sa.Column("tone", sa.String(50), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("max_history", sa.Integer(), server_default="10"),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )


def downgrade() -> None:
    op.drop_table("ai_settings")
