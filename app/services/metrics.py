"""Métricas del dashboard: volumen por día, por plataforma, tiempo de respuesta, etc.

Los mensajes se guardan en UTC; los días se cuentan en la hora local del negocio
(APP_UTC_OFFSET_HOURS, por defecto -6 = Ciudad de México, que ya no cambia de horario).
"""
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy.orm import Session

from app.config import APP_UTC_OFFSET_HOURS
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.developer_webhook import DeveloperWebhook
from app.models.message import Message
from app.models.webhook_delivery import WebhookDelivery

LOCAL_TZ = timezone(timedelta(hours=APP_UTC_OFFSET_HOURS))
MAX_ROWS = 50_000  # tope de seguridad para periodos con muchísimo volumen
# Una "respuesta" que llega después de esto no cuenta para el promedio (fin de semana, etc. sesgan todo).
MAX_RESPONSE_GAP = timedelta(hours=24)


def _to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(LOCAL_TZ)


def local_today() -> datetime:
    return datetime.now(LOCAL_TZ).replace(hour=0, minute=0, second=0, microsecond=0)


def dashboard_metrics(db: Session, user_id: int, days: int = 14, now: datetime | None = None) -> dict:
    now_local = _to_local(now) if now else datetime.now(LOCAL_TZ)
    start_local = (now_local - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

    account_ids = [a for (a,) in db.query(ConnectedAccount.id).filter(ConnectedAccount.user_id == user_id)]
    day_keys = [(start_local + timedelta(days=i)).date() for i in range(days)]
    daily = {d: {"date": d, "inbound": 0, "outbound": 0} for d in day_keys}
    by_platform: dict[str, int] = {}
    result = {
        "days": days, "daily": list(daily.values()), "by_platform": [], "received": 0, "sent": 0,
        "new_conversations": 0, "median_response_minutes": None, "responses_measured": 0,
        "failed_deliveries": 0, "max_daily": 0,
    }
    if not account_ids:
        return result

    rows = (
        db.query(Message.conversation_id, Message.direction, Message.sent_at, ConnectedAccount.platform)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(ConnectedAccount, ConnectedAccount.id == Conversation.connected_account_id)
        .filter(Conversation.connected_account_id.in_(account_ids), Message.sent_at >= start_utc)
        .order_by(Message.conversation_id, Message.sent_at)
        .limit(MAX_ROWS)
        .all()
    )

    waiting_since: dict[int, datetime] = {}  # conversación -> primer mensaje del cliente sin respuesta
    gaps = []
    for conv_id, direction, sent_at, platform in rows:
        if not sent_at:
            continue
        local_day = _to_local(sent_at).date()
        if local_day in daily:
            daily[local_day][direction] += 1
        if direction == "inbound":
            result["received"] += 1
            by_platform[platform] = by_platform.get(platform, 0) + 1
            waiting_since.setdefault(conv_id, sent_at)
        else:
            result["sent"] += 1
            started = waiting_since.pop(conv_id, None)
            if started is not None and sent_at - started <= MAX_RESPONSE_GAP:
                gaps.append((sent_at - started).total_seconds() / 60)

    if gaps:
        result["median_response_minutes"] = round(median(gaps), 1)
        result["responses_measured"] = len(gaps)

    result["by_platform"] = sorted(by_platform.items(), key=lambda kv: kv[1], reverse=True)
    result["max_daily"] = max((d["inbound"] + d["outbound"] for d in daily.values()), default=0)
    result["new_conversations"] = (
        db.query(Conversation)
        .filter(Conversation.connected_account_id.in_(account_ids), Conversation.created_at >= start_utc)
        .count()
    )
    result["failed_deliveries"] = (
        db.query(WebhookDelivery)
        .join(DeveloperWebhook, DeveloperWebhook.id == WebhookDelivery.developer_webhook_id)
        .filter(DeveloperWebhook.user_id == user_id, WebhookDelivery.status == "failed",
                WebhookDelivery.created_at >= start_utc)
        .count()
    )
    return result


def format_minutes(minutes: float | None) -> str:
    if minutes is None:
        return "—"
    if minutes < 1:
        return "< 1 min"
    if minutes < 60:
        return f"{round(minutes)} min"
    hours, mins = divmod(round(minutes), 60)
    return f"{hours} h {mins} min" if mins else f"{hours} h"
