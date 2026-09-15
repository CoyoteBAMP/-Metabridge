# Guía de despliegue — Metabridge

Documento para quien va a desplegar Metabridge en QA y luego en producción: qué instalar, qué configurar y en qué orden. No asume conocimiento previo del proyecto.

## Índice

1. [Acción de seguridad urgente](#1-acción-de-seguridad-urgente-leer-antes-de-nada)
2. [Arquitectura en una línea](#2-arquitectura-en-una-línea)
3. [Requisitos del sistema](#3-requisitos-del-sistema)
4. [Instalación](#4-instalación)
5. [Variables de entorno](#5-variables-de-entorno)
6. [Base de datos y migraciones](#6-base-de-datos-y-migraciones)
7. [Levantar el servidor](#7-levantar-el-servidor)
8. [Dominio, HTTPS y webhooks](#8-dominio-https-y-webhooks)
9. [Almacenamiento de archivos subidos](#9-almacenamiento-de-archivos-subidos)
10. [Integraciones a conectar después de desplegar](#10-integraciones-a-conectar-después-de-desplegar)
11. [QA vs. producción](#11-qa-vs-producción)
12. [Checklist post-despliegue](#12-checklist-post-despliegue)
13. [Backups y mantenimiento](#13-backups-y-mantenimiento)
14. [Problemas comunes](#14-problemas-comunes)

---

## 1. Acción de seguridad urgente (leer antes de nada)

El archivo `.env` de este repo está **commiteado a git** (no hay `.gitignore`) y trae credenciales reales en texto plano, incluyendo una API key de Anthropic activa. Si este repo se subió a un remoto (GitHub `CoyoteBAMP/-Metabridge`), esa key quedó expuesta públicamente si el repo es público.

Antes de desplegar nada:

- [ ] Ir a [console.anthropic.com](https://console.anthropic.com) y **revocar/rotar** la API key que está en el `.env` actual.
- [ ] Cambiar el `DB_PASSWORD` que está en el `.env` actual (si esa contraseña se reutiliza en algún servidor real, cambiarla ahí también).
- [ ] Agregar un `.gitignore` con al menos:
  ```
  .env
  __pycache__/
  *.pyc
  static/uploads/
  ```
- [ ] Sacar `.env` del tracking de git: `git rm --cached .env` y commitear ese cambio.
- [ ] Generar un `SECRET_KEY` nuevo y aleatorio para cada entorno (ver sección 5) — el que está en el repo es de ejemplo/reutilizado y no debe usarse en QA ni producción.

Ningún archivo `.env` real (con datos de QA o de producción) debe volver a subirse al repo. Usa `.env.example` (ya existe en el repo, sin secretos) como plantilla y entrega los valores reales por un canal separado (gestor de secretos, variables de entorno del servidor/hosting, etc.).

---

## 2. Arquitectura en una línea

Es una app **FastAPI monolítica** (un solo proceso Python) que sirve tanto el panel web (HTML con Jinja2) como una API pública (`/api/v1/*`), recibe webhooks de Meta (WhatsApp/Messenger/Instagram) y Telegram, y corre un poller de email en un **hilo en segundo plano dentro del mismo proceso** (no hay workers separados tipo Celery/Redis). No hay frontend independiente ni build de JS/CSS — todo lo sirve el propio backend.

Esto tiene una implicancia directa para el despliegue: **debe correr como un único proceso** (ver sección 7).

## 3. Requisitos del sistema

- **Python 3.11** (el proyecto está compilado/probado con 3.11; no se ha validado con otras versiones).
- **MySQL** (5.7+ u 8.x) — o compatible (MariaDB debería funcionar vía `pymysql`, pero no está probado explícitamente aquí).
- Acceso de salida a internet desde el servidor (llamadas HTTPS a Graph API de Meta, API de Telegram, servidores SMTP/IMAP del cliente, API de Anthropic).
- Un dominio propio con **HTTPS válido** para QA y producción (obligatorio para que Meta y Telegram puedan entregar webhooks — ver sección 8).
- `git` para clonar/actualizar el código.

No hay `Dockerfile` ni `docker-compose.yml` en el repo actualmente — el despliegue descrito abajo es "tradicional" (venv + proceso administrado por systemd/supervisor + reverse proxy). Si el equipo de infraestructura prefiere contenerizar, la lógica es la misma; solo cambia el mecanismo de arranque.

## 4. Instalación

```bash
git clone <url-del-repo>
cd metabridge-fastapi

python3.11 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install --upgrade pip
pip install -r requirements.txt
```

Dependencias principales (de `requirements.txt`): `fastapi`, `uvicorn`, `sqlalchemy==1.4`, `pymysql` (driver MySQL), `alembic` (migraciones), `jinja2` (templates), `passlib[bcrypt]`/`bcrypt` (hash de contraseñas), `httpx` (llamadas a APIs externas), `anthropic` (IA), `python-dotenv`, `cryptography`.

## 5. Variables de entorno

Copia `.env.example` a `.env` en el servidor y completa con valores reales (nunca commitear este archivo):

```bash
cp .env.example .env
```

| Variable | Obligatoria | Descripción |
|---|---|---|
| `APP_NAME` | No | Nombre mostrado en el panel. Default `Metabridge`. |
| `APP_URL` | **Sí** | URL pública completa donde queda servida la app (ej. `https://app.tuclienteweb.com`, **sin** slash final). Se usa para armar URLs de webhooks de Telegram, URLs públicas de archivos subidos, y como base URL documentada en `docs/API.md`. Debe ser HTTPS en QA/producción. |
| `SECRET_KEY` | **Sí** | Firma las cookies de sesión (login del panel). Generar una distinta por entorno con `python -c "import secrets; print(secrets.token_hex(32))"`. Si se cambia, todas las sesiones activas se invalidan (los usuarios deben volver a loguear). |
| `DB_HOST`, `DB_PORT`, `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD` | **Sí** | Conexión a MySQL. |
| `META_VERIFY_TOKEN` | **Sí** (si se usa WhatsApp/Messenger/Instagram) | Token que Meta usa para verificar el webhook al configurarlo en el App Dashboard. Cadena arbitraria propia, no la da Meta. |
| `TELEGRAM_WEBHOOK_SECRET` | Sí (si se usa Telegram) | Secreto propio para validar que los webhooks de Telegram vienen de Telegram. |
| `EMAIL_POLL_INTERVAL_SECONDS` | No | Cada cuántos segundos se revisan las cuentas de email conectadas (IMAP). Default `30`. |
| `ANTHROPIC_API_KEY` | No | Si se deja vacía, el asistente de IA queda desactivado (el resto de la app funciona normal). Si se completa, habilita respuestas automáticas con Claude. Se obtiene en [console.anthropic.com](https://console.anthropic.com). |
| `AI_DEFAULT_MODEL` | No | Default `claude-haiku-4-5-20251001`. Solo aplica si hay `ANTHROPIC_API_KEY`. |

Notas:
- `SECRET_KEY`, `META_VERIFY_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` y `DB_PASSWORD` deben ser **distintos entre QA y producción**.
- Las credenciales de cada cuenta de WhatsApp/Messenger/Instagram/Telegram/Email **no van en `.env`**: se cargan desde el panel (`/accounts`) y quedan guardadas en la base de datos (tabla `connected_accounts`). El `.env` solo trae la config global de la app.

## 6. Base de datos y migraciones

Crear la base de datos vacía (recomendado `utf8mb4` para que emojis y caracteres especiales en los mensajes se guarden bien):

```sql
CREATE DATABASE metabridge CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'metabridge'@'%' IDENTIFIED BY 'una-contraseña-fuerte';
GRANT ALL PRIVILEGES ON metabridge.* TO 'metabridge'@'%';
FLUSH PRIVILEGES;
```

Con el `.env` ya apuntando a esa base, aplicar las migraciones:

```bash
alembic upgrade head
```

Esto crea todas las tablas (usuarios, cuentas conectadas, conversaciones, mensajes, plantillas, contactos, flujos, webhooks, etc.) — no hace falta ningún script de creación manual de tablas. Cada vez que se despliegue una nueva versión del código, correr `alembic upgrade head` antes de reiniciar el servidor si hay migraciones nuevas en `alembic/versions/`.

No existe seed/fixture de datos de ejemplo — el primer usuario se crea desde la pantalla de registro (`/register`) del propio panel.

## 7. Levantar el servidor

### ⚠️ Importante: un solo proceso/worker

El poller de email y la resincronización de webhooks de Telegram al arrancar corren como un **hilo en memoria del proceso** (`app/main.py`, eventos `startup`). Si se levanta la app con más de un worker (`uvicorn --workers N` con N>1, o gunicorn con varios workers), **cada worker va a correr su propio poller**, duplicando el envío de mensajes de email y registrando el webhook de Telegram varias veces. Hay que desplegar con **un único worker** y escalar verticalmente (más CPU/RAM a esa instancia), no horizontalmente con múltiples workers del mismo proceso.

### Desarrollo

```bash
python main.py
```
(usa `reload=True`, no apto para producción — recarga el proceso ante cualquier cambio de archivo).

### QA / Producción

Servir con uvicorn sin reload, detrás de un reverse proxy (nginx/Caddy) que termine TLS:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Administrado por systemd para que se reinicie solo si el proceso muere. Ejemplo de unit file (`/etc/systemd/system/metabridge.service`):

```ini
[Unit]
Description=Metabridge FastAPI
After=network.target mysql.service

[Service]
User=metabridge
WorkingDirectory=/opt/metabridge-fastapi
EnvironmentFile=/opt/metabridge-fastapi/.env
ExecStart=/opt/metabridge-fastapi/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now metabridge
```

Reverse proxy nginx mínimo (termina TLS con certbot/Let's Encrypt y reenvía al proceso local):

```nginx
server {
    listen 443 ssl;
    server_name app.tuclienteweb.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 8. Dominio, HTTPS y webhooks

- Tanto **Meta** (WhatsApp/Messenger/Instagram) como **Telegram** exigen que la URL del webhook sea HTTPS con certificado válido (no autofirmado). No hay forma de conectar cuentas reales de esas plataformas sin dominio + TLS.
- `APP_URL` en `.env` debe coincidir exactamente con el dominio público final. Si cambia (por ejemplo, se pasa de un dominio de pruebas a uno definitivo), hay que:
  1. Actualizar `APP_URL` en `.env` y reiniciar el proceso.
  2. Para **Telegram**: se re-registra solo al reiniciar (hay un evento de `startup` que lo hace automáticamente para todas las cuentas activas — ver `app/main.py`).
  3. Para **Meta**: hay que volver a configurar la URL del webhook manualmente en el App Dashboard de Meta (Meta **no** se resincroniza solo).
- El endpoint de verificación de Meta es `GET {APP_URL}/api/webhook/meta`, y debe configurarse en Meta con el mismo valor de `META_VERIFY_TOKEN` que está en `.env`.

## 9. Almacenamiento de archivos subidos

Los archivos multimedia (enviados desde el panel o recibidos por email) se guardan en disco local en `static/uploads/in/` y `static/uploads/out/`, relativos al directorio de trabajo del proceso. Estas carpetas:

- Se crean solas en el primer uso (no hace falta crearlas a mano).
- Deben estar en **disco persistente**, no en almacenamiento efímero — si el hosting reinicia/recrea el contenedor o instancia sin disco persistente, se pierden los archivos ya enviados/recibidos y los links rotos quedan en el historial de mensajes.
- Necesitan permiso de escritura para el usuario con el que corre el proceso.
- No hay límite de retención ni limpieza automática — conviene definir una política de backup/limpieza según cuánto espacio se espera usar (el límite por archivo subido es 20MB, ver `app/services/media_storage.py`).

## 10. Integraciones a conectar después de desplegar

Estas se configuran **desde el panel**, no en `.env` (cada cliente puede tener varias cuentas de cualquier plataforma):

- **WhatsApp / Messenger / Instagram**: requieren una app de Meta configurada con el webhook apuntando a `{APP_URL}/api/webhook/meta` y el `META_VERIFY_TOKEN` correcto, más el access token de cada cuenta cargado desde `/accounts`.
- **Telegram**: solo necesita el token del bot (se crea con [@BotFather](https://t.me/BotFather)) cargado desde `/accounts` — el webhook se registra solo.
- **Email**: credenciales IMAP/SMTP de la cuenta de correo del cliente, cargadas desde `/accounts`.
- **IA (opcional)**: `ANTHROPIC_API_KEY` en `.env` + activar y configurar el `business_context` en `/settings/ai`.

## 11. QA vs. producción

Recomendado mantener completamente separados entre QA y producción:

- Base de datos (distinto `DB_DATABASE`/credenciales — nunca QA apuntando a la BD de producción).
- `APP_URL` (subdominios distintos, ej. `qa.tuclienteweb.com` / `app.tuclienteweb.com`), cada uno con su propio certificado TLS.
- `SECRET_KEY`, `META_VERIFY_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (valores distintos).
- Cuentas conectadas (bots de Telegram de prueba, cuentas de WhatsApp/email de prueba) — no reutilizar las cuentas reales del cliente en QA.
- `ANTHROPIC_API_KEY`: puede ser la misma key en ambos si se quiere ahorrar, pero mejor separarlas para no mezclar consumo/costos de QA con los de producción.

## 12. Checklist post-despliegue

- [ ] `alembic upgrade head` corrió sin errores.
- [ ] El servicio quedó arriba con **un solo worker** (`systemctl status metabridge` o equivalente).
- [ ] `{APP_URL}/docs` carga (Swagger UI) — confirma que el proceso responde detrás del proxy con HTTPS.
- [ ] Se puede crear un usuario en `/register` y hacer login.
- [ ] Al menos una cuenta conectada de prueba (Telegram es la más rápida) responde end-to-end: mensaje entrante llega a `/inbox`, respuesta sale de vuelta.
- [ ] `/monitor` muestra el evento del webhook de prueba sin errores.
- [ ] Los archivos subidos persisten después de un reinicio del proceso/instancia.

Para pruebas funcionales más a fondo por tipo de negocio, usar el manual ya existente: [`docs/TESTING_MANUAL.md`](./TESTING_MANUAL.md). Para el detalle de cada endpoint de la API pública: [`docs/API.md`](./API.md).

## 13. Backups y mantenimiento

- Backup periódico de la base de datos MySQL (contiene todo: usuarios, conversaciones, mensajes, plantillas, configuración de IA, webhooks). No hay mecanismo de backup incluido en el proyecto — debe configurarse a nivel de infraestructura (`mysqldump` programado, snapshot del proveedor de hosting, etc.).
- Backup de `static/uploads/` si se quiere conservar el historial de archivos multimedia enviados/recibidos.
- Los logs van a stdout/stderr del proceso (no hay archivo de log propio) — capturarlos vía journald (si se usa systemd) o el mecanismo de logging del hosting.

## 14. Problemas comunes

- **Los webhooks de Meta no llegan**: revisar que `APP_URL` tenga HTTPS válido y que el webhook esté suscrito a los campos correctos en el App Dashboard de Meta. Revisar `/monitor` — si ni siquiera aparece el evento, el problema es de red/DNS/TLS antes de llegar a la app.
- **Los mensajes de email se duplican o el bot de Telegram queda registrado más de una vez**: casi seguro el proceso está corriendo con más de un worker (ver sección 7).
- **Sesión se cierra sola / todos los usuarios deslogueados de golpe**: `SECRET_KEY` cambió entre despliegues.
- **Archivos multimedia enviados antes de un despliegue ya no cargan**: `static/uploads/` no estaba en disco persistente.
- **`alembic upgrade head` falla por conexión**: confirmar que `DB_HOST`/`DB_PORT`/credenciales en `.env` son accesibles desde el servidor de la app (no solo desde tu máquina local), y que la base ya existe (alembic no la crea).
