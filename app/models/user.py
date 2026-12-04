from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    name = Column(String(100))
    company = Column(String(150), nullable=True)
    email = Column(String(255), unique=True)
    password = Column(String(255))
    api_key = Column(String(255), nullable=True)
    email_verified_at = Column(DateTime, nullable=True)
    # Equipos: el dueño crea la cuenta; los miembros apuntan a él con owner_id y comparten sus datos.
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    role = Column(String(20), nullable=False, default="owner", server_default="owner")  # owner | admin | agent
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    connected_accounts = relationship("ConnectedAccount", back_populates="user", cascade="all, delete-orphan")
    webhooks = relationship("DeveloperWebhook", back_populates="user", cascade="all, delete-orphan")
    members = relationship("User", foreign_keys=[owner_id], cascade="all, delete-orphan")

    ROLE_LABELS = {"owner": "Dueño", "admin": "Administrador", "agent": "Agente"}

    @property
    def tenant_id(self) -> int:
        """Id de la cuenta cuyos datos ve este usuario: la suya si es dueño, la del dueño si es miembro."""
        return self.owner_id or self.id

    @property
    def is_owner(self) -> bool:
        return self.owner_id is None

    @property
    def can_configure(self) -> bool:
        """Dueños y administradores configuran cuentas, webhooks, flujos, API e IA; los agentes no."""
        return self.role in ("owner", "admin")

    @property
    def role_label(self) -> str:
        return self.ROLE_LABELS.get(self.role, self.role)
