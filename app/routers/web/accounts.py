from app.templating import templates
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.config import APP_URL, TELEGRAM_WEBHOOK_SECRET
from app.database import get_db
from app.deps import require_auth, base_context, check_csrf, flash, set_old
from app.services import telegram
from app.webhook_monitor import record_event

from app.models.connected_account import ConnectedAccount

router = APIRouter()


@router.get("/accounts", response_class=HTMLResponse)
async def index(request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    accounts = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == current_user.tenant_id).all()
    ctx = base_context(request, current_user)
    ctx["accounts"] = accounts
    return templates.TemplateResponse("accounts/index.html", ctx)


@router.post("/accounts")
async def store(
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    platform: str = Form(...),
    name: str = Form(...),
    platform_account_id: str = Form(""),
    access_token: str = Form(""),
    phone_number_id: str = Form(default=""),
    email_password: str = Form(default=""),
    smtp_host: str = Form(default=""),
    smtp_port: str = Form(default="465"),
    imap_host: str = Form(default=""),
    imap_port: str = Form(default="993"),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)

    resolved_access_token = access_token or None
    resolved_phone_number_id = phone_number_id or None
    resolved_credentials = None

    if platform == "telegram":
        me = telegram.get_me(access_token)
        if not me.get("ok"):
            set_old(request, {"platform": platform, "name": name, "platform_account_id": platform_account_id})
            ctx = base_context(request, current_user, errors={"access_token": "No se pudo validar el bot: " + me.get("description", "token inválido.")})
            ctx["accounts"] = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == current_user.tenant_id).all()
            return templates.TemplateResponse("accounts/index.html", ctx, status_code=422)
        platform_account_id = str(me["result"]["id"])
    elif platform == "email":
        resolved_credentials = {
            "password": email_password,
            "smtp_host": smtp_host,
            "smtp_port": int(smtp_port or 465),
            "imap_host": imap_host,
            "imap_port": int(imap_port or 993),
            "use_ssl": True,
        }
        resolved_access_token = ""
        resolved_phone_number_id = None

    try:
        existing = db.query(ConnectedAccount).filter(
            ConnectedAccount.platform_account_id == platform_account_id,
            ConnectedAccount.platform == platform,
        ).first()

        if existing:
            existing.user_id = current_user.tenant_id
            existing.name = name
            existing.access_token = resolved_access_token
            existing.phone_number_id = resolved_phone_number_id
            existing.credentials = resolved_credentials
            existing.active = True
            account = existing
        else:
            account = ConnectedAccount(
                user_id=current_user.tenant_id,
                platform=platform,
                platform_account_id=platform_account_id,
                name=name,
                access_token=resolved_access_token,
                phone_number_id=resolved_phone_number_id,
                credentials=resolved_credentials,
                active=True,
            )
            db.add(account)

        db.commit()
        db.refresh(account)
    except IntegrityError as e:
        db.rollback()
        set_old(request, {"platform": platform, "name": name, "platform_account_id": platform_account_id})
        is_duplicate = "Duplicate entry" in str(e.orig)
        message = (
            "Esta cuenta ya está registrada por otro usuario."
            if is_duplicate else
            f"No se pudo guardar la cuenta: {e.orig}"
        )
        ctx = base_context(request, current_user, errors={"platform_account_id": message})
        ctx["accounts"] = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == current_user.tenant_id).all()
        return templates.TemplateResponse("accounts/index.html", ctx, status_code=422)

    if platform == "telegram":
        webhook_url = f"{APP_URL}/api/webhook/telegram/{account.id}"
        result = telegram.set_webhook(access_token, webhook_url, TELEGRAM_WEBHOOK_SECRET)
        record_event(user_id=current_user.tenant_id, 
            kind="event", status="ok" if result.get("ok") else "error", platform="telegram",
            detail=f"setWebhook a {webhook_url}: {result.get('description', 'ok')}",
        )

    flash(request, "Cuenta conectada correctamente.")
    return RedirectResponse("/accounts", status_code=302)


@router.post("/accounts/{account_id}/update")
async def update(
    account_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    name: str = Form(...),
    platform_account_id: str = Form(""),
    access_token: str = Form(""),
    phone_number_id: str = Form(default=""),
    email_password: str = Form(default=""),
    smtp_host: str = Form(default=""),
    smtp_port: str = Form(default="465"),
    imap_host: str = Form(default=""),
    imap_port: str = Form(default="993"),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    account = db.query(ConnectedAccount).filter(
        ConnectedAccount.id == account_id, ConnectedAccount.user_id == current_user.tenant_id
    ).first()
    if not account:
        flash(request, "Cuenta no encontrada.")
        return RedirectResponse("/accounts", status_code=302)

    account.name = name

    if account.platform == "telegram":
        me = telegram.get_me(access_token)
        if not me.get("ok"):
            ctx = base_context(request, current_user, errors={"access_token": "No se pudo validar el bot: " + me.get("description", "token inválido.")})
            ctx["accounts"] = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == current_user.tenant_id).all()
            ctx["edit_account_id"] = account_id
            return templates.TemplateResponse("accounts/index.html", ctx, status_code=422)
        account.access_token = access_token
        account.platform_account_id = str(me["result"]["id"])
        webhook_url = f"{APP_URL}/api/webhook/telegram/{account.id}"
        result = telegram.set_webhook(access_token, webhook_url, TELEGRAM_WEBHOOK_SECRET)
        record_event(user_id=current_user.tenant_id, 
            kind="event", status="ok" if result.get("ok") else "error", platform="telegram",
            detail=f"setWebhook a {webhook_url}: {result.get('description', 'ok')}",
        )
    elif account.platform == "email":
        account.platform_account_id = platform_account_id
        creds = dict(account.credentials or {})
        creds.update({
            "smtp_host": smtp_host,
            "smtp_port": int(smtp_port or 465),
            "imap_host": imap_host,
            "imap_port": int(imap_port or 993),
            "use_ssl": True,
        })
        if email_password:
            creds["password"] = email_password
        account.credentials = creds
    else:
        account.platform_account_id = platform_account_id
        account.access_token = access_token
        account.phone_number_id = phone_number_id or None

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        ctx = base_context(request, current_user, errors={"platform_account_id": f"No se pudo actualizar: {e.orig}"})
        ctx["accounts"] = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == current_user.tenant_id).all()
        return templates.TemplateResponse("accounts/index.html", ctx, status_code=422)

    flash(request, "Cuenta actualizada correctamente.")
    return RedirectResponse("/accounts", status_code=302)


@router.post("/accounts/{account_id}/toggle")
async def toggle(
    account_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    account = db.query(ConnectedAccount).filter(
        ConnectedAccount.id == account_id, ConnectedAccount.user_id == current_user.tenant_id
    ).first()
    if account:
        account.active = not account.active
        db.commit()
        flash(request, "Estado actualizado.")
    return RedirectResponse("/accounts", status_code=302)


@router.post("/accounts/{account_id}/delete")
async def destroy(
    account_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    account = db.query(ConnectedAccount).filter(
        ConnectedAccount.id == account_id, ConnectedAccount.user_id == current_user.tenant_id
    ).first()
    if account:
        db.delete(account)
        db.commit()
        flash(request, "Cuenta eliminada.")
    return RedirectResponse("/accounts", status_code=302)

