import hashlib
import hmac
import json
import logging
import queue
import threading
import time
from typing import Callable

import httpx
from sqlalchemy.orm import Session

from app.config import WEBHOOK_MAX_ATTEMPTS, WEBHOOK_RETRY_BASE_SECONDS, WEBHOOK_WORKERS

logger = logging.getLogger(__name__)


def _is_retryable(status_code: int) -> bool:
    # 5xx y 429 suelen ser temporales; otros 4xx indican que el receptor rechazó
    # el payload y reintentar no va a cambiar nada.
    return status_code >= 500 or status_code == 429


def post_with_retries(
    url: str,
    payload_json: str,
    headers: dict,
    max_attempts: int = WEBHOOK_MAX_ATTEMPTS,
    base_delay: float = WEBHOOK_RETRY_BASE_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    post: Callable = httpx.post,
) -> dict:
    """POST con reintentos y espera exponencial (base, base*2, base*4...)."""
    status_code = None
    body = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = post(url, content=payload_json, headers=headers, timeout=10)
            status_code = response.status_code
            body = response.text
            if response.is_success:
                return {"success": True, "attempts": attempt, "status_code": status_code, "body": body}
            if not _is_retryable(status_code):
                return {"success": False, "attempts": attempt, "status_code": status_code, "body": body}
        except Exception as e:
            status_code = None
            body = str(e)
            logger.warning("[webhook] intento %s/%s a %s falló: %s", attempt, max_attempts, url, e)
        if attempt < max_attempts:
            sleep(base_delay * (2 ** (attempt - 1)))
    return {"success": False, "attempts": max_attempts, "status_code": status_code, "body": body}


def _event_for(message) -> str:
    return "message.received" if message.direction == "inbound" else "message.sent"


def build_payload(message, event: str) -> dict:
    return {
        "event": event,
        "message": {
            "id": message.id,
            "direction": message.direction,
            "type": message.type,
            "content": message.content,
            "sent_at": message.sent_at.isoformat() if message.sent_at else None,
            "conversation": {
                "contact_id": message.conversation.contact_id if message.conversation else None,
                "contact_name": message.conversation.contact_name if message.conversation else None,
            },
        },
    }


def send_delivery(webhook, message, event: str, delivery, db: Session, post_func: Callable = post_with_retries,
                  notify: bool = False) -> bool:
    """Firma y envía el evento al webhook, y guarda el resultado en `delivery`.

    Si la entrega ya tenía intentos (un reenvío desde el panel), se suman.
    """
    from datetime import datetime, timezone

    payload_json = json.dumps(build_payload(message, event), default=str)
    signature = hmac.new(webhook.secret.encode(), payload_json.encode(), hashlib.sha256).hexdigest()

    previous_attempts = delivery.attempt or 0
    result = post_func(
        webhook.url,
        payload_json,
        {
            "Content-Type": "application/json",
            "X-Metabridge-Signature": f"sha256={signature}",
        },
    )
    delivery.attempt = previous_attempts + result["attempts"]
    delivery.response_status = result["status_code"]
    delivery.response_body = (result["body"] or "")[:1000]
    delivery.status = "delivered" if result["success"] else "failed"
    delivery.locked_at = None
    if result["success"]:
        delivery.delivered_at = datetime.now(timezone.utc)
    else:
        logger.error(
            "[webhook] no se pudo entregar a %s después de %s intentos: %s",
            webhook.url, result["attempts"], delivery.response_body,
        )
    db.commit()
    if notify and not result["success"]:
        from app.services import alerts
        alerts.webhook_failed(webhook, delivery)
    return result["success"]


# ---------------------------------------------------------------------------
# Cola de entregas
#
# deliver_webhooks() solo deja las entregas "pending" en la base y mete sus ids
# en la cola; uno o más hilos las mandan con reintentos. Así, si el receptor
# (por ejemplo TUIN) está caído, los reintentos no frenan al motor de flujos,
# al poller de email ni a las respuestas HTTP. Como el estado vive en la base,
# al arrancar se vuelven a encolar las que quedaron pendientes.
# ---------------------------------------------------------------------------
_queue: "queue.Queue[int]" = queue.Queue()
_workers: list = []
_workers_lock = threading.Lock()


def deliver_webhooks(message_id: int, user_id: int, db: Session, event: str = "message.received"):
    from app.models.developer_webhook import DeveloperWebhook
    from app.models.webhook_delivery import WebhookDelivery
    from app.models.message import Message

    message = db.query(Message).filter(Message.id == message_id).first()
    if not message:
        return

    webhooks = db.query(DeveloperWebhook).filter(
        DeveloperWebhook.user_id == user_id,
        DeveloperWebhook.active == True,
    ).all()

    for webhook in webhooks:
        if webhook.events and event not in webhook.events:
            continue

        delivery = WebhookDelivery(
            developer_webhook_id=webhook.id,
            message_id=message.id,
            event=event,
            attempt=0,
            status="pending",
        )
        db.add(delivery)
        db.commit()
        _queue.put(delivery.id)


