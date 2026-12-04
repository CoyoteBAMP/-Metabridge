from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.deps import get_api_user
from app import realtime
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.message_template import MessageTemplate
from app.services import whatsapp, messenger, instagram, telegram, email_service, alerts
from app.tasks import deliver_webhooks

router = APIRouter()

SEND_FUNCS = {
    "whatsapp": whatsapp.send_text,
    "facebook": messenger.send_text,
    "instagram": instagram.send_text,
    "telegram": telegram.send_text,
    "email": email_service.send_text,
}


class SendTemplateRequest(BaseModel):
    platform: str
    to: str
    template_id: int
    variables: dict = {}
    account_id: Optional[int] = None


@router.get("/templates")
def index(db: Session = Depends(get_db), current_user=Depends(get_api_user)):
    tpls = db.query(MessageTemplate).filter(MessageTemplate.user_id == current_user.tenant_id).all()
    return [
        {
            "id": t.id,
            "name": t.name,
            "category": t.category,
            "platforms": t.platform_list,
            "body": t.body,
            "required_variables": t.required_variables,
        }
        for t in tpls
    ]


@router.post("/templates/send")
def send(
    body: SendTemplateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user=Depends(get_api_user),
):
    if body.platform not in SEND_FUNCS:
        raise HTTPException(status_code=422, detail="Plataforma inválida. Usa whatsapp, facebook, instagram, telegram o email.")

    accounts_query = db.query(ConnectedAccount).filter(
        ConnectedAccount.user_id == current_user.tenant_id,
        ConnectedAccount.platform == body.platform,
        ConnectedAccount.active == True,
    )
    if body.account_id is not None:
        account = accounts_query.filter(ConnectedAccount.id == body.account_id).first()
        if not account:
            raise HTTPException(status_code=404, detail="Cuenta no encontrada, inactiva o de otra plataforma.")
    else:
        accounts = accounts_query.all()
        if not accounts:
            raise HTTPException(status_code=404, detail=f"No tienes ninguna cuenta activa de {body.platform}.")
        if len(accounts) > 1:
            raise HTTPException(
                status_code=422,
                detail=f"Tienes varias cuentas activas de {body.platform}; especifica account_id.",
            )
        account = accounts[0]

    template = db.query(MessageTemplate).filter(
        MessageTemplate.id == body.template_id,
        MessageTemplate.user_id == current_user.tenant_id,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada.")
    if not template.applies_to(body.platform):
        raise HTTPException(status_code=422, detail=f"Esta plantilla no aplica a {body.platform}.")

    missing = [v for v in template.required_variables if v not in body.variables]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Faltan variables para renderizar la plantilla: {', '.join(missing)}.",
        )

    text = template.render(body.variables)

    try:
        result = SEND_FUNCS[body.platform](account, body.to, text)
    except Exception as e:
        result = {"error": {"message": f"No se pudo contactar la API de {body.platform}: {e}"}}

    conversation = db.query(Conversation).filter(
        Conversation.connected_account_id == account.id,
        Conversation.contact_id == body.to,
    ).first()
    if not conversation:
        conversation = Conversation(connected_account_id=account.id, contact_id=body.to)
        db.add(conversation)
        db.flush()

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
        type="template",
        content={
            "text": text,
            "template_id": template.id,
            "template_name": template.name,
            "variables": body.variables,
        },
        raw_payload=result,
        sent_at=datetime.now(timezone.utc),
        status="failed" if failed else "sent",
    )
    db.add(msg)
    conversation.last_message_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(msg)

    background_tasks.add_task(deliver_webhooks, msg.id, current_user.tenant_id, db, "message.sent")
    realtime.publish(current_user.tenant_id, {"type": "message", "data": realtime.message_payload(msg)})

    return {"status": "failed" if failed else "sent", "rendered_text": text, "result": result}
