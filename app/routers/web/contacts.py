from app.templating import templates
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_auth, base_context, check_csrf, flash
from app.models.contact import Contact

router = APIRouter()

PIPELINE_STAGES = ["lead", "contacted", "negotiating", "won", "lost"]


def _contact_or_none(contact_id: int, user_id: int, db: Session) -> Contact | None:
    return db.query(Contact).filter(Contact.id == contact_id, Contact.user_id == user_id).first()


@router.get("/contacts", response_class=HTMLResponse)
async def index(
    request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth),
    q: str = "", stage: str = "", tag: str = "",
):
    query = db.query(Contact).filter(Contact.user_id == current_user.tenant_id)
    if q:
        like = f"%{q}%"
        query = query.filter(
            (Contact.name.ilike(like)) | (Contact.phone.ilike(like)) | (Contact.email.ilike(like))
        )
    if stage in PIPELINE_STAGES:
        query = query.filter(Contact.pipeline_stage == stage)
    if tag:
        query = query.filter(Contact.tags.ilike(f"%{tag}%"))

    contacts = query.order_by(Contact.updated_at.desc()).all()

    ctx = base_context(request, current_user)
    ctx.update({
        "contacts": contacts, "pipeline_stages": PIPELINE_STAGES,
        "q": q, "stage": stage, "tag": tag,
    })
    return templates.TemplateResponse("contacts/index.html", ctx)


@router.post("/contacts")
async def store(
    request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth),
    name: str = Form(""), phone: str = Form(""), email: str = Form(""),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    contact = Contact(
        user_id=current_user.tenant_id, name=name.strip() or None,
        phone=phone.strip() or None, email=email.strip() or None,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    flash(request, "Contacto creado.")
    return RedirectResponse(f"/contacts/{contact.id}", status_code=302)


@router.get("/contacts/{contact_id}", response_class=HTMLResponse)
async def show(contact_id: int, request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    contact = _contact_or_none(contact_id, current_user.tenant_id, db)
    if not contact:
        flash(request, "Contacto no encontrado.", "error")
        return RedirectResponse("/contacts", status_code=302)

    ctx = base_context(request, current_user)
    ctx.update({"contact": contact, "pipeline_stages": PIPELINE_STAGES})
    return templates.TemplateResponse("contacts/show.html", ctx)


@router.post("/contacts/{contact_id}/update")
async def update(
    contact_id: int, request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth),
    name: str = Form(""), phone: str = Form(""), email: str = Form(""),
    tags: str = Form(""), pipeline_stage: str = Form("lead"), notes: str = Form(""),
    custom_field_keys: list[str] = Form([]), custom_field_values: list[str] = Form([]),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    contact = _contact_or_none(contact_id, current_user.tenant_id, db)
    if contact:
        contact.name = name.strip() or None
        contact.phone = phone.strip() or None
        contact.email = email.strip() or None
        contact.tags = ",".join(t.strip() for t in tags.split(",") if t.strip()) or None
        contact.notes = notes.strip() or None
        if pipeline_stage in PIPELINE_STAGES:
            contact.pipeline_stage = pipeline_stage

        custom_fields = {}
        for key, value in zip(custom_field_keys, custom_field_values):
            key = key.strip()
            if key:
                custom_fields[key] = value.strip()
        contact.custom_fields = custom_fields or None

        db.commit()
        flash(request, "Contacto actualizado.")
    return RedirectResponse(f"/contacts/{contact_id}", status_code=302)


@router.post("/contacts/{contact_id}/delete")
async def destroy(
    contact_id: int, request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    contact = _contact_or_none(contact_id, current_user.tenant_id, db)
    if contact:
        db.delete(contact)
        db.commit()
        flash(request, "Contacto eliminado.")
    return RedirectResponse("/contacts", status_code=302)
