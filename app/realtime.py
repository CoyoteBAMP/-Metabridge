"""Eventos en tiempo real para el panel (SSE).

Cada pestaña abierta se suscribe con una cola de asyncio: esperar mensajes no ocupa
ningún hilo del servidor. (Antes cada conexión bloqueaba un hilo del threadpool, y con
unas 40 pestañas abiertas el panel entero se congelaba.)

publish() se puede llamar desde cualquier hilo (handlers, cola de webhooks, lector de
correos): entrega el evento al event loop de cada suscriptor con call_soon_threadsafe.

Nota: vive en la memoria del proceso. Con varios workers, un evento publicado en un
proceso no llega a pestañas conectadas a otro; para eso hace falta Redis (ver DEPLOYMENT.md).
"""
import asyncio
import threading
from typing import Optional

_lock = threading.Lock()
_subscribers: dict[int, list[tuple[asyncio.AbstractEventLoop, "asyncio.Queue"]]] = {}
MAX_PENDING = 200  # si una pestaña deja de leer, no se acumulan eventos sin fin


def subscribe(user_id: int) -> "asyncio.Queue":
    """Se llama desde código async (el endpoint SSE)."""
    q: "asyncio.Queue" = asyncio.Queue(maxsize=MAX_PENDING)
    loop = asyncio.get_running_loop()
    with _lock:
        _subscribers.setdefault(user_id, []).append((loop, q))
    return q


def unsubscribe(user_id: int, q: "asyncio.Queue") -> None:
    with _lock:
        subs = _subscribers.get(user_id)
        if not subs:
            return
        subs[:] = [(loop, sq) for loop, sq in subs if sq is not q]
        if not subs:
            _subscribers.pop(user_id, None)


def _put(q: "asyncio.Queue", event: dict) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass  # pestaña que no está leyendo: se descarta, al recargar ve el estado real


def publish(user_id: int, event: dict) -> None:
    with _lock:
        subs = list(_subscribers.get(user_id, []))
    for loop, q in subs:
        try:
            loop.call_soon_threadsafe(_put, q, event)
        except RuntimeError:
            pass  # el event loop ya cerró (servidor apagándose)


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
