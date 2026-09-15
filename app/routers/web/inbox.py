from app.templating import templates
from datetime import datetime, timezone
from fastapi import APIRouter, Request, Depends, Form, File, UploadFile, BackgroundTasks, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import require_auth, base_context, check_csrf
from app import realtime
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.message_template import MessageTemplate
from app.services import whatsapp, messenger, instagram, telegram, email_service, media_storage
from app.tasks import deliver_webhooks
from app.webhook_monitor import record_event

router = APIRouter()

MEDIA_SENDERS = {
    "whatsapp": {"image": whatsapp.send_image, "video": whatsapp.send_video, "audio": whatsapp.send_audio},
    "facebook": {"image": messenger.send_image, "video": messenger.send_video, "audio": messenger.send_audio},
    "instagram": {"image": instagram.send_image, "video": instagram.send_video, "audio": instagram.send_audio},
    "telegram": {"image": telegram.send_photo, "video": telegram.send_video, "audio": telegram.send_audio},
    "email": {"image": email_service.send_image, "video": email_service.send_video, "audio": email_service.send_audio},
}


def _account_ids(user_id: int, db: Session) -> list[int]:
    return [a.id for a in db.query(ConnectedAccount.id).filter(ConnectedAccount.user_id == user_id).all()]


@router.get("/inbox", response_class=HTMLResponse)
async def index(request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth), page: int = 1):
    ids = _account_ids(current_user.id, db)
    per_page = 20
    offset = (page - 1) * per_page

    convs = (
        db.query(Conversation)
        .filter(Conversation.connected_account_id.in_(ids))
        .options(joinedload(Conversation.connected_account), joinedload(Conversation.messages))
        .order_by(Conversation.last_message_at.desc())
        .offset(offset).limit(per_page).all()
    ) if ids else []

    total = db.query(Conversation).filter(Conversation.connected_account_id.in_(ids)).count() if ids else 0

    ctx = base_context(request, current_user)
    ctx.update({"conversations": convs, "page": page, "total": total, "per_page": per_page})
    return templates.TemplateResponse("inbox/index.html", ctx)


@router.get("/inbox/{conv_id}", response_class=HTMLResponse)
async def show(conv_id: int, request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    ids = _account_ids(current_user.id, db)

    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conv_id, Conversation.connected_account_id.in_(ids))
        .options(joinedload(Conversation.connected_account), joinedload(Conversation.contact))
        .first()
    )
    if not conversation:
        return RedirectResponse("/inbox", status_code=302)

    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conv_id)
        .options(joinedload(Message.reply_to_message))
        .order_by(Message.sent_at)
        .all()
    )

    sidebar_convs = (
        db.query(Conversation)
        .filter(Conversation.connected_account_id.in_(ids))
        .options(joinedload(Conversation.connected_account), joinedload(Conversation.messages))
        .order_by(Conversation.last_message_at.desc())
        .limit(30).all()
    )

    all_templates = db.query(MessageTemplate).filter(
        MessageTemplate.user_id == current_user.id
    ).order_by(MessageTemplate.category, MessageTemplate.name).all()
    msg_templates = [t for t in all_templates if t.applies_to(conversation.connected_account.platform)]

    ctx = base_context(request, current_user)
    ctx.update({
        "conversation": conversation,
        "messages": messages,
        "conversations": sidebar_convs,
        "templates": msg_templates,
    })
    return templates.TemplateResponse("inbox/show.html", ctx)


@router.post("/inbox/{conv_id}/send")
async def send(
    conv_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    text: str = Form(""),
    csrf_token: str = Form(...),
    media: UploadFile | None = File(None),
    reply_to_message_id: str = Form(""),
):
    check_csrf(request, csrf_token)
    ids = _account_ids(current_user.id, db)

    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conv_id, Conversation.connected_account_id.in_(ids))
        .options(joinedload(Conversation.connected_account))
        .first()
    )
    if not conversation:
        return RedirectResponse("/inbox", status_code=302)

    account = conversation.connected_account
    msg_type = "text"
    content = {"text": text}

    reply_target = None
    if reply_to_message_id.strip().isdigit():
        reply_target = db.query(Message).filter(
            Message.id == int(reply_to_message_id), Message.conversation_id == conversation.id,
        ).first()
    reply_to = reply_target.platform_message_id if reply_target else None

    try:
        if media and media.filename:
            public_url, _ = media_storage.save_upload(media)
            msg_type = media_storage.guess_type(media.content_type or "")
            if msg_type not in ("image", "video", "audio"):
                raise HTTPException(status_code=400, detail=f"{account.platform} no soporta el envío de este tipo de archivo todavía.")
            content = {"url": public_url, "caption": text or None}
            sender = MEDIA_SENDERS.get(account.platform, {}).get(msg_type)
            if not sender:
                result = {"error": {"message": f"{account.platform} no soporta el envío de {msg_type} todavía."}}
            else:
                result = sender(account, conversation.contact_id, public_url, text or None, reply_to)
        elif account.platform == "whatsapp":
            result = whatsapp.send_text(account, conversation.contact_id, text, reply_to)
        elif account.platform == "facebook":
            result = messenger.send_text(account, conversation.contact_id, text, reply_to)
        elif account.platform == "instagram":
            result = instagram.send_text(account, conversation.contact_id, text, reply_to)
        elif account.platform == "telegram":
            result = telegram.send_text(account, conversation.contact_id, text, reply_to)
        else:
            result = email_service.send_text(account, conversation.contact_id, text)
    except HTTPException:
        raise
    except Exception as e:
        result = {"error": {"message": f"No se pudo contactar la API de {account.platform}: {e}"}}

    failed = bool(result.get("error"))
    msg_id = (result.get("messages", [{}]) or [{}])[0].get("id") or result.get("message_id") or f"out_{conv_id}_{int(datetime.now(timezone.utc).timestamp() * 1000)}"

    msg = Message(
        conversation_id=conversation.id,
        platform_message_id=str(msg_id),
        direction="outbound",
        type=msg_type,
        content=content,
        raw_payload=result,
        reply_to_message_id=reply_target.id if reply_target else None,
        sent_at=datetime.now(timezone.utc),
        status="failed" if failed else "sent",
    )
    db.add(msg)
    conversation.last_message_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(msg)

    record_event(
        kind="send", status="error" if failed else "ok", platform=account.platform,
        detail=(
            f"Error al enviar a {conversation.contact_id}: {result.get('error', {}).get('message', result)}"
            if failed else
            f"Mensaje enviado (id={msg.id}) a {conversation.contact_id} desde /inbox."
        ),
        payload=result,
    )

    background_tasks.add_task(deliver_webhooks, msg.id, current_user.id, db, "message.sent")
    realtime.publish(current_user.id, {"type": "message", "data": realtime.message_payload(msg)})

    return RedirectResponse(f"/inbox/{conv_id}", status_code=302)

