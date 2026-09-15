"""drop trigger column from message_templates (auto-send replaced by flows)

Revision ID: b7c8d9e0f1a2
Revises: a1b2c3d4e5f6
Create Date: 2026-07-28 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7c8d9e0f1a2"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("message_templates", "trigger")


def downgrade() -> None:
    op.add_column(
        "message_templates",
        sa.Column(
            "trigger",
            sa.Enum("always", "first_message", "manual", name="tpl_trigger_enum"),
            nullable=False,
            server_default="manual",
        ),
    )
