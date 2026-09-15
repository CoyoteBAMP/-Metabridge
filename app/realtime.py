import queue
import threading
from typing import Optional

_lock = threading.Lock()
_subscribers: dict[int, list["queue.Queue"]] = {}


def subscribe(user_id: int) -> "queue.Queue":
    q: "queue.Queue" = queue.Queue()
    with _lock:
        _subscribers.setdefault(user_id, []).append(q)
    return q


def unsubscribe(user_id: int, q: "queue.Queue") -> None:
    with _lock:
        subs = _subscribers.get(user_id)
        if not subs:
            return
        if q in subs:
            subs.remove(q)
        if not subs:
            _subscribers.pop(user_id, None)


def publish(user_id: int, event: dict) -> None:
    with _lock:
        subs = list(_subscribers.get(user_id, []))
    for q in subs:
        q.put(event)


def message_payload(message) -> dict:
    """Construye el dict que se manda por SSE para un Message (ver app/models/message.py)."""
    conversation = message.conversation
    account = conversation.connected_account if conversation else None
    error = None
    if message.status == "failed" and message.raw_payload:
        error = (message.raw_payload.get("error") or {}).get("message")
    reply = None
    if message.reply_to_message_id and message.reply_to_message:
        rt = message.reply_to_message
        reply = {"id": rt.id, "type": rt.type, "content": rt.content}
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "direction": message.direction,
        "type": message.type,
        "content": message.content,
        "status": message.status,
        "error": error,
        "reply_to": reply,
        "sent_at": message.sent_at.isoformat() if message.sent_at else None,
        "contact_id": conversation.contact_id if conversation else None,
        "contact_name": conversation.contact_name if conversation else None,
        "platform": account.platform if account else None,
    }


def status_payload(message) -> dict:
    return {
        "message_id": message.id,
        "conversation_id": message.conversation_id,
        "status": message.status,
    }
