import json
import logging

from fastapi import APIRouter, Request, Depends, BackgroundTasks
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.config import META_VERIFY_TOKEN, META_APP_SECRET
from app.database import get_db
from app.security import verify_meta_signature
from app.services import normalizer, flow_engine, ingest
from app.tasks import deliver_webhooks
from app.webhook_monitor import record_event

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/api/webhook/meta")
def verify(request: Request):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    ok = mode == "subscribe" and token == META_VERIFY_TOKEN
    record_event(
        kind="verify",
        status="ok" if ok else "forbidden",
        detail=f"hub.mode={mode!r} token_recibido={token!r} coincide={token == META_VERIFY_TOKEN}",
    )
    if ok:
        return PlainTextResponse(challenge)
    return PlainTextResponse("Forbidden", status_code=403)


@router.post("/api/webhook/meta")
async def handle(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    raw_body = await request.body()

    if META_APP_SECRET:
        if not verify_meta_signature(raw_body, request.headers.get("X-Hub-Signature-256"), META_APP_SECRET):
            logger.warning("[webhook] firma X-Hub-Signature-256 inválida o ausente; se rechaza la petición")
            record_event(
                kind="event", status="forbidden",
                detail="Firma X-Hub-Signature-256 inválida o ausente. Revisa que META_APP_SECRET sea el App Secret de tu app de Meta.",
            )
            return JSONResponse({"status": "forbidden"}, status_code=403)
    else:
        logger.warning("[webhook] META_APP_SECRET no está configurado: no se valida la firma de Meta")

    try:
        payload = json.loads(raw_body)
    except ValueError:
        logger.warning("[webhook] body no es JSON válido (%s bytes)", len(raw_body))
        record_event(kind="event", status="invalid_json", detail="El body recibido no es JSON válido.")
        return JSONResponse({"status": "invalid_json"}, status_code=400)

    # El payload trae mensajes, nombres y teléfonos de los clientes finales: no va al log
    # (queda en el monitor del panel, que solo se lo muestra al dueño de la cuenta).
    logger.info("[webhook] evento recibido de Meta: object=%s", payload.get("object") if isinstance(payload, dict) else None)

    account = None
    try:
        platform = normalizer.detect_platform(payload)
        logger.info("[webhook] plataforma: %s", platform)

        if not platform:
            record_event(
                kind="event", status="ignored",
                detail="No se pudo detectar la plataforma: la estructura del payload no coincide con whatsapp/facebook/instagram.",
                payload=payload,
            )
            return JSONResponse({"status": "ignored"})

        normalized = normalizer.normalize(platform, payload)
        if not normalized:
            record_event(
                kind="event", status="ignored", platform=platform,
                detail=_describe_ignored(payload),
                payload=payload,
            )
            return JSONResponse({"status": "ignored"})

        account = ingest.find_account(db, platform, normalized["account_id"])
        if not account:
            record_event(
                kind="event", status="account_not_found", platform=platform,
                detail=(
                    f"No hay ninguna ConnectedAccount activa con platform_account_id='{normalized['account_id']}'. "
                    "Ese es el ID que Meta mandó en el payload (entry[0].id) — compáralo con el que guardaste al conectar la cuenta."
                ),
                payload=payload,
            )
            return JSONResponse({"status": "account_not_found"})

        if normalized["kind"] == "status":
            updated = ingest.handle_status_update(normalized, account, db)
            record_event(user_id=account.user_id, 
                kind="event", status="ok" if updated else "ignored", platform=platform,
                detail=(
                    f"Estado actualizado a '{normalized['status']}' para el mensaje {normalized['platform_msg_id']}."
                    if updated else
                    f"Llegó un status '{normalized['status']}' para {normalized['platform_msg_id']} pero no hay ningún Message local con ese id."
                ),
                payload=payload,
            )
            return JSONResponse({"status": "ok"})

        # kind == "message"
        result = ingest.ingest_message(normalized, account, db, raw_payload=payload)
        if result["status"] == "duplicate":
            return JSONResponse({"status": "duplicate"})

        message = result["message"]
        conversation = result["conversation"]
        direction = result["direction"]

        event_name = "message.received" if direction == "inbound" else "message.sent"
        background_tasks.add_task(deliver_webhooks, message.id, account.user_id, db, event_name)
        if direction == "inbound" and normalized["type"] == "text":
            background_tasks.add_task(
                flow_engine.handle_inbound, platform, account, conversation.id, message.id,
                normalized["content"].get("text") or "", db,
            )

        return JSONResponse({"status": "ok"})
    except Exception as e:
        logger.exception("[webhook] error procesando payload")
        record_event(user_id=account.user_id if account else None, kind="event", status="error", detail=str(e), payload=payload)
        # El detalle del error queda en el log y en el monitor; a quien llama no se le expone.
        return JSONResponse({"status": "error"}, status_code=500)


def _describe_ignored(payload: dict) -> str:
    try:
        entry = payload["entry"][0]
        if entry.get("messaging"):
            messaging = entry["messaging"][0]
        elif entry.get("changes"):
            messaging = entry["changes"][0]["value"]
        else:
            messaging = entry
    except (KeyError, IndexError):
        return "No se pudo interpretar el payload (estructura inesperada)."

    if "read" in messaging:
        return "Es un evento de 'leído' (read receipt) — normal, no trae texto de mensaje. No es un bug."
    if "delivery" in messaging:
        return "Es una confirmación de entrega (delivery) — normal, no trae texto de mensaje. No es un bug."
    if "reaction" in messaging:
        return "Es una reacción (like/emoji) a un mensaje — no genera un mensaje nuevo."
    if "message" not in messaging:
        return f"El evento no trae 'message'. Claves presentes: {list(messaging.keys())}."
    return "El evento trae 'message' pero con un formato que el normalizador no reconoce todavía."
