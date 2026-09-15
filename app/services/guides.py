from app.config import APP_URL, META_VERIFY_TOKEN, EMAIL_POLL_INTERVAL_SECONDS


def get_guides() -> dict:
    """Contenido de las guías de conexión por plataforma.

    Es la única fuente de verdad: se usa tanto para renderizar la página
    de ayuda como para generar el instructivo descargable en texto plano.
    """
    webhook_url = f"{APP_URL}/api/webhook/meta"

    return {
        "whatsapp": {
            "label": "WhatsApp",
            "tagline": "Conecta tu número de WhatsApp Business y recibe/envía mensajes desde tu Inbox.",
            "requires": ["Cuenta de Meta for Developers", "Access Token", "Phone Number ID"],
            "steps": [
                {
                    "title": "Crea tu app en Meta for Developers",
                    "body": [
                        "Entra a developers.facebook.com e inicia sesión con tu cuenta de Facebook.",
                        "Ve a \"Mis apps\" → \"Crear app\" → elige el tipo \"Negocio\".",
                    ],
                },
                {
                    "title": "Agrega el producto WhatsApp",
                    "body": [
                        "Dentro de tu App, busca el producto \"WhatsApp\" y agrégalo.",
                        "Meta te asignará un número de prueba y una cuenta de WhatsApp Business (WABA).",
                    ],
                },
                {
                    "title": "Copia tus credenciales",
                    "body": [
                        "En WhatsApp → Introducción (API Setup), copia el \"Access token\" temporal, o genera uno permanente desde Configuración de la empresa → Usuarios del sistema.",
                        "Copia el \"Phone number ID\" que aparece junto a tu número de prueba o tu número verificado.",
                    ],
                },
                {
                    "title": "Configura el webhook en Meta",
                    "body": [
                        f"Ve a WhatsApp → Configuración → Webhooks y pega la URL: {webhook_url}",
                        f"En \"Verify token\" escribe exactamente: {META_VERIFY_TOKEN}",
                        "Suscríbete al campo \"messages\". Si vas a responder manualmente desde el celular en modo coexistence, suscríbete también a \"smb_message_echoes\".",
                    ],
                },
                {
                    "title": "Registra la cuenta en Metabridge",
                    "body": [
                        "Ve a Cuentas conectadas → Conectar cuenta → elige WhatsApp.",
                        "Completa el nombre de la cuenta, el ID de cuenta de plataforma, el Phone Number ID y el Access Token, luego guarda.",
                    ],
                },
                {
                    "title": "Prueba la conexión",
                    "body": [
                        "Envía un WhatsApp al número conectado desde tu celular.",
                        "El mensaje debe aparecer en tu Inbox en pocos segundos.",
                    ],
                },
            ],
        },
        "facebook": {
            "label": "Messenger",
            "tagline": "Conecta tu página de Facebook para chatear por Messenger desde tu Inbox.",
            "requires": ["Página de Facebook", "Cuenta de Meta for Developers", "Access Token de página"],
            "steps": [
                {
                    "title": "Crea tu app en Meta for Developers",
                    "body": [
                        "Entra a developers.facebook.com → \"Mis apps\" → \"Crear app\" → tipo \"Negocio\".",
                    ],
                },
                {
                    "title": "Agrega el producto Messenger",
                    "body": [
                        "Dentro de tu App, agrega el producto \"Messenger\".",
                        "En \"Configuración de Messenger\", vincula la página de Facebook que quieres conectar.",
                    ],
                },
                {
                    "title": "Genera el Access Token de la página",
                    "body": [
                        "En \"Tokens de acceso\", genera el token para tu página y cópialo.",
                        "Copia también el ID de la página (lo encuentras en la configuración de la página de Facebook).",
                    ],
                },
                {
                    "title": "Configura el webhook en Meta",
                    "body": [
                        f"Ve a Messenger → Configuración de webhooks y pega la URL: {webhook_url}",
                        f"En \"Verify token\" escribe exactamente: {META_VERIFY_TOKEN}",
                        "Suscríbete a los campos: messages, messaging_postbacks, message_deliveries, message_reads.",
                    ],
                },
                {
                    "title": "Registra la cuenta en Metabridge",
                    "body": [
                        "Ve a Cuentas conectadas → Conectar cuenta → elige Messenger.",
                        "Completa el nombre, el ID de página (platform_account_id) y el Access Token, luego guarda.",
                    ],
                },
                {
                    "title": "Prueba la conexión",
                    "body": [
                        "Escríbele a tu página desde Messenger.",
                        "El mensaje debe aparecer en tu Inbox y podrás responder desde ahí.",
                    ],
                },
            ],
        },
        "instagram": {
            "label": "Instagram",
            "tagline": "Conecta tu cuenta profesional de Instagram para gestionar tus DMs desde tu Inbox.",
            "requires": ["Cuenta de Instagram profesional", "Página de Facebook vinculada", "Access Token"],
            "steps": [
                {
                    "title": "Convierte tu cuenta en profesional",
                    "body": [
                        "Tu cuenta de Instagram debe ser \"Profesional\" (Empresa o Creador) y estar vinculada a una página de Facebook.",
                    ],
                },
                {
                    "title": "Agrega el producto Instagram en tu App de Meta",
                    "body": [
                        "En developers.facebook.com, dentro de tu App, agrega el producto \"Instagram\".",
                        "Vincula la cuenta de Instagram a través de la página de Facebook conectada.",
                    ],
                },
                {
                    "title": "Copia tus credenciales",
                    "body": [
                        "Genera el Access Token con permisos de Instagram (instagram_basic, instagram_manage_messages).",
                        "Copia el ID de tu cuenta de Instagram Business (IGSID / platform_account_id).",
                    ],
                },
                {
                    "title": "Configura el webhook en Meta",
                    "body": [
                        f"Usa la misma URL de webhook que Messenger: {webhook_url}",
                        f"Verify token: {META_VERIFY_TOKEN}",
                        "Suscríbete al campo \"messages\" dentro del producto Instagram.",
                    ],
                },
                {
                    "title": "Registra la cuenta en Metabridge",
                    "body": [
                        "Ve a Cuentas conectadas → Conectar cuenta → elige Instagram.",
                        "Completa el nombre, el ID de cuenta y el Access Token, luego guarda.",
                    ],
                },
                {
                    "title": "Prueba la conexión",
                    "body": [
                        "Envía un DM a tu cuenta de Instagram desde otro perfil.",
                        "El mensaje debe aparecer en tu Inbox en pocos segundos.",
                    ],
                },
            ],
        },
        "telegram": {
            "label": "Telegram",
            "tagline": "Crea un bot de Telegram y conéctalo en segundos, sin configurar webhooks a mano.",
            "requires": ["App de Telegram", "Token de @BotFather"],
            "steps": [
                {
                    "title": "Crea tu bot con BotFather",
                    "body": [
                        "Abre Telegram y busca el usuario @BotFather.",
                        "Escríbele /newbot y sigue los pasos (nombre y username del bot).",
                        "BotFather te entregará un token, algo como 123456:ABC-def...",
                    ],
                },
                {
                    "title": "Registra la cuenta en Metabridge",
                    "body": [
                        "Ve a Cuentas conectadas → Conectar cuenta → elige Telegram.",
                        "Ponle un nombre y pega el token del bot. No necesitas ID de cuenta, se obtiene automáticamente.",
                    ],
                },
                {
                    "title": "Metabridge configura el webhook por ti",
                    "body": [
                        "Al guardar, Metabridge registra el webhook automáticamente contra la API de Telegram. No hay que tocar nada en Meta ni en BotFather.",
                    ],
                },
                {
                    "title": "Prueba la conexión",
                    "body": [
                        "Búscate el bot en Telegram y envíale un mensaje.",
                        "Debe aparecer en tu Inbox y podrás responder desde ahí.",
                    ],
                },
            ],
        },
        "email": {
            "label": "Email",
            "tagline": "Conecta un correo por IMAP/SMTP para recibir y responder desde tu Inbox, sin webhooks.",
            "requires": ["Cuenta de correo (Gmail/Outlook/otro)", "Contraseña de aplicación"],
            "steps": [
                {
                    "title": "Activa el acceso IMAP en tu proveedor",
                    "body": [
                        "En Gmail: Configuración → Reenvío y POP/IMAP → habilita IMAP.",
                        "En Outlook: normalmente ya viene habilitado.",
                    ],
                },
                {
                    "title": "Genera una contraseña de aplicación",
                    "body": [
                        "Gmail y Outlook bloquean el login IMAP/SMTP con tu contraseña normal.",
                        "Genera una \"contraseña de aplicación\" desde la configuración de seguridad de tu cuenta.",
                    ],
                },
                {
                    "title": "Registra la cuenta en Metabridge",
                    "body": [
                        "Ve a Cuentas conectadas → Conectar cuenta → elige Email.",
                        "Completa tu correo, la contraseña de aplicación y los datos de servidor:",
                        "Gmail → SMTP: smtp.gmail.com:465, IMAP: imap.gmail.com:993",
                        "Outlook → SMTP: smtp.office365.com:587, IMAP: outlook.office365.com:993",
                    ],
                },
                {
                    "title": "Listo, sin webhooks",
                    "body": [
                        f"Metabridge revisa tu bandeja de entrada cada {EMAIL_POLL_INTERVAL_SECONDS} segundos y envía correos por SMTP.",
                    ],
                },
                {
                    "title": "Prueba la conexión",
                    "body": [
                        "Envíate un correo de prueba desde otra cuenta.",
                        "Debe aparecer en tu Inbox en el siguiente ciclo de revisión.",
                    ],
                },
            ],
        },
    }


def render_guide_text(platform: str, guide: dict) -> str:
    """Genera el instructivo descargable en texto plano para una plataforma."""
    lines = []
    title = f"Metabridge — Guía de conexión: {guide['label']}"
    lines.append(title)
    lines.append("=" * len(title))
    lines.append("")
    lines.append(guide["tagline"])
    lines.append("")
    lines.append("Necesitas:")
    for item in guide["requires"]:
        lines.append(f"  - {item}")
    lines.append("")
    for i, step in enumerate(guide["steps"], start=1):
        lines.append(f"{i}. {step['title']}")
        for line in step["body"]:
            lines.append(f"   - {line}")
        lines.append("")
    lines.append("-" * 40)
    lines.append(f"Registra tu cuenta en: {APP_URL}/accounts")
    lines.append("¿Dudas? Contacta a tu proveedor de Metabridge.")
    return "\n".join(lines)
