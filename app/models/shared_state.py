from sqlalchemy import Column, DateTime, Integer, String

from app.models.base import Base


class RateLimitHit(Base):
    """Contador por clave y ventana de tiempo (límites guardados en la base)."""

    __tablename__ = "rate_limit_hits"

    key = Column(String(191), primary_key=True)
    window_start = Column(Integer, primary_key=True)
    count = Column(Integer, nullable=False, default=0)


class AppLock(Base):
    """Turno con vencimiento para tareas que deben correr en un solo proceso."""

    __tablename__ = "app_locks"

    name = Column(String(100), primary_key=True)
    holder = Column(String(100), nullable=False)
    expires_at = Column(DateTime, nullable=False)
