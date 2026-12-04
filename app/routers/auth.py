from app.templating import templates
import secrets
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from passlib.context import CryptContext

from app.database import get_db
from app.deps import base_context, check_csrf, flash, set_old, get_csrf_token
from datetime import datetime

from app import account_links, mailer
from app.deps import require_auth
from app.models.user import User
from app.config import APP_NAME, APP_URL, LOGIN_MAX_FAILED_ATTEMPTS, LOGIN_LOCKOUT_MINUTES
from app.security import make_limiter

router = APIRouter()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
# Por IP se permite más, porque varias personas pueden compartir IP (red de la oficina o universidad).
login_limiter_email = make_limiter(limit=LOGIN_MAX_FAILED_ATTEMPTS, window=LOGIN_LOCKOUT_MINUTES * 60)
login_limiter_ip = make_limiter(limit=LOGIN_MAX_FAILED_ATTEMPTS * 4, window=LOGIN_LOCKOUT_MINUTES * 60)
# Para que "olvidé mi contraseña" no sirva para inundar el correo de alguien.
reset_limiter = make_limiter(limit=3, window=15 * 60)


def _link(path: str) -> str:
    return f"{str(APP_URL).rstrip('/')}{path}"


def send_verification_email(user: User) -> bool:
    link = _link(f"/verify-email/{account_links.make_verify_token(user)}")
    return mailer.send(
        user.email,
        f"Confirma tu correo en {APP_NAME}",
        f"Hola {user.name},\n\n"
        f"Confirma tu correo para terminar de activar tu cuenta de {APP_NAME}:\n\n{link}\n\n"
        "El enlace dura 7 días. Si no creaste esta cuenta, ignora este correo.",
    )


