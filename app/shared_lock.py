"""Turnos en la base de datos para tareas que deben correr en un solo proceso a la vez.

Con varios workers, cada uno arranca su propio lector de correos; sin esto, todos leerían
los mismos buzones y duplicarían mensajes. El turno vence solo (ttl), así que si el proceso
que lo tenía se cae, otro lo toma en el siguiente ciclo.
"""
import os
import socket
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError

HOLDER = f"{socket.gethostname()}:{os.getpid()}"


def acquire(name: str, ttl_seconds: int, session_factory=None, holder: str = HOLDER, now: datetime | None = None) -> bool:
    """Toma (o renueva) el turno `name`. Devuelve True si este proceso lo tiene."""
    from app.models.shared_state import AppLock
    if session_factory is None:
        from app.database import SessionLocal as session_factory
    now = now or datetime.utcnow()
    expires = now + timedelta(seconds=ttl_seconds)
    db = session_factory()
    try:
        updated = (
            db.query(AppLock)
            .filter(AppLock.name == name, (AppLock.holder == holder) | (AppLock.expires_at < now))
            .update({AppLock.holder: holder, AppLock.expires_at: expires}, synchronize_session=False)
        )
        if updated:
            db.commit()
            return True
        if db.query(AppLock).filter(AppLock.name == name).first():
            db.rollback()
            return False  # lo tiene otro proceso y no ha vencido
        db.add(AppLock(name=name, holder=holder, expires_at=expires))
        try:
            db.commit()
            return True
        except IntegrityError:  # otro proceso lo creó en el mismo instante
            db.rollback()
            return False
    finally:
        db.close()
