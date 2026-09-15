"""add flows, flow_rules tables and conversations.flow_state column

Revision ID: c1d2e3f4a5b6
Revises: b7c8d9e0f1a2
Create Date: 2026-07-28 00:00:01.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import BIGINT

revision: str = "c1d2e3f4a5b6"
down_revision: Union[str, None] = "b7c8d9e0f1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "flows",
        sa.Column("id", BIGINT(unsigned=True), primary_key=True),
        sa.Column("user_id", BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("name", sa.String(100)),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("platforms", sa.String(60), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )

    op.create_table(
        "flow_rules",
        sa.Column("id", BIGINT(unsigned=True), primary_key=True),
        sa.Column("flow_id", BIGINT(unsigned=True), sa.ForeignKey("flows.id", ondelete="CASCADE")),
        sa.Column("priority", sa.Integer(), server_default="0"),
        sa.Column("state", sa.String(50), nullable=False, server_default="start"),
        sa.Column(
            "match_type",
            sa.Enum("keyword", "regex", "any", name="flow_match_type_enum"),
            nullable=False,
            server_default="keyword",
        ),
        sa.Column("match_value", sa.Text(), nullable=True),
        sa.Column(
            "action_type",
            sa.Enum("send_template", "send_text", "set_state_only", name="flow_action_type_enum"),
            nullable=False,
            server_default="send_text",
        ),
        sa.Column("action_value", sa.Text(), nullable=True),
        sa.Column("notify_event", sa.String(60), nullable=True),
        sa.Column("next_state", sa.String(50), nullable=True),
    )

    op.add_column("conversations", sa.Column("flow_state", sa.String(50), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "flow_state")
    op.drop_table("flow_rules")
    op.drop_table("flows")
