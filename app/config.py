import os
from dotenv import load_dotenv

load_dotenv()

APP_NAME = os.getenv("APP_NAME", "Metabridge")
APP_URL = os.getenv("APP_URL", "http://localhost:8000")
# Hora local del negocio para contar "días" en métricas. -6 = Ciudad de México (sin horario de verano desde 2022).
APP_UTC_OFFSET_HOURS = float(os.getenv("APP_UTC_OFFSET_HOURS", "-6"))
_DEFAULT_SECRET_KEY = "cambia-esto-en-produccion-con-una-clave-segura"
SECRET_KEY = os.getenv("SECRET_KEY", _DEFAULT_SECRET_KEY)
# Producción = la app se sirve por HTTPS. Ahí la cookie de sesión solo viaja por HTTPS
# y la app no arranca con la SECRET_KEY de ejemplo.
IS_PRODUCTION = APP_URL.startswith("https://")
if IS_PRODUCTION and (SECRET_KEY == _DEFAULT_SECRET_KEY or len(SECRET_KEY) < 32):
    raise RuntimeError(
        "SECRET_KEY no está configurada (o tiene menos de 32 caracteres). Genera una con: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )

# Cookie de sesión solo por HTTPS. Por defecto sí en producción; ponla en false si
# APP_URL es https (ngrok, etc.) pero abres el panel desde http://localhost.
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "true" if IS_PRODUCTION else "false").lower() == "true"

# Clave para cifrar tokens y contraseñas de las cuentas conectadas. Genera una con:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "")

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_DATABASE = os.getenv("DB_DATABASE", "metabridge")
DB_USERNAME = os.getenv("DB_USERNAME", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

DATABASE_URL = f"mysql+pymysql://{DB_USERNAME}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_DATABASE}"

META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "metabridge_webhook_secret")
# App Secret de la app de Meta (App Dashboard → Configuración → Básica). Se usa
# para validar la firma X-Hub-Signature-256 de cada webhook entrante. Si está
# vacío, la validación se omite (solo aceptable en desarrollo local).
META_APP_SECRET = os.getenv("META_APP_SECRET", "")

# Límite de peticiones a /api/v1/* por API key, por minuto.
# "memory" (un solo proceso, default) o "database" (varios workers comparten los contadores).
RATE_LIMIT_BACKEND = os.getenv("RATE_LIMIT_BACKEND", "memory").lower()
API_RATE_LIMIT_PER_MINUTE = int(os.getenv("API_RATE_LIMIT_PER_MINUTE", "120"))

# Intentos fallidos de login permitidos (por email y por IP) antes de bloquear.
LOGIN_MAX_FAILED_ATTEMPTS = int(os.getenv("LOGIN_MAX_FAILED_ATTEMPTS", "5"))
LOGIN_LOCKOUT_MINUTES = int(os.getenv("LOGIN_LOCKOUT_MINUTES", "15"))

# Reintentos de webhooks salientes (hacia sistemas externos como TUIN).
WEBHOOK_MAX_ATTEMPTS = int(os.getenv("WEBHOOK_MAX_ATTEMPTS", "3"))
WEBHOOK_RETRY_BASE_SECONDS = float(os.getenv("WEBHOOK_RETRY_BASE_SECONDS", "2"))
# Mínimo de segundos entre dos avisos por correo del mismo webhook o de la misma cuenta.
ALERT_COOLDOWN_SECONDS = int(os.getenv("ALERT_COOLDOWN_SECONDS", "3600"))
# Hilos que envían webhooks en segundo plano.
WEBHOOK_WORKERS = int(os.getenv("WEBHOOK_WORKERS", "2"))
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "metabridge_tg_secret")
EMAIL_POLL_INTERVAL_SECONDS = int(os.getenv("EMAIL_POLL_INTERVAL_SECONDS", "30"))

# SMTP propio de Metabridge para correos del sistema (recuperar contraseña, verificar correo, avisos).
MAIL_HOST = os.getenv("MAIL_HOST", "")
MAIL_PORT = int(os.getenv("MAIL_PORT", "465"))
MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
MAIL_FROM = os.getenv("MAIL_FROM", "")
MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "true").lower() == "true"

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
AI_DEFAULT_MODEL = os.getenv("AI_DEFAULT_MODEL", "claude-haiku-4-5-20251001")
