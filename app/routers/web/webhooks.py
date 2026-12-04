from app.templating import templates
import secrets
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_auth, base_context, check_csrf, flash
from app.models.developer_webhook import DeveloperWebhook
from app.models.webhook_delivery import WebhookDelivery
from app.tasks import redeliver

router = APIRouter()


@router.get("/webhooks", response_class=HTMLResponse)
async def index(request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    webhooks = db.query(DeveloperWebhook).filter(DeveloperWebhook.user_id == current_user.tenant_id).all()
    ctx = base_context(request, current_user)
    ctx["webhooks"] = webhooks
    ctx["failed_deliveries"] = _failed_deliveries(db, current_user.tenant_id)
    return templates.TemplateResponse("webhooks/index.html", ctx)


def _failed_deliveries(db: Session, user_id: int, limit: int = 20) -> dict:
    """Últimas entregas fallidas por webhook: {webhook_id: [WebhookDelivery, ...]}."""
    rows = (
        db.query(WebhookDelivery)
        .join(DeveloperWebhook, WebhookDelivery.developer_webhook_id == DeveloperWebhook.id)
        .filter(DeveloperWebhook.user_id == user_id, WebhookDelivery.status == "failed")
        .order_by(WebhookDelivery.created_at.desc())
        .limit(limit)
        .all()
    )
    grouped: dict = {}
    for d in rows:
        grouped.setdefault(d.developer_webhook_id, []).append(d)
    return grouped


@router.post("/webhooks/deliveries/{delivery_id}/retry")
async def retry_delivery(
    delivery_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    result = redeliver(delivery_id, current_user.tenant_id, db)
    if result == "delivered":
        flash(request, "Evento reenviado correctamente.")
    elif result == "failed":
        flash(request, "El reenvío volvió a fallar. Revisa que tu servidor esté respondiendo.", "error")
    else:
        flash(request, "No se encontró esa entrega fallida.", "error")
    return RedirectResponse("/webhooks", status_code=302)


@router.post("/webhooks")
async def store(
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    url: str = Form(...),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)

    form = await request.form()
    events = form.getlist("events[]")

    if not events:
        ctx = base_context(request, current_user, errors={"events": "Selecciona al menos un evento."})
        ctx["webhooks"] = db.query(DeveloperWebhook).filter(DeveloperWebhook.user_id == current_user.tenant_id).all()
        ctx["failed_deliveries"] = _failed_deliveries(db, current_user.tenant_id)
        return templates.TemplateResponse("webhooks/index.html", ctx, status_code=422)

    webhook = DeveloperWebhook(
        user_id=current_user.tenant_id,
        url=url,
        events=events,
        secret="whsec_" + secrets.token_hex(16),
        active=True,
    )
    db.add(webhook)
    db.commit()
    flash(request, "Webhook creado.")
    return RedirectResponse("/webhooks", status_code=302)


@router.post("/webhooks/{webhook_id}/toggle")
async def toggle(
    webhook_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    webhook = db.query(DeveloperWebhook).filter(
        DeveloperWebhook.id == webhook_id, DeveloperWebhook.user_id == current_user.tenant_id
    ).first()
    if webhook:
        webhook.active = not webhook.active
        db.commit()
        flash(request, "Estado actualizado.")
    return RedirectResponse("/webhooks", status_code=302)


@router.post("/webhooks/{webhook_id}/delete")
async def destroy(
    webhook_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    webhook = db.query(DeveloperWebhook).filter(
        DeveloperWebhook.id == webhook_id, DeveloperWebhook.user_id == current_user.tenant_id
    ).first()
    if webhook:
        db.delete(webhook)
        db.commit()
        flash(request, "Webhook eliminado.")
    return RedirectResponse("/webhooks", status_code=302)

