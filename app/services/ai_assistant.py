import logging

from anthropic import Anthropic
from sqlalchemy.orm import Session

from app.config import ANTHROPIC_API_KEY, AI_DEFAULT_MODEL
from app.models.ai_settings import AISettings
from app.models.conversation import Conversation
from app.models.message import Message

logger = logging.getLogger(__name__)

_client = Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

SYSTEM_TEMPLATE = """Eres el asistente de atención al cliente de un negocio que usa Metabridge para responder por WhatsApp/Messenger/Instagram/Telegram.
Responde siempre en español, de forma breve y natural para un chat (2-3 frases como máximo, sin encabezados ni listas largas).
No inventes precios, horarios, políticas ni disponibilidad que no te hayan dado explícitamente abajo: si no lo sabes, dilo con honestidad y ofrece derivar con una persona del equipo.

Información de este negocio (proporcionada por su dueño):
{business_context}
{contact_context}"""


def _build_system_prompt(settings: AISettings, conversation: Conversation) -> str:
    contact = conversation.contact
    contact_context = ""
    if contact and (contact.name or contact.pipeline_stage):
        contact_context = f"\nEstás hablando con {contact.name or 'un cliente'} (etapa: {contact.pipeline_stage})."
    return SYSTEM_TEMPLATE.format(
        business_context=settings.business_context or "Sin información adicional registrada todavía.",
        contact_context=contact_context,
    )


def generate_reply(user_id: int, conversation: Conversation, db: Session) -> str | None:
    """Genera una respuesta libre con Claude cuando ninguna regla de flujo aplicó.
    Retorna None (sin lanzar excepción) si la IA está apagada, no hay API key, o falla
    la llamada — el fallback nunca debe tumbar el procesamiento del webhook entrante."""
    if not _client:
        return None

    settings = db.query(AISettings).filter(AISettings.user_id == user_id).first()
    if not settings or not settings.enabled:
        return None

    history = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id, Message.type == "text")
        .order_by(Message.sent_at.desc())
        .limit(settings.max_history or 10)
        .all()
    )
    history.reverse()

    ai_messages = [
        {"role": "assistant" if m.direction == "outbound" else "user", "content": m.content.get("text", "")}
        for m in history if m.content and m.content.get("text")
    ]
    if not ai_messages:
        return None

    try:
        response = _client.messages.create(
            model=settings.model or AI_DEFAULT_MODEL,
            max_tokens=300,
            system=_build_system_prompt(settings, conversation),
            messages=ai_messages,
        )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        return text or None
    except Exception:
        logger.exception("[ai_assistant] error generando respuesta con Claude para user_id=%s", user_id)
        return None
