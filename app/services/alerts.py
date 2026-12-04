"""Avisos por correo al dueño de la cuenta cuando algo deja de funcionar solo.

- Un webhook falló después de todos sus reintentos.
- Una cuenta conectada rechaza las credenciales (token vencido o revocado, contraseña cambiada).

Cada aviso tiene un enfriamiento (ALERT_COOLDOWN_SECONDS, por defecto 1 hora) por
webhook o por cuenta, para no llenarle la bandeja al dueño si falla muchas veces seguidas.
"""
import logging
import threading
import time

from app import mailer
from app.config import ALERT_COOLDOWN_SECONDS, APP_NAME, APP_URL

logger = logging.getLogger(__name__)

_last_sent: dict[str, float] = {}
_lock = threading.Lock()

PLATFORM_LABELS = {"whatsapp": "WhatsApp", "facebook": "Messenger", "instagram": "Instagram",
                   "telegram": "Telegram", "email": "Email"}


def _should_send(key: str, now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    with _lock:
        last = _last_sent.get(key)
        if last is not None and now - last < ALERT_COOLDOWN_SECONDS:
            return False
        _last_sent[key] = now
        return True


def _send_async(to: str, subject: str, text: str) -> None:
    threading.Thread(target=mailer.send, args=(to, subject, text), daemon=True, name="alert-mail").start()


def is_auth_error(result: dict) -> bool:
    """¿El error de la plataforma significa que las credenciales ya no sirven?"""
    err = (result or {}).get("error")
    if not isinstance(err, dict):
        return False
    msg = str(err.get("message") or "").lower()
    if err.get("code") == 190 or err.get("type") == "OAuthException":  # Meta: token inválido o vencido
        return True
    if msg.startswith("unauthorized"):  # Telegram: token del bot revocado
        return True
    return "535" in msg or "authentication failed" in msg or "username and password not accepted" in msg  # SMTP


def webhook_failed(webhook, delivery) -> bool:
    """Se llama cuando una entrega quedó fallida después de todos los reintentos."""
    owner = getattr(webhook, "user", None)
    if not owner or not owner.email or not _should_send(f"webhook:{webhook.id}"):
        return False
    _send_async(
        owner.email,
        f"[{APP_NAME}] Tu webhook no está respondiendo",
        f"Hola {owner.name},\n\n"
        f"No pudimos entregar un evento ({delivery.event or 'mensaje'}) a tu webhook:\n{webhook.url}\n\n"
        f"Lo intentamos {delivery.attempt} veces. Última respuesta: "
        f"{delivery.response_status or 'sin respuesta (el servidor no contestó)'}.\n\n"
        f"Cuando tu sistema vuelva a estar disponible, puedes reenviar los eventos fallidos desde:\n"
        f"{str(APP_URL).rstrip('/')}/webhooks\n\n"
        "No te volveremos a avisar de este webhook durante la próxima hora.",
    )
    return True


def check_send_result(account, result: dict) -> bool:
    """Revisa el resultado de un envío; si la cuenta rechazó las credenciales, avisa al dueño."""
    if not account or not is_auth_error(result):
        return False
    owner = getattr(account, "user", None)
    if not owner or not owner.email or not _should_send(f"account:{account.id}"):
        return False
    platform = PLATFORM_LABELS.get(account.platform, account.platform)
    logger.warning("[alerts] la cuenta %s (%s) rechazó las credenciales", account.id, account.platform)
    _send_async(
        owner.email,
        f"[{APP_NAME}] Tu cuenta de {platform} necesita volver a conectarse",
        f"Hola {owner.name},\n\n"
        f"La cuenta de {platform} \"{account.name or account.platform_account_id or account.id}\" rechazó las "
        "credenciales al intentar enviar un mensaje. Suele pasar cuando el token vence o se revoca, "
        "o cuando cambia la contraseña del correo.\n\n"
        "Mientras no la actualices, los mensajes a tus clientes por esa cuenta no van a salir.\n\n"
        f"Actualízala aquí: {str(APP_URL).rstrip('/')}/accounts\n",
    )
    return True
