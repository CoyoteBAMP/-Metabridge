"""Correos del sistema (recuperar contraseña, verificar correo, avisos).

No confundir con app/services/email_service.py, que manda los mensajes de las
cuentas de email que conectan los clientes. Esto usa el SMTP propio de Metabridge
(variables MAIL_* del .env).
"""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.config import (
    APP_NAME, IS_PRODUCTION, MAIL_FROM, MAIL_HOST, MAIL_PASSWORD, MAIL_PORT, MAIL_USE_SSL, MAIL_USERNAME,
)

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(MAIL_HOST and MAIL_FROM)


def send(to: str, subject: str, text: str) -> bool:
    """Envía un correo de texto. Devuelve True si salió.

    Sin SMTP configurado: en desarrollo el contenido se escribe en el log (para poder
    probar los enlaces); en producción solo se registra el error, porque los enlaces
    de recuperación no deben quedar en los logs.
    """
    if not is_configured():
        if IS_PRODUCTION:
            logger.error("[mailer] MAIL_HOST/MAIL_FROM no configurados: no se pudo enviar '%s'", subject)
        else:
            logger.warning("[mailer] SMTP no configurado (desarrollo). Correo para %s — %s:\n%s", to, subject, text)
        return False

    msg = EmailMessage()
    msg["From"] = f"{APP_NAME} <{MAIL_FROM}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)

    try:
        if MAIL_USE_SSL:
            with smtplib.SMTP_SSL(MAIL_HOST, MAIL_PORT, context=ssl.create_default_context(), timeout=15) as s:
                if MAIL_USERNAME:
                    s.login(MAIL_USERNAME, MAIL_PASSWORD)
                s.send_message(msg)
        else:
            with smtplib.SMTP(MAIL_HOST, MAIL_PORT, timeout=15) as s:
                s.starttls(context=ssl.create_default_context())
                if MAIL_USERNAME:
                    s.login(MAIL_USERNAME, MAIL_PASSWORD)
                s.send_message(msg)
        return True
    except Exception:
        logger.exception("[mailer] error enviando '%s'", subject)
        return False
