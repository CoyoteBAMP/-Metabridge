import logging
import threading
import time

from app.config import EMAIL_POLL_INTERVAL_SECONDS
from app.database import SessionLocal
from app.models.connected_account import ConnectedAccount
from app.services import email_service, flow_engine, ingest, media_storage
from app.tasks import deliver_webhooks
from app import shared_lock

logger = logging.getLogger(__name__)


def _poll_once() -> None:
    db = SessionLocal()
    try:
        accounts = db.query(ConnectedAccount).filter(
            ConnectedAccount.platform == "email",
            ConnectedAccount.active == True,
        ).all()
        for account in accounts:
            incoming = email_service.poll_inbox(account)
            sent = email_service.poll_sent(account)
            for normalized in incoming + sent:
                attachment_data = normalized.pop("_attachment_data", None)
                attachment_content_type = normalized.pop("_attachment_content_type", None)
                result = ingest.ingest_message(normalized, account, db)
                if result["status"] != "ok":
                    continue
                message = result["message"]
                conversation = result["conversation"]
                direction = result["direction"]
                if attachment_data:
                    media_storage.save_inbound(message.id, attachment_data, attachment_content_type)
                event = "message.received" if direction == "inbound" else "message.sent"
                deliver_webhooks(message.id, account.user_id, db, event)
                if direction == "inbound":
                    flow_engine.handle_inbound(
                        "email", account, conversation.id, message.id,
                        normalized["content"].get("text") or "", db,
                    )
    except Exception:
        logger.exception("[email_poller] error en ciclo de polling")
    finally:
        db.close()


def _loop() -> None:
    while True:
        # Con varios workers solo lee los buzones el que tiene el turno (si se cae, otro lo toma).
        try:
            my_turn = shared_lock.acquire("email_poller", ttl_seconds=EMAIL_POLL_INTERVAL_SECONDS * 3)
        except Exception:
            logger.exception("[email_poller] no se pudo consultar el turno; se intenta en el siguiente ciclo")
            my_turn = False
        if my_turn:
            _poll_once()
        time.sleep(EMAIL_POLL_INTERVAL_SECONDS)


def start() -> None:
    threading.Thread(target=_loop, daemon=True).start()
    logger.info("[email_poller] iniciado (cada %ss)", EMAIL_POLL_INTERVAL_SECONDS)
