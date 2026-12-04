"""encrypt access_token and credentials of connected_accounts

Cifra los tokens y contraseñas que ya estaban guardados en texto plano.
Usa ENCRYPTION_KEY (o la clave derivada de SECRET_KEY si no hay), igual que la app,
así que hay que correrla con el mismo .env con el que corre el servidor.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-11-23 12:00:00.000000

"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app import crypto

revision: str = "c9d0e1f2a3b4"
down_revision: Union[str, None] = "b8c9d0e1f2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _load_json(value):
    if value is None or isinstance(value, dict):
        return value
    return json.loads(value)


def _rows(conn):
    return conn.execute(sa.text("SELECT id, access_token, credentials FROM connected_accounts")).fetchall()


def _update(conn, row_id, token, creds):
    conn.execute(
        sa.text("UPDATE connected_accounts SET access_token = :t, credentials = :c WHERE id = :id"),
        {"t": token, "c": json.dumps(creds) if creds is not None else None, "id": row_id},
    )


def upgrade() -> None:
    conn = op.get_bind()
    for row_id, token, creds in _rows(conn):
        creds = _load_json(creds)
        new_token = crypto.encrypt(token) if token and not crypto.is_encrypted(token) else token
        new_creds = (
            {crypto.JSON_KEY: crypto.encrypt(json.dumps(creds))}
            if creds is not None and not crypto.is_encrypted(creds) else creds
        )
        if new_token != token or new_creds != creds:
            _update(conn, row_id, new_token, new_creds)


def downgrade() -> None:
    conn = op.get_bind()
    for row_id, token, creds in _rows(conn):
        creds = _load_json(creds)
        plain_token = crypto.decrypt(token) if token else token
        plain_creds = json.loads(crypto.decrypt(creds[crypto.JSON_KEY])) if crypto.is_encrypted(creds) else creds
        _update(conn, row_id, plain_token, plain_creds)
