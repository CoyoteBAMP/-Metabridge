import itertools
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Optional

_lock = threading.Lock()
_events = deque(maxlen=200)
_counter = itertools.count(1)


def record_event(
    kind: str,
    status: str,
    platform: Optional[str] = None,
    detail: Optional[str] = None,
    payload: Optional[dict] = None,
    user_id: Optional[int] = None,
) -> dict:
    """Guarda un evento en el buffer en memoria para poder verlo en /monitor.

    kind: "verify" (GET de validación) | "event" (POST con datos)
    status: "ok" | "ignored" | "account_not_found" | "forbidden" | "invalid_json" | "error"
    """
    event = {
        "id": next(_counter),
        "at": datetime.now(timezone.utc),
        "kind": kind,
        "status": status,
        "platform": platform,
        "detail": detail,
        "payload": payload,
        "user_id": user_id,
    }
    with _lock:
        _events.appendleft(event)
    return event


def get_events(user_id: int, limit: int = 100) -> list:
    """Eventos que puede ver `user_id`: los suyos completos, y los que no se pudieron
    atribuir a ninguna cuenta (p. ej. un ID de cuenta que no existe) sin el payload,
    porque ese payload puede ser de otro cliente."""
    visible = []
    with _lock:
        events = list(_events)
    for e in events:
        if e.get("user_id") == user_id:
            visible.append(e)
        elif e.get("user_id") is None:
            visible.append({**e, "payload": None})
        if len(visible) >= limit:
            break
    return visible


def clear_events() -> None:
    with _lock:
        _events.clear()
