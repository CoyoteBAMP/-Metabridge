from app.templating import templates
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import ANTHROPIC_API_KEY, AI_DEFAULT_MODEL
from app.database import get_db
from app.deps import require_auth, base_context, check_csrf, flash
from app.models.ai_settings import AISettings

router = APIRouter()

AVAILABLE_MODELS = ["claude-haiku-4-5-20251001", "claude-sonnet-5"]
TONES = ["cercano", "formal", "directo"]


def _settings_or_new(user_id: int, db: Session) -> AISettings:
    settings = db.query(AISettings).filter(AISettings.user_id == user_id).first()
    if not settings:
        settings = AISettings(user_id=user_id, model=AI_DEFAULT_MODEL)
    return settings


@router.get("/settings/ai", response_class=HTMLResponse)
async def show(request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    settings = _settings_or_new(current_user.tenant_id, db)
    ctx = base_context(request, current_user)
    ctx.update({
        "ai_settings": settings,
        "available_models": AVAILABLE_MODELS,
        "tones": TONES,
        "has_api_key": bool(ANTHROPIC_API_KEY),
    })
    return templates.TemplateResponse("settings/ai.html", ctx)


@router.post("/settings/ai")
async def update(
    request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth),
    enabled: str = Form(""), business_context: str = Form(""), tone: str = Form(""),
    model: str = Form(AI_DEFAULT_MODEL), max_history: int = Form(10),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    settings = db.query(AISettings).filter(AISettings.user_id == current_user.tenant_id).first()
    if not settings:
        settings = AISettings(user_id=current_user.tenant_id)
        db.add(settings)

    settings.enabled = enabled == "on"
    settings.business_context = business_context.strip() or None
    settings.tone = tone if tone in TONES else None
    settings.model = model if model in AVAILABLE_MODELS else AI_DEFAULT_MODEL
    settings.max_history = max(1, min(max_history, 30))

    db.commit()
    flash(request, "Configuración de IA actualizada.")
    return RedirectResponse("/settings/ai", status_code=302)
