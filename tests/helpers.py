"""Base de datos SQLite en memoria con todas las tablas, para pruebas que necesitan una DB real."""
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registra todos los modelos en Base.metadata)
from app.models.base import Base
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.developer_webhook import DeveloperWebhook
from app.models.message import Message
from app.models.user import User


def sqlite_session_factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


def seed_message(db, webhook_url="https://tuin.example/api/thirdparty/metabridge/webhook", active=True, events=None):
    """Crea usuario, cuenta, conversación, mensaje entrante y un webhook. Devuelve (user, webhook, message)."""
    user = User(name="Ana", email="ana@example.com", password="x", api_key="mb_live_test")
    db.add(user)
    db.flush()
    account = ConnectedAccount(user_id=user.id, platform="whatsapp", active=True)
    db.add(account)
    db.flush()
    conversation = Conversation(connected_account_id=account.id, contact_id="5215512345678", contact_name="Luis")
    db.add(conversation)
    db.flush()
    message = Message(
        conversation_id=conversation.id, platform_message_id="wamid.1", direction="inbound",
        type="text", content={"text": "Hola, me interesa la casa"}, sent_at=datetime(2026, 11, 20, 10, 0),
    )
    db.add(message)
    webhook = DeveloperWebhook(user_id=user.id, url=webhook_url, secret="whsec_prueba", events=events, active=active)
    db.add(webhook)
    db.commit()
    return user, webhook, message
