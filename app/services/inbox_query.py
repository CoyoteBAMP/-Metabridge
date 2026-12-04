"""Consultas de la bandeja de entrada: filtros, búsqueda, no leídos y último mensaje.

Todo recibe la lista de cuentas del usuario (`account_ids`), así ninguna consulta
puede devolver conversaciones de otro cliente.
"""
from sqlalchemy import String, and_, cast, func, or_
from sqlalchemy.orm import Session, joinedload

from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.message import Message

STATUSES = ("open", "pending", "closed")
STATUS_LABELS = {"open": "Abiertas", "pending": "Pendientes", "closed": "Cerradas"}
_EPOCH = "1970-01-01 00:00:00"


def _unread_condition():
    return and_(
        Message.conversation_id == Conversation.id,
        Message.direction == "inbound",
        Message.sent_at > func.coalesce(Conversation.last_read_at, _EPOCH),
    )


def filtered_query(db: Session, account_ids: list[int], q: str = "", platform: str = "",
                   status: str = "active", unread_only: bool = False):
    query = db.query(Conversation).filter(Conversation.connected_account_id.in_(account_ids or [-1]))

    if status == "active":
        query = query.filter(Conversation.status.in_(("open", "pending")))
    elif status in STATUSES:
        query = query.filter(Conversation.status == status)
    # "all": sin filtro

    if platform:
        query = query.join(ConnectedAccount, Conversation.connected_account_id == ConnectedAccount.id) \
                     .filter(ConnectedAccount.platform == platform)

    q = (q or "").strip()
    if q:
        like = f"%{q.lower()}%"
        in_messages = db.query(Message.id).filter(
            Message.conversation_id == Conversation.id,
            func.lower(cast(Message.content, String)).like(like),
        ).exists()
        query = query.filter(or_(
            func.lower(Conversation.contact_name).like(like),
            func.lower(Conversation.contact_id).like(like),
            in_messages,
        ))

    if unread_only:
        query = query.filter(db.query(Message.id).filter(_unread_condition()).exists())

    return query


def list_conversations(db: Session, account_ids: list[int], page: int = 1, per_page: int = 20, **filters):
    query = filtered_query(db, account_ids, **filters)
    total = query.count()
    convs = (
        query.options(joinedload(Conversation.connected_account), joinedload(Conversation.contact))
        .order_by(Conversation.last_message_at.desc())
        .offset(max(page - 1, 0) * per_page).limit(per_page).all()
    )
    ids = [c.id for c in convs]
    return convs, total, last_messages(db, ids), unread_counts(db, ids)


def last_messages(db: Session, conv_ids: list[int]) -> dict:
    """Último mensaje de cada conversación, en una sola consulta (sin cargar todo el historial)."""
    if not conv_ids:
        return {}
    latest = (
        db.query(func.max(Message.id))
        .filter(Message.conversation_id.in_(conv_ids))
        .group_by(Message.conversation_id)
    )
    return {m.conversation_id: m for m in db.query(Message).filter(Message.id.in_(latest)).all()}


def unread_counts(db: Session, conv_ids: list[int]) -> dict:
    if not conv_ids:
        return {}
    rows = (
        db.query(Message.conversation_id, func.count(Message.id))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Message.conversation_id.in_(conv_ids), _unread_condition())
        .group_by(Message.conversation_id)
        .all()
    )
    return dict(rows)


def status_counts(db: Session, account_ids: list[int]) -> dict:
    rows = (
        db.query(Conversation.status, func.count(Conversation.id))
        .filter(Conversation.connected_account_id.in_(account_ids or [-1]))
        .group_by(Conversation.status)
        .all()
    )
    counts = {s: 0 for s in STATUSES}
    counts.update(dict(rows))
    counts["active"] = counts["open"] + counts["pending"]
    counts["all"] = sum(counts[s] for s in STATUSES)
    return counts


def total_unread(db: Session, account_ids: list[int]) -> int:
    if not account_ids:
        return 0
    return (
        db.query(func.count(Message.id))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Conversation.connected_account_id.in_(account_ids), Conversation.status != "closed", _unread_condition())
        .scalar() or 0
    )
