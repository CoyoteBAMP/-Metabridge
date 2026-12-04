import json
import logging

from fastapi import APIRouter, Request, Depends, BackgroundTasks, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import TELEGRAM_WEBHOOK_SECRET
from app.database import get_db
from app.services import normalizer, flow_engine, ingest
from app.models.connected_account import ConnectedAccount
from app.tasks import deliver_webhooks
from app.webhook_monitor import record_event

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/api/webhook/telegram/{account_id}")
async def handle(
    account_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    x_telegram_bot_api_secret_token: str = Header(default=None),
):
    if x_telegram_bot_api_secret_token != TELEGRAM_WEBHOOK_SECRET:
        record_event(kind="event", status="forbidden", platform="telegram", detail="Secret token de Telegram inválido o ausente.")
        return JSONResponse({"status": "forbidden"}, status_code=403)

    raw_body = await request.body()
    try:
        payload = json.loads(raw_body)
    except ValueError:
        record_event(kind="event", status="invalid_json", platform="telegram", detail="El body recibido no es JSON válido.")
        return JSONResponse({"status": "invalid_json"}, status_code=400)

    account = None
    try:
        account = db.query(ConnectedAccount).filter(
            ConnectedAccount.id == account_id,
            ConnectedAccount.platform == "telegram",
            ConnectedAccount.active == True,
        ).first()
        if not account:
            record_event(
                kind="event", status="account_not_found", platform="telegram",
                detail=f"No hay ninguna ConnectedAccount de Telegram activa con id={account_id}.",
                payload=payload,
            )
            return JSONResponse({"status": "account_not_found"})

        normalized = normalizer.normalize("telegram", payload)
        if not normalized:
            record_event(user_id=account.user_id, 
                kind="event", status="ignored", platform="telegram",
                detail="El update no trae message.text (puede ser edited_message, sticker, callback_query, etc.).",
                payload=payload,
            )
            return JSONResponse({"status": "ignored"})

        result = ingest.ingest_message(normalized, account, db, raw_payload=payload)
        if result["status"] == "duplicate":
            return JSONResponse({"status": "duplicate"})

        message = result["message"]
        conversation = result["conversation"]

        background_tasks.add_task(deliver_webhooks, message.id, account.user_id, db, "message.received")
        background_tasks.add_task(
            flow_engine.handle_inbound, "telegram", account, conversation.id, message.id,
            normalized["content"].get("text") or "", db,
        )

        return JSONResponse({"status": "ok"})
    except Exception as e:
        logger.exception("[telegram webhook] error procesando payload")
        record_event(user_id=account.user_id if account else None, kind="event", status="error", platform="telegram", detail=str(e), payload=payload)
        return JSONResponse({"status": "error"}, status_code=500)
