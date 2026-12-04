"""Enlaces firmados para recuperar la contraseña y verificar el correo.

No se guardan en la base: van firmados con SECRET_KEY y caducan solos.
- El de contraseña incluye una huella del hash actual, así que deja de servir en
  cuanto se cambia la contraseña (se puede usar una sola vez).
- El de verificación incluye el email, así que no sirve si el usuario lo cambia.
"""
import hashlib

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import SECRET_KEY

RESET_MAX_AGE = 60 * 60            # 1 hora
VERIFY_MAX_AGE = 7 * 24 * 60 * 60  # 7 días

_reset = URLSafeTimedSerializer(SECRET_KEY, salt="metabridge-password-reset")
_verify = URLSafeTimedSerializer(SECRET_KEY, salt="metabridge-email-verify")


def _fingerprint(password_hash: str) -> str:
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


def make_reset_token(user) -> str:
    return _reset.dumps({"uid": user.id, "pw": _fingerprint(user.password)})


def check_reset_token(token: str, db):
    """Devuelve el usuario si el enlace es válido; si no, None."""
    from app.models.user import User
    try:
        data = _reset.loads(token, max_age=RESET_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    user = db.query(User).filter(User.id == data.get("uid")).first()
    if not user or data.get("pw") != _fingerprint(user.password):
        return None
    return user


def make_verify_token(user) -> str:
    return _verify.dumps({"uid": user.id, "email": user.email})


def check_verify_token(token: str, db):
    from app.models.user import User
    try:
        data = _verify.loads(token, max_age=VERIFY_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    user = db.query(User).filter(User.id == data.get("uid")).first()
    if not user or user.email != data.get("email"):
        return None
    return user


INVITE_MAX_AGE = 7 * 24 * 60 * 60  # 7 días
INVITE_ROLES = ("admin", "agent")
_invite = URLSafeTimedSerializer(SECRET_KEY, salt="metabridge-team-invite")


def make_invite_token(owner, email: str, role: str) -> str:
    return _invite.dumps({"owner": owner.id, "email": email.strip().lower(), "role": role})


def check_invite_token(token: str, db):
    """Devuelve (dueño, email, rol) si la invitación es válida y el correo todavía no tiene cuenta."""
    from app.models.user import User
    try:
        data = _invite.loads(token, max_age=INVITE_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    owner = db.query(User).filter(User.id == data.get("owner"), User.owner_id.is_(None)).first()
    email = data.get("email", "")
    if not owner or data.get("role") not in INVITE_ROLES:
        return None
    if db.query(User).filter(User.email == email).first():
        return None  # ya se usó (o ese correo ya tiene cuenta)
    return owner, email, data["role"]
