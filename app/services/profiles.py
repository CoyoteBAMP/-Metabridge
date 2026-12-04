"""Nombre de quien escribe en Messenger e Instagram.

Los webhooks de Meta para Messenger e Instagram solo traen el identificador del
remitente (PSID / IGSID), nunca el nombre. Para mostrarlo hay que pedirlo a la
API de perfiles con el token de la cuenta. Se pide una sola vez por conversación
(cuando todavía no tiene nombre) y se guarda.
"""
import logging
import threading
import time

import httpx

logger = logging.getLogger(__name__)

MESSENGER_PROFILE_URL = "https://graph.facebook.com/v19.0/{id}"
INSTAGRAM_PROFILE_URL = "https://graph.instagram.com/v21.0/{id}"
RETRY_AFTER_FAILURE = 60 * 60  # si Meta no da el nombre, no se vuelve a preguntar en 1 hora

_failed: dict[str, float] = {}
_lock = threading.Lock()


def _recently_failed(key: str) -> bool:
    with _lock:
        t = _failed.get(key)
        return t is not None and time.monotonic() - t < RETRY_AFTER_FAILURE


def _mark_failed(key: str) -> None:
    with _lock:
        _failed[key] = time.monotonic()


def _get(url: str, token: str, fields: str) -> dict:
    r = httpx.get(url, params={"fields": fields}, headers={"Authorization": f"Bearer {token}"}, timeout=5)
    data = r.json()
    if not r.is_success or "error" in data:
        raise ValueError((data.get("error") or {}).get("message") or f"HTTP {r.status_code}")
    return data


def fetch_name(account, contact_id: str) -> str | None:
    """Devuelve el nombre del contacto en Messenger/Instagram, o None si no se pudo obtener."""
    platform = getattr(account, "platform", None)
    if platform not in ("facebook", "instagram") or not contact_id or not account.access_token:
        return None
    key = f"{account.id}:{contact_id}"
    if _recently_failed(key):
        return None
    try:
        if platform == "facebook":
            data = _get(MESSENGER_PROFILE_URL.format(id=contact_id), account.access_token, "first_name,last_name,name")
            name = data.get("name") or " ".join(filter(None, [data.get("first_name"), data.get("last_name")]))
        else:
            data = _get(INSTAGRAM_PROFILE_URL.format(id=contact_id), account.access_token, "name,username")
            name = data.get("name") or (f"@{data['username']}" if data.get("username") else None)
        name = (name or "").strip()
        if name:
            return name[:255]
    except Exception as e:
        logger.warning("[profiles] no se pudo obtener el nombre de %s en %s: %s", contact_id, platform, e)
    _mark_failed(key)
    return None