@router.get("/login", response_class=HTMLResponse)
def show_login(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse("/dashboard", status_code=302)
    return templates.TemplateResponse("auth/login.html", base_context(request))


@router.get("/register", response_class=HTMLResponse)
def show_register(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse("/dashboard", status_code=302)
    return templates.TemplateResponse("auth/register.html", base_context(request))


@router.post("/login")
async def login(
    request: Request,
    db: Session = Depends(get_db),
    email: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)

    # Se cuenta por email y por IP: lo primero frena que adivinen la contraseña
    # de una cuenta, lo segundo que una misma IP pruebe muchas cuentas.
    client_ip = request.client.host if request.client else "desconocida"
    email_key = email.strip().lower()
    limits = [(login_limiter_email, email_key), (login_limiter_ip, client_ip)]
    for limiter, key in limits:
        allowed, retry_after = limiter.check(key)
        if not allowed:
            set_old(request, {"email": email})
            minutes = max(1, -(-retry_after // 60))
            ctx = base_context(request, errors={
                "email": f"Demasiados intentos fallidos. Intenta de nuevo en {minutes} minuto{'s' if minutes != 1 else ''}.",
            })
            return templates.TemplateResponse(
                "auth/login.html", ctx, status_code=429, headers={"Retry-After": str(retry_after)},
            )

    user = db.query(User).filter(User.email == email).first()
    if not user or not pwd_context.verify(password, user.password):
        for limiter, key in limits:
            limiter.hit(key)
        set_old(request, {"email": email})
        ctx = base_context(request, errors={"email": "Credenciales incorrectas."})
        return templates.TemplateResponse("auth/login.html", ctx, status_code=422)

    login_limiter_email.reset(email_key)
    request.session["user_id"] = user.id
    return RedirectResponse("/dashboard", status_code=302)


@router.post("/register")
async def register(
    request: Request,
    db: Session = Depends(get_db),
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    password_confirmation: str = Form(...),
    company: str = Form(default=""),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    errors = {}

    if len(name) > 100:
        errors["name"] = "El nombre no puede superar 100 caracteres."
    if password != password_confirmation:
        errors["password"] = "Las contraseñas no coinciden."
    if len(password) < 8:
        errors["password"] = "La contraseña debe tener al menos 8 caracteres."
    if db.query(User).filter(User.email == email).first():
        errors["email"] = "Este email ya está registrado."

    if errors:
        set_old(request, {"name": name, "email": email, "company": company})
        ctx = base_context(request, errors=errors)
        return templates.TemplateResponse("auth/register.html", ctx, status_code=422)

    user = User(
        name=name,
        company=company.strip() or None,
        email=email,
        password=pwd_context.hash(password),
        api_key="mb_live_" + secrets.token_hex(16),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    request.session["user_id"] = user.id
    flash(request, f"api_key:{user.api_key}", "api_key_new")
    send_verification_email(user)
    return RedirectResponse("/dashboard", status_code=302)


@router.get("/forgot-password", response_class=HTMLResponse)
def show_forgot(request: Request):
    return templates.TemplateResponse("auth/forgot.html", base_context(request))


@router.post("/forgot-password", response_class=HTMLResponse)
async def forgot(request: Request, db: Session = Depends(get_db), email: str = Form(...), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    email_key = email.strip().lower()
    client_ip = request.client.host if request.client else "desconocida"

    allowed, _ = reset_limiter.hit(f"email:{email_key}")
    if allowed:
        allowed, _ = reset_limiter.hit(f"ip:{client_ip}")
    if allowed:
        user = db.query(User).filter(User.email == email.strip()).first()
        if user:
            link = _link(f"/reset-password/{account_links.make_reset_token(user)}")
            mailer.send(
                user.email,
                f"Recupera tu contraseña de {APP_NAME}",
                f"Hola {user.name},\n\n"
                f"Para crear una contraseña nueva entra a este enlace (dura 1 hora y sirve una sola vez):\n\n{link}\n\n"
                "Si no lo pediste, ignora este correo: tu contraseña no cambia.",
            )
    # Misma respuesta exista o no la cuenta (y aunque se haya llegado al límite),
    # para no revelar qué correos están registrados.
    ctx = base_context(request)
    ctx["sent"] = True
    return templates.TemplateResponse("auth/forgot.html", ctx)


@router.get("/reset-password/{token}", response_class=HTMLResponse)
def show_reset(token: str, request: Request, db: Session = Depends(get_db)):
    user = account_links.check_reset_token(token, db)
    ctx = base_context(request)
    ctx.update({"token": token, "invalid": user is None, "email": user.email if user else ""})
    return templates.TemplateResponse("auth/reset.html", ctx, status_code=200 if user else 400)


@router.post("/reset-password/{token}", response_class=HTMLResponse)
async def reset(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
    password: str = Form(...),
    password_confirmation: str = Form(...),
    csrf_token: str = Form(...),
):
    check_csrf(request, csrf_token)
    user = account_links.check_reset_token(token, db)
    if not user:
        ctx = base_context(request)
        ctx.update({"token": token, "invalid": True, "email": ""})
        return templates.TemplateResponse("auth/reset.html", ctx, status_code=400)

    error = None
    if len(password) < 8:
        error = "La contraseña debe tener al menos 8 caracteres."
    elif password != password_confirmation:
        error = "Las contraseñas no coinciden."
    if error:
        ctx = base_context(request, errors={"password": error})
        ctx.update({"token": token, "invalid": False, "email": user.email})
        return templates.TemplateResponse("auth/reset.html", ctx, status_code=422)

    user.password = pwd_context.hash(password)
    if not user.email_verified_at:
        user.email_verified_at = datetime.utcnow()  # abrió el enlace de su correo, así que es suyo
    db.commit()
    login_limiter_email.reset(user.email.strip().lower())

    request.session.clear()
    flash(request, "Listo, tu contraseña cambió. Ya puedes iniciar sesión.")
    return RedirectResponse("/login", status_code=302)


@router.get("/verify-email/{token}")
def verify_email(token: str, request: Request, db: Session = Depends(get_db)):
    user = account_links.check_verify_token(token, db)
    if not user:
        flash(request, "El enlace de verificación no es válido o ya venció. Pide uno nuevo desde el panel.", "error")
    else:
        if not user.email_verified_at:
            user.email_verified_at = datetime.utcnow()
            db.commit()
        flash(request, "Tu correo quedó verificado.")
    return RedirectResponse("/dashboard" if request.session.get("user_id") else "/login", status_code=302)


@router.post("/verify-email/resend")
async def resend_verification(request: Request, csrf_token: str = Form(...), current_user=Depends(require_auth)):
    check_csrf(request, csrf_token)
    if current_user.email_verified_at:
        return RedirectResponse("/dashboard", status_code=302)
    allowed, _ = reset_limiter.hit(f"verify:{current_user.id}")
    if not allowed:
        flash(request, "Ya te enviamos varios enlaces; espera unos minutos.", "error")
    elif send_verification_email(current_user):
        flash(request, f"Te enviamos el enlace a {current_user.email}.")
    else:
        flash(request, "No se pudo enviar el correo en este momento. Intenta más tarde.", "error")
    return RedirectResponse("/dashboard", status_code=302)


@router.post("/logout")
async def logout(request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    request.session.clear()
    return RedirectResponse("/login", status_code=302)

