"""add trigger and platforms columns to message_templates

Revision ID: a1b2c3d4e5f6
Revises: 5e1309b39971
Create Date: 2026-07-20 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "5e1309b39971"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "message_templates",
        sa.Column(
            "trigger",
            sa.Enum("always", "first_message", "manual", name="tpl_trigger_enum"),
            nullable=False,
            server_default="manual",
        ),
    )
    op.add_column(
        "message_templates",
        sa.Column("platforms", sa.String(60), nullable=True),
    )
    op.execute("UPDATE message_templates SET `trigger` = 'always' WHERE category = 'saludo'")


def downgrade() -> None:
    op.drop_column("message_templates", "platforms")
    op.drop_column("message_templates", "trigger")
