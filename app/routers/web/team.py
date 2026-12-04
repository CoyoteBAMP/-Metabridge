"""Equipo: el dueño invita miembros (administradores o agentes) que comparten sus datos."""
from datetime import datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app import account_links, mailer
from app.config import APP_NAME, APP_URL
from app.database import get_db
from app.deps import base_context, check_csrf, flash, require_auth
from app.models.user import User
from app.security import make_limiter
from app.templating import templates

router = APIRouter()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
invite_limiter = make_limiter(limit=20, window=60 * 60)


def _members(db: Session, owner: User) -> list:
    return db.query(User).filter(User.owner_id == owner.id).order_by(User.created_at).all()


def _team_page(request: Request, db: Session, owner: User, errors=None, invite_link=None, status_code=200):
    ctx = base_context(request, owner, errors=errors)
    ctx.update({"members": _members(db, owner), "invite_link": invite_link, "roles": User.ROLE_LABELS})
    return templates.TemplateResponse("team/index.html", ctx, status_code=status_code)


@router.get("/team", response_class=HTMLResponse)
async def index(request: Request, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    return _team_page(request, db, current_user)


@router.post("/team/invite", response_class=HTMLResponse)
async def invite(
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    email: str = Form(...),
    role: str = Form("agent"),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    email = email.strip().lower()
    if role not in account_links.INVITE_ROLES:
        role = "agent"
    if "@" not in email or len(email) > 255:
        return _team_page(request, db, current_user, errors={"email": "Escribe un correo válido."}, status_code=422)
    if db.query(User).filter(User.email == email).first():
        return _team_page(request, db, current_user,
                          errors={"email": "Ese correo ya tiene una cuenta en Metabridge."}, status_code=422)
    allowed, _ = invite_limiter.hit(f"owner:{current_user.id}")
    if not allowed:
        return _team_page(request, db, current_user,
                          errors={"email": "Enviaste muchas invitaciones; espera un rato."}, status_code=429)

    link = f"{str(APP_URL).rstrip('/')}/invite/{account_links.make_invite_token(current_user, email, role)}"
    sent = mailer.send(
        email,
        f"{current_user.name} te invitó a {APP_NAME}",
        f"Hola,\n\n{current_user.name} te invitó a su equipo en {APP_NAME} como "
        f"{User.ROLE_LABELS[role].lower()}.\n\nCrea tu acceso aquí (el enlace dura 7 días):\n\n{link}\n",
    )
    flash(request, f"Invitación {'enviada a' if sent else 'creada para'} {email}.")
    # El enlace también se muestra al dueño, por si el correo no llega o el SMTP no está configurado.
    return _team_page(request, db, current_user, invite_link=link)


def _own_member(db: Session, owner: User, member_id: int):
    return db.query(User).filter(User.id == member_id, User.owner_id == owner.id).first()


@router.post("/team/{member_id}/role")
async def change_role(
    member_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    role: str = Form(...),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    member = _own_member(db, current_user, member_id)
    if member and role in account_links.INVITE_ROLES:
        member.role = role
        db.commit()
        flash(request, f"{member.name} ahora es {User.ROLE_LABELS[role].lower()}.")
    return RedirectResponse("/team", status_code=302)


@router.post("/team/{member_id}/delete")
async def remove(
    member_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_auth),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    member = _own_member(db, current_user, member_id)
    if member:
        name = member.name
        db.delete(member)
        db.commit()
        flash(request, f"{name} ya no tiene acceso a la cuenta.")
    return RedirectResponse("/team", status_code=302)


@router.get("/invite/{token}", response_class=HTMLResponse)
def show_invite(token: str, request: Request, db: Session = Depends(get_db)):
    found = account_links.check_invite_token(token, db)
    ctx = base_context(request)
    ctx.update({"token": token, "invalid": found is None})
    if found:
        owner, email, role = found
        ctx.update({"owner_name": owner.name, "email": email, "role_label": User.ROLE_LABELS[role]})
    return templates.TemplateResponse("auth/invite.html", ctx, status_code=200 if found else 400)


@router.post("/invite/{token}", response_class=HTMLResponse)
async def accept_invite(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
    name: str = Form(...),
    password: str = Form(...),
    password_confirmation: str = Form(...),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    found = account_links.check_invite_token(token, db)
    if not found:
        ctx = base_context(request)
        ctx.update({"token": token, "invalid": True})
        return templates.TemplateResponse("auth/invite.html", ctx, status_code=400)
    owner, email, role = found

    error = None
    if not name.strip() or len(name) > 100:
        error = "Escribe tu nombre (máximo 100 caracteres)."
    elif len(password) < 8:
        error = "La contraseña debe tener al menos 8 caracteres."
    elif password != password_confirmation:
        error = "Las contraseñas no coinciden."
    if error:
        ctx = base_context(request, errors={"form": error})
        ctx.update({"token": token, "invalid": False, "owner_name": owner.name, "email": email,
                    "role_label": User.ROLE_LABELS[role]})
        return templates.TemplateResponse("auth/invite.html", ctx, status_code=422)

    member = User(
        name=name.strip(), email=email, password=pwd_context.hash(password),
        owner_id=owner.id, role=role, company=owner.company,
        email_verified_at=datetime.utcnow(),  # llegó con el enlace que se mandó a ese correo
    )
    db.add(member)
    db.commit()
    request.session.clear()
    request.session["user_id"] = member.id
    flash(request, f"¡Bienvenido al equipo de {owner.name}!")
    return RedirectResponse("/dashboard", status_code=302)
