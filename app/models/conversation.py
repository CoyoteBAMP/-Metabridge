from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.models.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("connected_account_id", "contact_id"),)

    id = Column(Integer, primary_key=True)
    connected_account_id = Column(Integer, ForeignKey("connected_accounts.id", ondelete="CASCADE"))
    contact_id = Column(String(255))
    contact_name = Column(String(255), nullable=True)
    crm_contact_id = Column(Integer, ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    last_message_at = Column(DateTime, nullable=True)
    flow_state = Column(String(50), nullable=True)
    status = Column(String(20), nullable=False, default="open", server_default="open", index=True)  # open | pending | closed
    last_read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    connected_account = relationship("ConnectedAccount", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan", order_by="Message.sent_at")
    contact = relationship("Contact", back_populates="conversations")
    notes = relationship("ConversationNote", back_populates="conversation", cascade="all, delete-orphan",
                         order_by="ConversationNote.created_at.desc()")
