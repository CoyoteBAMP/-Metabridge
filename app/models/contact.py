from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Enum, JSON
from sqlalchemy.orm import relationship
from app.models.base import Base


class Contact(Base):
    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    name = Column(String(150), nullable=True)
    phone = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)
    tags = Column(String(500), nullable=True)
    pipeline_stage = Column(
        Enum("lead", "contacted", "negotiating", "won", "lost", name="contact_pipeline_stage_enum"),
        default="lead", nullable=False,
    )
    notes = Column(Text, nullable=True)
    custom_fields = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")
    conversations = relationship("Conversation", back_populates="contact")

    @property
    def tag_list(self) -> list:
        return [t.strip() for t in self.tags.split(",") if t.strip()] if self.tags else []
