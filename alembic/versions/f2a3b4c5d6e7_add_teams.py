"""equipos: owner_id y role en users

Los usuarios que ya existían quedan como dueños de su propia cuenta.
owner_id usa el mismo tipo que users.id (BIGINT UNSIGNED en bases creadas con Laravel).
Es idempotente por si una corrida anterior quedó a medias.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-11-24 14:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    columns = {c["name"]: c for c in insp.get_columns("users")}
    id_type = columns["id"]["type"] if "id" in columns else sa.Integer()

    if "owner_id" not in columns:
        op.add_column("users", sa.Column("owner_id", id_type, nullable=True))
    if "role" not in columns:
        op.add_column("users", sa.Column("role", sa.String(20), nullable=False, server_default="owner"))
    if "fk_users_owner_id" not in {fk["name"] for fk in insp.get_foreign_keys("users")}:
        op.create_foreign_key("fk_users_owner_id", "users", "users", ["owner_id"], ["id"], ondelete="CASCADE")
    if "ix_users_owner_id" not in {i["name"] for i in insp.get_indexes("users")}:
        op.create_index("ix_users_owner_id", "users", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_users_owner_id", table_name="users")
    op.drop_constraint("fk_users_owner_id", "users", type_="foreignkey")
    op.drop_column("users", "role")
    op.drop_column("users", "owner_id")
