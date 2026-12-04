from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_api_user
from app.models.contact import Contact

router = APIRouter()

PIPELINE_STAGES = ["lead", "contacted", "negotiating", "won", "lost"]


def _serialize(contact: Contact) -> dict:
    return {
        "id": contact.id,
        "name": contact.name,
        "phone": contact.phone,
        "email": contact.email,
        "tags": contact.tag_list,
        "pipeline_stage": contact.pipeline_stage,
        "notes": contact.notes,
        "custom_fields": contact.custom_fields or {},
        "created_at": contact.created_at,
        "updated_at": contact.updated_at,
    }


class ContactUpdateRequest(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    tags: list[str] | None = None
    pipeline_stage: str | None = None
    notes: str | None = None
    custom_fields: dict | None = None


@router.get("/contacts")
def list_contacts(
    tag: str | None = None, stage: str | None = None,
    db: Session = Depends(get_db), current_user=Depends(get_api_user),
):
    query = db.query(Contact).filter(Contact.user_id == current_user.tenant_id)
    if stage:
        query = query.filter(Contact.pipeline_stage == stage)
    if tag:
        query = query.filter(Contact.tags.ilike(f"%{tag}%"))
    return [_serialize(c) for c in query.order_by(Contact.updated_at.desc()).all()]


@router.get("/contacts/{contact_id}")
def get_contact(contact_id: int, db: Session = Depends(get_db), current_user=Depends(get_api_user)):
    contact = db.query(Contact).filter(Contact.id == contact_id, Contact.user_id == current_user.tenant_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contacto no encontrado.")
    return _serialize(contact)


@router.patch("/contacts/{contact_id}")
def update_contact(
    contact_id: int, body: ContactUpdateRequest,
    db: Session = Depends(get_db), current_user=Depends(get_api_user),
):
    contact = db.query(Contact).filter(Contact.id == contact_id, Contact.user_id == current_user.tenant_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contacto no encontrado.")

    if body.name is not None:
        contact.name = body.name or None
    if body.phone is not None:
        contact.phone = body.phone or None
    if body.email is not None:
        contact.email = body.email or None
    if body.tags is not None:
        contact.tags = ",".join(t.strip() for t in body.tags if t.strip()) or None
    if body.pipeline_stage is not None:
        if body.pipeline_stage not in PIPELINE_STAGES:
            raise HTTPException(status_code=400, detail=f"pipeline_stage debe ser uno de: {', '.join(PIPELINE_STAGES)}")
        contact.pipeline_stage = body.pipeline_stage
    if body.notes is not None:
        contact.notes = body.notes or None
    if body.custom_fields is not None:
        contact.custom_fields = body.custom_fields or None

    db.commit()
    db.refresh(contact)
    return _serialize(contact)
