"""estado compartido entre procesos: candado de entregas, límites y turnos

- webhook_deliveries.locked_at: un proceso "toma" la entrega antes de enviarla,
  así dos workers nunca mandan la misma entrega.
- rate_limit_hits: contadores de límites de peticiones/login cuando RATE_LIMIT_BACKEND=database.
- app_locks: turno para tareas que deben correr en un solo proceso (lector de correos).

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-11-24 16:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a3b4c5d6e7f8"
down_revision: Union[str, None] = "f2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("webhook_deliveries", sa.Column("locked_at", sa.DateTime(), nullable=True))
    op.create_table(
        "rate_limit_hits",
        sa.Column("key", sa.String(191), primary_key=True),
        sa.Column("window_start", sa.Integer(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "app_locks",
        sa.Column("name", sa.String(100), primary_key=True),
        sa.Column("holder", sa.String(100), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_locks")
    op.drop_table("rate_limit_hits")
    op.drop_column("webhook_deliveries", "locked_at")
