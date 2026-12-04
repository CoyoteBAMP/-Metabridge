"""add event column to webhook_deliveries

Guarda el nombre del evento (message.received, message.sent o el evento
personalizado de un flujo) para poder reenviar una entrega fallida desde el panel.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-11-17 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b8c9d0e1f2a3"
down_revision: Union[str, None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("webhook_deliveries", sa.Column("event", sa.String(60), nullable=True))


def downgrade() -> None:
    op.drop_column("webhook_deliveries", "event")
