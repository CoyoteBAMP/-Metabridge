"""add contacts table and conversations.crm_contact_id column, backfill

Revision ID: f1a2b3c4d5e6
Revises: e5f6a7b8c9d0
Create Date: 2026-09-08 00:00:01.000000

"""
from datetime import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import BIGINT

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", BIGINT(unsigned=True), primary_key=True),
        sa.Column("user_id", BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("name", sa.String(150), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("tags", sa.String(500), nullable=True),
        sa.Column(
            "pipeline_stage",
            sa.Enum("lead", "contacted", "negotiating", "won", "lost", name="contact_pipeline_stage_enum"),
            nullable=False,
            server_default="lead",
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("custom_fields", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )

    op.add_column("conversations", sa.Column("crm_contact_id", BIGINT(unsigned=True), nullable=True))
    op.create_foreign_key(
        "fk_conversations_crm_contact_id",
        "conversations", "contacts",
        ["crm_contact_id"], ["id"],
        ondelete="SET NULL",
    )

    # Backfill: crear un Contact por cada Conversation existente y linkearlo.
    # Se hace fila por fila (no con un JOIN en SQL) para evitar matches falsos
    # entre conversaciones que compartan contact_id/contact_name.
    conn = op.get_bind()
    contacts_table = sa.table(
        "contacts",
        sa.column("id", BIGINT(unsigned=True)),
        sa.column("user_id", BIGINT(unsigned=True)),
        sa.column("name", sa.String),
        sa.column("phone", sa.String),
        sa.column("pipeline_stage", sa.String),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )

    rows = conn.execute(sa.text(
        """
        SELECT c.id AS conversation_id, c.contact_id, c.contact_name, ca.user_id
        FROM conversations c
        JOIN connected_accounts ca ON ca.id = c.connected_account_id
        """
    )).fetchall()

    now = datetime.utcnow()
    for row in rows:
        conn.execute(
            contacts_table.insert().values(
                user_id=row.user_id,
                name=row.contact_name,
                phone=row.contact_id,
                pipeline_stage="lead",
                created_at=now,
                updated_at=now,
            )
        )
        new_contact_id = conn.execute(sa.text("SELECT LAST_INSERT_ID()")).scalar()
        conn.execute(
            sa.text("UPDATE conversations SET crm_contact_id = :cid WHERE id = :conv_id"),
            {"cid": new_contact_id, "conv_id": row.conversation_id},
        )


def downgrade() -> None:
    op.drop_constraint("fk_conversations_crm_contact_id", "conversations", type_="foreignkey")
    op.drop_column("conversations", "crm_contact_id")
    op.drop_table("contacts")
