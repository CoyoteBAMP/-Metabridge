"""add telegram/email to platform_enum and credentials column to connected_accounts

Revision ID: d3e4f5a6b7c8
Revises: c1d2e3f4a5b6
Create Date: 2026-08-04 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, None] = "c1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "connected_accounts",
        "platform",
        existing_type=sa.Enum("whatsapp", "facebook", "instagram", name="platform_enum"),
        type_=sa.Enum("whatsapp", "facebook", "instagram", "telegram", "email", name="platform_enum"),
    )
    op.add_column("connected_accounts", sa.Column("credentials", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("connected_accounts", "credentials")
    op.alter_column(
        "connected_accounts",
        "platform",
        existing_type=sa.Enum("whatsapp", "facebook", "instagram", "telegram", "email", name="platform_enum"),
        type_=sa.Enum("whatsapp", "facebook", "instagram", name="platform_enum"),
    )
