# Metabridge

Plataforma para centralizar los mensajes de WhatsApp, Messenger, Instagram, Telegram y email en un solo panel. Incluye flujos de respuesta automática, asistente de IA, CRM de contactos y una API pública con webhooks salientes para integrarse con otros sistemas (por ejemplo, TUIN).

Hecho con FastAPI, SQLAlchemy, MySQL y plantillas Jinja.

## Requisitos

- Python 3.11
- MySQL 8 (con la base de datos ya creada)

## Cómo levantarlo en local

```bash
# 1. Entorno virtual y dependencias
python -m venv venv
venv\Scripts\activate            # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# 2. Panel (CSS y JS): solo si vas a cambiar plantillas o estilos
npm install
npm run build        # o: npm run watch mientras desarrollas

# 3. Variables de entorno
copy .env.example .env           # Linux/Mac: cp .env.example .env
# Edita .env con los datos de tu MySQL y tus tokens

# 4. Crear las tablas
alembic upgrade head

# 5. Levantar el servidor
python main.py
```

La app queda en http://localhost:8000. Registra un usuario en `/register` y desde el panel conecta tus cuentas.

La documentación interactiva de la API está en http://localhost:8000/docs, y http://localhost:8000/health dice si el servidor y la base de datos están respondiendo.

El CSS compilado (`static/css/app.css`) y Alpine (`static/js/alpine.min.js`) ya vienen en el repo, así que el servidor no necesita Node. Si cambias clases de Tailwind en `templates/` o el CSS en `frontend/app.css`, corre `npm run build` y sube también el archivo generado.

## Qué incluye

- Inbox unificado con búsqueda, filtros, estados (abierta/pendiente/cerrada), no leídos, notas internas y respuestas rápidas (escribe `/` en el mensaje).
- Dashboard con mensajes por día, por plataforma y tiempo de respuesta.
- Equipos: el dueño invita administradores y agentes; los agentes no entran a la configuración.
- Flujos automáticos, asistente de IA, CRM de contactos y plantillas.
- API pública con API key, webhooks salientes firmados, con reintentos, cola y reenvío desde el panel.
- Recuperar contraseña, verificación de correo, modo oscuro y avisos por correo cuando algo deja de funcionar.

## Pruebas

```bash
python -m pytest
```

Si no tienes pytest instalado, las mismas pruebas corren con:

```bash
python -m unittest discover -s tests -t .
```

Las pruebas no necesitan MySQL ni conexión a internet. En GitHub corren solas en cada push y en cada pull request (ver [.github/workflows/tests.yml](.github/workflows/tests.yml)).

## Estructura

```
app/
  models/        Tablas (SQLAlchemy)
  routers/api/   API pública /api/v1 (autenticada con X-API-Key)
  routers/web/   Panel web (sesión de navegador)
  services/      Integración con cada plataforma, motor de flujos, IA
  security.py    Firma de webhooks de Meta y límites de peticiones (memoria o base)
  crypto.py      Cifrado de tokens y contraseñas en la base
  mailer.py      Correos del sistema (SMTP propio)
  tasks.py       Envío de webhooks salientes con reintentos
alembic/         Migraciones de la base de datos
templates/       Vistas del panel
frontend/        Fuente del CSS (Tailwind); se compila a static/css/app.css
tests/           Pruebas automáticas
docs/            Documentación de la API, despliegue y pruebas manuales
```

## Documentación

- [docs/API.md](docs/API.md): cómo usar la API pública y recibir webhooks (incluye colección de Postman).
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): despliegue en servidor y todas las variables de entorno.
- [docs/TESTING_MANUAL.md](docs/TESTING_MANUAL.md): pruebas manuales por tipo de negocio.
