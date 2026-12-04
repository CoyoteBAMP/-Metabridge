"""Cifrado de secretos guardados en la base de datos (tokens y contraseñas de las cuentas conectadas).

Se usa Fernet (AES + HMAC) con la clave ENCRYPTION_KEY. Las columnas cifradas son
transparentes para el resto del código: `account.access_token` se lee y se escribe
en claro, y en la base queda cifrado.

Los valores viejos que todavía estén en texto plano se siguen pudiendo leer
(se cifran la próxima vez que se guardan, o con la migración de alembic).
"""
import base64
import hashlib
import json
import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy.types import JSON, Text, TypeDecorator

from app.config import ENCRYPTION_KEY, SECRET_KEY

logger = logging.getLogger(__name__)

PREFIX = "enc:v1:"
JSON_KEY = "_enc"


def _build_fernet() -> MultiFernet:
    # Sin ENCRYPTION_KEY se usa una clave derivada de SECRET_KEY. Si después se agrega
    # ENCRYPTION_KEY, se cifra con ella pero se sigue pudiendo leer lo cifrado con la derivada.
    derived = Fernet(base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest()))
    if ENCRYPTION_KEY:
        return MultiFernet([Fernet(ENCRYPTION_KEY.encode()), derived])
    return MultiFernet([derived])


_fernet = _build_fernet()


def encrypt(value: str) -> str:
    return PREFIX + _fernet.encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    if not value.startswith(PREFIX):
        return value  # valor viejo en texto plano
    try:
        return _fernet.decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        logger.error("[crypto] no se pudo descifrar un secreto: ¿cambió ENCRYPTION_KEY?")
        return None


def is_encrypted(value) -> bool:
    if isinstance(value, str):
        return value.startswith(PREFIX)
    return isinstance(value, dict) and set(value) == {JSON_KEY}


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "" or is_encrypted(value):
            return value
        return encrypt(value)

    def process_result_value(self, value, dialect):
        if value is None or value == "":
            return value
        return decrypt(value)


class EncryptedJSON(TypeDecorator):
    """Guarda el JSON completo cifrado como {"_enc": "enc:v1:..."} para no cambiar el tipo de columna."""

    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or is_encrypted(value):
            return value
        return {JSON_KEY: encrypt(json.dumps(value))}

    def process_result_value(self, value, dialect):
        if not is_encrypted(value):
            return value  # valor viejo en texto plano
        plain = decrypt(value[JSON_KEY])
        return json.loads(plain) if plain is not None else None
