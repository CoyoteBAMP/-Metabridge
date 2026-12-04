import logging
import os

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from app.config import SECRET_KEY, APP_URL, TELEGRAM_WEBHOOK_SECRET, SESSION_COOKIE_SECURE
from app.database import SessionLocal
from app.models.connected_account import ConnectedAccount
from app.routers import auth as auth_router
from app.routers import meta_webhook, telegram_webhook
from app.routers.web import dashboard, inbox, accounts, webhooks, monitor, events, flows, media, contacts, ai
from app.routers.web import templates as templates_web, settings, setup, help as help_web, team
from app.routers.api import messages as api_messages, conversations as api_conversations
from app.routers.api import accounts as api_accounts, webhooks as api_webhooks
from app.routers.api import templates as api_templates, contacts as api_contacts
from app.services import email_poller, telegram
from app import tasks
from app.services import media_storage
from app.routers import health

logger = logging.getLogger(__name__)

app = FastAPI(title="Metabridge", docs_url="/docs", redoc_url=None)

app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, same_site="lax", https_only=SESSION_COOKIE_SECURE)

class _PublicStatic(StaticFiles):
    """/static sin la carpeta de archivos recibidos: aunque quede algún archivo viejo en
    static/uploads/in, no se sirve. Los recibidos solo salen por /inbox/media/{id}."""

    _blocked = os.path.normcase(os.path.realpath("static/uploads/in"))

    async def get_response(self, path, scope):
        # Se compara la ruta real en disco (normcase), no el texto de la URL: en Windows
        # "uploads/IN" y "uploads/in" son la misma carpeta.
        real = os.path.normcase(os.path.realpath(os.path.join(self.directory, path)))
        if real == self._blocked or real.startswith(self._blocked + os.sep):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)


app.mount("/static", _PublicStatic(directory="static"), name="static")


@app.on_event("startup")
def _protect_inbound_media():
    moved = media_storage.move_legacy_inbound()
    if moved:
        logger.info("[startup] %s archivos recibidos se movieron a la carpeta privada", moved)


@app.on_event("startup")
def _start_webhook_workers():
    tasks.start_webhook_workers()


@app.on_event("startup")
def _start_email_poller():
    email_poller.start()


@app.on_event("startup")
def _resync_telegram_webhooks():
    """APP_URL cambia cada vez que se reinicia el túnel (ngrok free, etc.) y
    setWebhook solo se llamaba una vez al conectar la cuenta desde /accounts.
    Si el servidor se reinicia con una URL nueva y nadie vuelve a "conectar" la
    cuenta a mano, Telegram sigue entregando (o intentando entregar) a la URL
    vieja y las respuestas salientes dejan de coincidir con el webhook activo.
    Reconciliamos esto en cada arranque para todas las cuentas activas."""
    db = SessionLocal()
    try:
        accounts_tg = db.query(ConnectedAccount).filter(
            ConnectedAccount.platform == "telegram",
            ConnectedAccount.active == True,
        ).all()
        for account in accounts_tg:
            webhook_url = f"{APP_URL}/api/webhook/telegram/{account.id}"
            try:
                result = telegram.set_webhook(account.access_token, webhook_url, TELEGRAM_WEBHOOK_SECRET)
                if not result.get("ok"):
                    logger.warning(
                        "[startup] no se pudo re-registrar el webhook de Telegram para account_id=%s: %s",
                        account.id, result.get("description"),
                    )
            except Exception:
                logger.exception(
                    "[startup] error re-registrando el webhook de Telegram para account_id=%s", account.id,
                )
    finally:
        db.close()


# Routers web
app.include_router(health.router)
app.include_router(auth_router.router)
app.include_router(meta_webhook.router)
app.include_router(telegram_webhook.router)
app.include_router(dashboard.router)
app.include_router(inbox.router)
app.include_router(accounts.router)
app.include_router(webhooks.router)
app.include_router(monitor.router)
app.include_router(events.router)
app.include_router(media.router)
app.include_router(templates_web.router)
app.include_router(flows.router)
app.include_router(contacts.router)
app.include_router(ai.router)
app.include_router(settings.router)
app.include_router(setup.router)
app.include_router(help_web.router)
app.include_router(team.router)

# Routers API pública
app.include_router(api_messages.router, prefix="/api/v1")
app.include_router(api_conversations.router, prefix="/api/v1")
app.include_router(api_accounts.router, prefix="/api/v1")
app.include_router(api_webhooks.router, prefix="/api/v1")
app.include_router(api_templates.router, prefix="/api/v1")
app.include_router(api_contacts.router, prefix="/api/v1")


@app.get("/")
def root():
    return RedirectResponse("/login")
