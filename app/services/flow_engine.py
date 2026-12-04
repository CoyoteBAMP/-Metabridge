import logging
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import realtime
from app.models.conversation import Conversation
from app.models.flow import Flow, FlowRule
from app.models.message import Message
from app.models.message_template import MessageTemplate
from app.services import whatsapp, messenger, instagram, telegram, email_service, ai_assistant, alerts
from app.tasks import deliver_webhooks

logger = logging.getLogger(__name__)

SEND_FUNCS = {
    "whatsapp": whatsapp.send_text,
    "facebook": messenger.send_text,
    "instagram": instagram.send_text,
    "telegram": telegram.send_text,
    "email": email_service.send_text,
}


def _matches(rule: FlowRule, text: str) -> bool:
    """Single point of truth for how a rule decides it applies to an inbound
    message. Keeping this isolated is what lets keyword/regex matching be
    swapped later for an AI intent classifier without touching evaluate()/execute()."""
    if rule.match_type == "any":
        return True
    if not rule.match_value:
        return False
    if rule.match_type == "regex":
        try:
            return re.search(rule.match_value, text, re.IGNORECASE) is not None
        except re.error:
            logger.warning("[flow_engine] regex inválida en rule %s: %r", rule.id, rule.match_value)
            return False
    # keyword (default)
    text_lower = text.lower()
    keywords = [k.strip().lower() for k in rule.match_value.split(",") if k.strip()]
    return any(k in text_lower for k in keywords)


def evaluate(user_id: int, platform: str, conversation: Conversation, text: str, db: Session):
    state = conversation.flow_state or "start"
    flows = db.query(Flow).filter(Flow.user_id == user_id, Flow.is_active == True).all()
    flows = [f for f in flows if f.applies_to(platform)]

    for flow in flows:
        rules = sorted((r for r in flow.rules if r.state == state), key=lambda r: r.priority)
        for rule in rules:
            if _matches(rule, text):
                return rule
    return None


def _save_outbound(conversation: Conversation, text: str, result: dict, db: Session) -> Message:
    failed = bool(result.get("error"))
    alerts.check_send_result(conversation.connected_account, result)
    msg_id = (
        (result.get("messages") or [{}])[0].get("id")
        or result.get("message_id")
        or f"flow_{conversation.id}_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    )
    msg = Message(
        conversation_id=conversation.id,
        platform_message_id=str(msg_id),
        direction="outbound",
        type="text",
        content={"text": text},
        raw_payload=result,
        sent_at=datetime.now(timezone.utc),
        status="failed" if failed else "sent",
    )
    db.add(msg)
    conversation.last_message_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(msg)
    return msg


def execute(rule: FlowRule, account, platform: str, conversation: Conversation, message: Message, user_id: int, db: Session):
    send_func = SEND_FUNCS.get(platform)
    outbound_msg = None

    if rule.action_type == "send_template" and rule.action_value:
        template = db.query(MessageTemplate).filter(
            MessageTemplate.id == int(rule.action_value), MessageTemplate.user_id == user_id,
        ).first()
        if template:
            text = template.render()
            try:
                result = send_func(account, conversation.contact_id, text)
            except Exception as e:
                result = {"error": {"message": str(e)}}
            outbound_msg = _save_outbound(conversation, text, result, db)
            realtime.publish(user_id, {"type": "message", "data": realtime.message_payload(outbound_msg)})
    elif rule.action_type == "send_text" and rule.action_value:
        try:
            result = send_func(account, conversation.contact_id, rule.action_value)
        except Exception as e:
            result = {"error": {"message": str(e)}}
        outbound_msg = _save_outbound(conversation, rule.action_value, result, db)
        realtime.publish(user_id, {"type": "message", "data": realtime.message_payload(outbound_msg)})

    if rule.notify_event:
        deliver_webhooks(message.id, user_id, db, rule.notify_event)

    if rule.next_state:
        conversation.flow_state = rule.next_state
        db.commit()


def _reply_with_ai(account, platform: str, conversation: Conversation, message: Message, user_id: int, db: Session):
    if message.type != "text":
        return
    try:
        reply_text = ai_assistant.generate_reply(user_id, conversation, db)
    except Exception:
        logger.exception("[flow_engine] error generando respuesta de IA para conversation_id=%s", conversation.id)
        return
    if not reply_text:
        return

    send_func = SEND_FUNCS.get(platform)
    try:
        result = send_func(account, conversation.contact_id, reply_text)
    except Exception as e:
        result = {"error": {"message": str(e)}}
    outbound_msg = _save_outbound(conversation, reply_text, result, db)
    realtime.publish(user_id, {"type": "message", "data": realtime.message_payload(outbound_msg)})


def handle_inbound(platform: str, account, conversation_id: int, message_id: int, text: str, db: Session):
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    message = db.query(Message).filter(Message.id == message_id).first()
    if not conversation or not message:
        return

    rule = evaluate(account.user_id, platform, conversation, text, db)
    if not rule:
        # Ninguna regla determinística aplicó: la IA (si está activada para este
        # negocio) intenta responder libremente antes de dejar la conversación sin respuesta.
        _reply_with_ai(account, platform, conversation, message, account.user_id, db)
        return

    try:
        execute(rule, account, platform, conversation, message, account.user_id, db)
    except Exception as e:
        logger.error("[flow_engine] error ejecutando rule %s: %s", rule.id, e)
