from app.templating import templates
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_auth, base_context, check_csrf, flash
from app.models.flow import Flow, FlowRule
from app.models.message_template import MessageTemplate
from app.services import flow_presets

router = APIRouter()

PLATFORMS = ["whatsapp", "facebook", "instagram"]
MATCH_TYPES = ["keyword", "regex", "any"]
ACTION_TYPES = ["send_template", "send_text", "set_state_only"]


def _clean_platforms(platforms: list[str]) -> str | None:
    valid = [p for p in platforms if p in PLATFORMS]
    if not valid or len(valid) == len(PLATFORMS):
        return None
    return ",".join(valid)


def _flow_or_none(flow_id: int, user_id: int, db: Session) -> Flow | None:
    return db.query(Flow).filter(Flow.id == flow_id, Flow.user_id == user_id).first()


@router.get("/flows", response_class=HTMLResponse)
async def index(request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    flows = db.query(Flow).filter(Flow.user_id == current_user.tenant_id).order_by(Flow.created_at.desc()).all()
    ctx = base_context(request, current_user)
    ctx["flows"] = flows
    ctx["presets"] = flow_presets.PRESETS
    return templates.TemplateResponse("flows/index.html", ctx)


@router.post("/flows")
async def store(
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    name: str = Form(...),
    description: str = Form(""),
    platforms: list[str] = Form([]),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    flow = Flow(
        user_id=current_user.tenant_id, name=name, description=description or None,
        platforms=_clean_platforms(platforms), is_active=True,
    )
    db.add(flow)
    db.commit()
    db.refresh(flow)
    flash(request, "Flujo creado. Ahora agrégale reglas.")
    return RedirectResponse(f"/flows/{flow.id}", status_code=302)


@router.post("/flows/presets/{key}")
async def apply_preset(
    key: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    if key not in flow_presets.PRESETS:
        flash(request, "Plantilla de flujo desconocida.", "error")
        return RedirectResponse("/flows", status_code=302)

    flow = flow_presets.apply_preset(key, current_user.tenant_id, db)
    flash(request, f"Flujo '{flow.name}' creado a partir de la plantilla. Revisa y ajusta las reglas.")
    return RedirectResponse(f"/flows/{flow.id}", status_code=302)


@router.get("/flows/{flow_id}", response_class=HTMLResponse)
async def show(flow_id: int, request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    flow = _flow_or_none(flow_id, current_user.tenant_id, db)
    if not flow:
        flash(request, "Flujo no encontrado.", "error")
        return RedirectResponse("/flows", status_code=302)

    tpls = db.query(MessageTemplate).filter(MessageTemplate.user_id == current_user.tenant_id).all()
    ctx = base_context(request, current_user)
    ctx["flow"] = flow
    ctx["templates"] = tpls
    ctx["match_types"] = MATCH_TYPES
    ctx["action_types"] = ACTION_TYPES
    return templates.TemplateResponse("flows/show.html", ctx)


@router.post("/flows/{flow_id}/update")
async def update(
    flow_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    name: str = Form(...),
    description: str = Form(""),
    platforms: list[str] = Form([]),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    flow = _flow_or_none(flow_id, current_user.tenant_id, db)
    if flow:
        flow.name = name
        flow.description = description or None
        flow.platforms = _clean_platforms(platforms)
        db.commit()
        flash(request, "Flujo actualizado.")
    return RedirectResponse(f"/flows/{flow_id}", status_code=302)


@router.post("/flows/{flow_id}/toggle")
async def toggle(
    flow_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    flow = _flow_or_none(flow_id, current_user.tenant_id, db)
    if flow:
        flow.is_active = not flow.is_active
        db.commit()
        flash(request, "Estado actualizado.")
    return RedirectResponse("/flows", status_code=302)


@router.post("/flows/{flow_id}/delete")
async def destroy(
    flow_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    flow = _flow_or_none(flow_id, current_user.tenant_id, db)
    if flow:
        db.delete(flow)
        db.commit()
        flash(request, "Flujo eliminado.")
    return RedirectResponse("/flows", status_code=302)


@router.post("/flows/{flow_id}/rules")
async def add_rule(
    flow_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    state: str = Form("start"),
    priority: int = Form(0),
    match_type: str = Form(...),
    match_value: str = Form(""),
    action_type: str = Form(...),
    action_value: str = Form(""),
    template_id: str = Form(""),
    notify_event: str = Form(""),
    next_state: str = Form(""),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    flow = _flow_or_none(flow_id, current_user.tenant_id, db)
    if flow and match_type in MATCH_TYPES and action_type in ACTION_TYPES:
        db.add(FlowRule(
            flow_id=flow.id,
            state=state.strip() or "start",
            priority=priority,
            match_type=match_type,
            match_value=match_value.strip() or None,
            action_type=action_type,
            action_value=(template_id if action_type == "send_template" else action_value).strip() or None,
            notify_event=notify_event.strip() or None,
            next_state=next_state.strip() or None,
        ))
        db.commit()
        flash(request, "Regla agregada.")
    return RedirectResponse(f"/flows/{flow_id}", status_code=302)


@router.post("/flows/{flow_id}/rules/{rule_id}/delete")
async def delete_rule(
    flow_id: int,
    rule_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    flow = _flow_or_none(flow_id, current_user.tenant_id, db)
    if flow:
        rule = db.query(FlowRule).filter(FlowRule.id == rule_id, FlowRule.flow_id == flow.id).first()
        if rule:
            db.delete(rule)
            db.commit()
            flash(request, "Regla eliminada.")
    return RedirectResponse(f"/flows/{flow_id}", status_code=302)
