"""inbox: estado de conversación, no leídos y notas internas

- conversations.status: open | pending | closed (las existentes quedan abiertas).
- conversations.last_read_at: para contar mensajes sin leer. Las existentes se marcan
  como leídas hasta su último mensaje, para no amanecer con todo "sin leer".
- conversation_notes: notas internas del equipo.

Las llaves foráneas usan el mismo tipo que la columna `id` a la que apuntan (en bases
creadas originalmente con Laravel es BIGINT UNSIGNED; MySQL rechaza tipos distintos).
Es idempotente: si una corrida anterior quedó a medias, continúa desde donde se quedó.

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-11-24 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, None] = "d0e1f2a3b4c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _id_type(insp, table: str):
    """Tipo real de `table.id` en la base (BIGINT UNSIGNED, INTEGER, ...)."""
    for col in insp.get_columns(table):
        if col["name"] == "id":
            return col["type"]
    return sa.Integer()


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    columns = {c["name"] for c in insp.get_columns("conversations")}
    indexes = {i["name"] for i in insp.get_indexes("conversations")}

    if "status" not in columns:
        op.add_column("conversations", sa.Column("status", sa.String(20), nullable=False, server_default="open"))
    if "last_read_at" not in columns:
        op.add_column("conversations", sa.Column("last_read_at", sa.DateTime(), nullable=True))
        op.execute("UPDATE conversations SET last_read_at = last_message_at")
    if "ix_conversations_status" not in indexes:
        op.create_index("ix_conversations_status", "conversations", ["status"])

    if not insp.has_table("conversation_notes"):
        op.create_table(
            "conversation_notes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", _id_type(insp, "conversations"),
                      sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", _id_type(insp, "users"),
                      sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_conversation_notes_conversation_id", "conversation_notes", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_conversation_notes_conversation_id", table_name="conversation_notes")
    op.drop_table("conversation_notes")
    op.drop_index("ix_conversations_status", table_name="conversations")
    op.drop_column("conversations", "last_read_at")
    op.drop_column("conversations", "status")
