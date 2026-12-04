from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_api_user
from app import realtime
from app.models.connected_account import ConnectedAccount
from app.models.contact import Contact
from app.models.conversation import Conversation
from app.models.message import Message
from app.services import whatsapp, messenger, instagram, telegram, email_service, alerts
from app.tasks import deliver_webhooks
from app.webhook_monitor import record_event

router = APIRouter()

MEDIA_SENDERS = {
    "facebook": {"image": messenger.send_image, "video": messenger.send_video, "audio": messenger.send_audio},
    "instagram": {"image": instagram.send_image, "video": instagram.send_video, "audio": instagram.send_audio},
    "telegram": {"image": telegram.send_photo, "video": telegram.send_video, "audio": telegram.send_audio},
    "email": {"image": email_service.send_image, "video": email_service.send_video, "audio": email_service.send_audio},
}


class SendMessageRequest(BaseModel):
    account_id: int
    to: str
    type: str
    content: dict
    reply_to_message_id: int | None = None


@router.post("/messages/send")
def send(
    body: SendMessageRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user=Depends(get_api_user),
):
    account = db.query(ConnectedAccount).filter(
        ConnectedAccount.id == body.account_id,
        ConnectedAccount.user_id == current_user.tenant_id,
        ConnectedAccount.active == True,
    ).first()

    if not account:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada o inactiva.")

    conversation = db.query(Conversation).filter(
        Conversation.connected_account_id == account.id,
        Conversation.contact_id == body.to,
    ).first()
    if not conversation:
        contact = Contact(user_id=current_user.tenant_id, phone=body.to)
        db.add(contact)
        db.flush()
        conversation = Conversation(connected_account_id=account.id, contact_id=body.to, crm_contact_id=contact.id)
        db.add(conversation)
        db.flush()

    reply_target = None
    if body.reply_to_message_id:
        reply_target = db.query(Message).filter(
            Message.id == body.reply_to_message_id, Message.conversation_id == conversation.id,
        ).first()
    reply_to = reply_target.platform_message_id if reply_target else None

    try:
        if body.type in ("image", "video", "audio"):
            sender = MEDIA_SENDERS.get(account.platform, {}).get(body.type)
            if not sender:
                result = {"error": {"message": f"{account.platform} no soporta el envío de {body.type} todavía."}}
            else:
                result = sender(account, body.to, body.content.get("url"), body.content.get("caption"), reply_to)
        elif account.platform == "whatsapp":
            result = whatsapp.send_text(account, body.to, body.content.get("text", ""), reply_to)
        elif account.platform == "facebook":
            result = messenger.send_text(account, body.to, body.content.get("text", ""), reply_to)
        elif account.platform == "instagram":
            result = instagram.send_text(account, body.to, body.content.get("text", ""), reply_to)
        elif account.platform == "telegram":
            result = telegram.send_text(account, body.to, body.content.get("text", ""), reply_to)
        else:
            result = email_service.send_text(account, body.to, body.content.get("text", ""))
    except Exception as e:
        result = {"error": {"message": f"No se pudo contactar la API de {account.platform}: {e}"}}

    failed = bool(result.get("error"))
    alerts.check_send_result(account, result)
    msg_id = (
        (result.get("messages") or [{}])[0].get("id")
        or result.get("message_id")
        or f"out_{body.to}_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    )
    msg = Message(
        conversation_id=conversation.id,
        platform_message_id=str(msg_id),
        direction="outbound",
        type=body.type,
        content=body.content,
        raw_payload=result,
        reply_to_message_id=reply_target.id if reply_target else None,
        sent_at=datetime.now(timezone.utc),
        status="failed" if failed else "sent",
    )
    db.add(msg)
    conversation.last_message_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(msg)

    record_event(user_id=current_user.tenant_id, 
        kind="send", status="error" if failed else "ok", platform=account.platform,
        detail=(
            f"Error al enviar a {body.to}: {result.get('error', {}).get('message', result)}"
            if failed else
            f"Mensaje enviado (id={msg.id}) a {body.to} desde la API pública."
        ),
        payload=result,
    )

    background_tasks.add_task(deliver_webhooks, msg.id, current_user.tenant_id, db, "message.sent")
    realtime.publish(current_user.tenant_id, {"type": "message", "data": realtime.message_payload(msg)})

    return {"status": "failed" if failed else "sent", "result": result}