LOCK_STALE_AFTER = 10 * 60  # si un proceso se cayó a medio envío, otro puede retomarla después de esto


def claim_delivery(db: Session, delivery_id: int, status: str) -> bool:
    """Marca la entrega como "en envío" de forma atómica. Solo un proceso lo logra, así que
    con varios workers (o con el reencolado al arrancar) nunca se manda dos veces."""
    from datetime import datetime, timedelta
    from sqlalchemy import or_
    from app.models.webhook_delivery import WebhookDelivery

    now = datetime.utcnow()
    claimed = (
        db.query(WebhookDelivery)
        .filter(
            WebhookDelivery.id == delivery_id,
            WebhookDelivery.status == status,
            or_(WebhookDelivery.locked_at.is_(None),
                WebhookDelivery.locked_at < now - timedelta(seconds=LOCK_STALE_AFTER)),
        )
        .update({WebhookDelivery.locked_at: now}, synchronize_session=False)
    )
    db.commit()
    return bool(claimed)


def process_delivery(delivery_id: int, session_factory=None, post_func: Callable = post_with_retries) -> str | None:
    """Envía una entrega pendiente usando su propia sesión de base de datos.
    Devuelve el estado final, o None si ya no estaba pendiente."""
    from app.models.webhook_delivery import WebhookDelivery

    if session_factory is None:
        from app.database import SessionLocal as session_factory

    db = session_factory()
    try:
        if not claim_delivery(db, delivery_id, "pending"):
            return None  # ya no está pendiente, o la está mandando otro proceso
        delivery = db.query(WebhookDelivery).filter(WebhookDelivery.id == delivery_id).first()
        if not delivery:
            return None
        if not delivery.webhook or not delivery.message:
            delivery.status = "failed"
            delivery.response_body = "El webhook o el mensaje ya no existen."
            db.commit()
            return "failed"
        if not delivery.webhook.active:
            delivery.status = "failed"
            delivery.response_body = "El webhook se desactivó antes de poder entregar el evento."
            db.commit()
            return "failed"

        event = delivery.event or _event_for(delivery.message)
        ok = send_delivery(delivery.webhook, delivery.message, event, delivery, db, post_func=post_func, notify=True)
        return "delivered" if ok else "failed"
    finally:
        db.close()


def _worker_loop():
    while True:
        delivery_id = _queue.get()
        try:
            process_delivery(delivery_id)
        except Exception:
            logger.exception("[webhook] error procesando la entrega %s", delivery_id)
        finally:
            _queue.task_done()


def _requeue_pending(session_factory, max_age_hours: int = 24) -> int:
    from datetime import datetime, timedelta
    from app.models.webhook_delivery import WebhookDelivery

    db = session_factory()
    try:
        since = datetime.utcnow() - timedelta(hours=max_age_hours)
        ids = [
            row.id for row in db.query(WebhookDelivery.id)
            .filter(WebhookDelivery.status == "pending", WebhookDelivery.created_at >= since)
            .order_by(WebhookDelivery.id)
            .all()
        ]
    finally:
        db.close()
    for delivery_id in ids:
        _queue.put(delivery_id)
    return len(ids)


def start_webhook_workers(count: int = WEBHOOK_WORKERS, session_factory=None) -> None:
    """Arranca los hilos que envían webhooks (una sola vez por proceso)."""
    with _workers_lock:
        if _workers:
            return
        if session_factory is None:
            from app.database import SessionLocal as session_factory
        try:
            recovered = _requeue_pending(session_factory)
            if recovered:
                logger.info("[webhook] se reencolaron %s entregas pendientes", recovered)
        except Exception:
            logger.exception("[webhook] no se pudieron recuperar las entregas pendientes")
        for i in range(max(1, count)):
            t = threading.Thread(target=_worker_loop, name=f"webhook-worker-{i}", daemon=True)
            t.start()
            _workers.append(t)


def queue_size() -> int:
    return _queue.qsize()


def redeliver(delivery_id: int, user_id: int, db: Session, post_func: Callable = post_with_retries) -> str:
    """Reenvía a mano una entrega fallida. Devuelve "delivered", "failed" o "not_found".

    Solo se pueden reenviar entregas fallidas de webhooks del propio usuario.
    """
    from app.models.developer_webhook import DeveloperWebhook
    from app.models.webhook_delivery import WebhookDelivery

    delivery = (
        db.query(WebhookDelivery)
        .join(DeveloperWebhook, WebhookDelivery.developer_webhook_id == DeveloperWebhook.id)
        .filter(WebhookDelivery.id == delivery_id, DeveloperWebhook.user_id == user_id)
        .first()
    )
    if not delivery or delivery.status != "failed" or not delivery.message:
        return "not_found"
    if not claim_delivery(db, delivery.id, "failed"):
        return "not_found"
    db.refresh(delivery)

    # Las entregas guardadas antes de existir la columna `event` no la tienen;
    # para esas se deduce por la dirección del mensaje.
    event = delivery.event or _event_for(delivery.message)
    ok = send_delivery(delivery.webhook, delivery.message, event, delivery, db, post_func=post_func)
    return "delivered" if ok else "failed"
