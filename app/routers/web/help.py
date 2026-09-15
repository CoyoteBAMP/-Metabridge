from app.templating import templates
from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse

from app.deps import require_auth, base_context
from app.services.guides import get_guides, render_guide_text

router = APIRouter()


@router.get("/ayuda", response_class=HTMLResponse)
async def index(request: Request, current_user=Depends(require_auth)):
    ctx = base_context(request, current_user)
    ctx["guides"] = get_guides()
    return templates.TemplateResponse("help/index.html", ctx)


@router.get("/ayuda/{platform}/descargar")
async def download(platform: str, current_user=Depends(require_auth)):
    guides = get_guides()
    guide = guides.get(platform)
    if not guide:
        raise HTTPException(status_code=404, detail="Guía no encontrada")

    content = render_guide_text(platform, guide)
    filename = f"metabridge-guia-{platform}.txt"
    return PlainTextResponse(
        content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
