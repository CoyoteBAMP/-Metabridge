from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Enum
from sqlalchemy.orm import relationship
from app.models.base import Base


class Flow(Base):
    __tablename__ = "flows"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    name = Column(String(100))
    description = Column(Text, nullable=True)
    platforms = Column(String(60), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")
    rules = relationship(
        "FlowRule", back_populates="flow", cascade="all, delete-orphan",
        order_by="FlowRule.priority",
    )

    def applies_to(self, platform: str) -> bool:
        if not self.platforms:
            return True
        return platform in self.platforms.split(",")

    @property
    def platform_list(self) -> list:
        return self.platforms.split(",") if self.platforms else []


class FlowRule(Base):
    __tablename__ = "flow_rules"

    id = Column(Integer, primary_key=True)
    flow_id = Column(Integer, ForeignKey("flows.id", ondelete="CASCADE"))
    priority = Column(Integer, default=0)
    state = Column(String(50), default="start", nullable=False)
    match_type = Column(Enum("keyword", "regex", "any", name="flow_match_type_enum"), default="keyword", nullable=False)
    match_value = Column(Text, nullable=True)
    action_type = Column(Enum("send_template", "send_text", "set_state_only", name="flow_action_type_enum"), default="send_text", nullable=False)
    action_value = Column(Text, nullable=True)
    notify_event = Column(String(60), nullable=True)
    next_state = Column(String(50), nullable=True)

    flow = relationship("Flow", back_populates="rules")
