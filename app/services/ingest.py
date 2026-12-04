from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import realtime
from app.services import profiles
from app.models.connected_account import ConnectedAccount
from app.models.contact import Contact
from app.models.conversation import Conversation
from app.models.message import Message
from app.webhook_monitor import record_event


def find_account(db: Session, platform: str, account_id: str) -> ConnectedAccount | None:
    query = db.query(ConnectedAccount).filter(
        ConnectedAccount.platform == platform,
        ConnectedAccount.active == True,
    )
    if platform == "whatsapp":
        query = query.filter(ConnectedAccount.phone_number_id == account_id)
    else:
        query = query.filter(ConnectedAccount.platform_account_id == account_id)
    return query.first()


def handle_status_update(normalized: dict, account: ConnectedAccount, db: Session) -> bool:
    message = db.query(Message).filter(Message.platform_message_id == normalized["platform_msg_id"]).first()
    if not message:
        return False

    message.status = normalized["status"]
    db.commit()
    realtime.publish(account.user_id, {"type": "status", "data": realtime.status_payload(message)})
    return True


def ingest_message(normalized: dict, account: ConnectedAccount, db: Session, raw_payload: dict = None) -> dict:
    """Guarda un mensaje ya normalizado: dedupe, upsert de Conversation, Message,
    realtime.publish y record_event. No agenda deliver_webhooks ni flow_engine.handle_inbound
    porque esos dos se disparan distinto según quién llame (BackgroundTasks en un handler HTTP
    vs. llamada directa en el hilo del poller de email)."""
    platform = normalized["platform"]

    existing = db.query(Message).filter(Message.platform_message_id == normalized["platform_msg_id"]).first()
    if existing:
        record_event(user_id=account.user_id, 
            kind="event", status="duplicate", platform=platform,
            detail=f"El mensaje {normalized['platform_msg_id']} ya estaba guardado (id={existing.id}); se ignora el duplicado.",
            payload=raw_payload,
        )
        return {"status": "duplicate", "message": None, "account": account, "conversation": None, "direction": None}

    conversation = db.query(Conversation).filter(
        Conversation.connected_account_id == account.id,
        Conversation.contact_id == normalized["from"],
    ).first()

    if not conversation:
        contact = Contact(
            user_id=account.user_id,
            name=normalized.get("contact_name"),
            phone=normalized["from"],
        )
        db.add(contact)
        db.flush()

        conversation = Conversation(
            connected_account_id=account.id,
            contact_id=normalized["from"],
            contact_name=normalized.get("contact_name"),
            crm_contact_id=contact.id,
        )
        db.add(conversation)
        db.flush()

    conversation.last_message_at = datetime.now(timezone.utc)
    if normalized.get("contact_name") and not conversation.contact_name:
        conversation.contact_name = normalized["contact_name"]

    direction = normalized["direction"]

    # Messenger e Instagram no mandan el nombre en el webhook: se pide a Meta una vez.
    if direction == "inbound" and not conversation.contact_name and platform in ("facebook", "instagram"):
        name = profiles.fetch_name(account, normalized["from"])
        if name:
            conversation.contact_name = name
            contact = db.query(Contact).filter(Contact.id == conversation.crm_contact_id).first() \
                if conversation.crm_contact_id else None
            if contact and not contact.name:
                contact.name = name
    # Si el cliente vuelve a escribir en una conversación cerrada, se reabre.
    if direction == "inbound" and conversation.status == "closed":
        conversation.status = "open"

    reply_to_message_id = None
    reply_to_platform_msg_id = normalized.get("reply_to_platform_msg_id")
    if reply_to_platform_msg_id:
        replied = db.query(Message).filter(Message.platform_message_id == reply_to_platform_msg_id).first()
        reply_to_message_id = replied.id if replied else None

    message = Message(
        conversation_id=conversation.id,
        platform_message_id=normalized["platform_msg_id"],
        direction=direction,
        type=normalized["type"],
        content=normalized["content"],
        raw_payload=raw_payload,
        reply_to_message_id=reply_to_message_id,
        sent_at=datetime.fromtimestamp(int(normalized["timestamp"]), tz=timezone.utc),
        status="sent" if direction == "outbound" else None,
    )
    db.add(message)
    db.commit()
    db.refresh(message)

    realtime.publish(account.user_id, {"type": "message", "data": realtime.message_payload(message)})

    record_event(user_id=account.user_id, 
        kind="event", status="ok", platform=platform,
        detail=(
            f"Mensaje guardado (id={message.id}) de contacto {normalized['from']}."
            if direction == "inbound" else
            f"Echo guardado (id={message.id}) para {normalized['from']}."
        ),
        payload=raw_payload,
    )

    return {"status": "ok", "message": message, "account": account, "conversation": conversation, "direction": direction}
