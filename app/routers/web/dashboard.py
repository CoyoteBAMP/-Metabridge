from app.templating import templates
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import require_auth, base_context
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.services import inbox_query, metrics

router = APIRouter()
PERIODS = (7, 14, 30)


@router.get("/dashboard", response_class=HTMLResponse)
async def index(
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    days: int = 14,
):
    if days not in PERIODS:
        days = 14
    account_ids = [a for (a,) in db.query(ConnectedAccount.id).filter(ConnectedAccount.user_id == current_user.tenant_id)]

    recent = (
        db.query(Conversation)
        .filter(Conversation.connected_account_id.in_(account_ids))
        .options(joinedload(Conversation.connected_account))
        .order_by(Conversation.last_message_at.desc())
        .limit(6)
        .all()
    ) if account_ids else []

    data = metrics.dashboard_metrics(db, current_user.tenant_id, days=days)
    status_counts = inbox_query.status_counts(db, account_ids)

    ctx = base_context(request, current_user)
    ctx.update({
        "m": data,
        "days": days,
        "periods": PERIODS,
        "accounts": len(account_ids),
        "active_conversations": status_counts["active"],
        "pending_conversations": status_counts["pending"],
        "total_unread": inbox_query.total_unread(db, account_ids),
        "recent": recent,
        "recent_unread": inbox_query.unread_counts(db, [c.id for c in recent]),
        "response_time": metrics.format_minutes(data["median_response_minutes"]),
        "is_new_account": any(f.get("category") == "api_key_new" for f in ctx["flashes"]),
    })
    return templates.TemplateResponse("dashboard/index.html", ctx)
