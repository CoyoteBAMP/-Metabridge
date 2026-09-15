import re
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Enum
from sqlalchemy.orm import relationship
from app.models.base import Base

VARIABLE_PATTERN = re.compile(r"\{(\w+)\}")


class MessageTemplate(Base):
    __tablename__ = "message_templates"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    name = Column(String(100))
    body = Column(Text)
    category = Column(Enum("general", "saludo", "pedido", "soporte", name="tpl_category_enum"))
    platforms = Column(String(60), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")

    def render(self, variables: dict = None) -> str:
        body = self.body
        for key, value in (variables or {}).items():
            body = body.replace(f"{{{key}}}", value)
        return body

    def applies_to(self, platform: str) -> bool:
        if not self.platforms:
            return True
        return platform in self.platforms.split(",")

    @property
    def platform_list(self) -> list:
        return self.platforms.split(",") if self.platforms else []

    @property
    def required_variables(self) -> list:
        seen = []
        for name in VARIABLE_PATTERN.findall(self.body or ""):
            if name not in seen:
                seen.append(name)
        return seen
