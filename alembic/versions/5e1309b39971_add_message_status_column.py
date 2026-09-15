"""add message status column

Revision ID: 5e1309b39971
Revises:
Create Date: 2026-07-10 18:03:15.732638

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "5e1309b39971"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column(
            "status",
            sa.Enum("sent", "delivered", "read", "failed", name="message_status_enum"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("messages", "status")
