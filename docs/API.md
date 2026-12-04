# API de Metabridge

Esta guía es para el equipo técnico del cliente: qué rutas llamar para enviar mensajes/plantillas por WhatsApp, Messenger e Instagram, y cómo recibir notificaciones (webhooks salientes) cuando llega un mensaje, hay un interesado, una venta o una pregunta.

Junto a este documento hay una colección de Postman lista para importar: `metabridge.postman_collection.json` + `metabridge.postman_environment.json`.

## Índice

1. [Autenticación](#1-autenticación)
2. [Base URL](#2-base-url)
3. [Enviar un mensaje libre](#3-enviar-un-mensaje-libre)
4. [Plantillas](#4-plantillas)
5. [Conversaciones](#5-conversaciones)
6. [Cuentas conectadas](#6-cuentas-conectadas)
7. [Contactos (CRM)](#7-contactos-crm)
8. [Webhooks salientes](#8-webhooks-salientes-notificaciones-a-tu-sistema)
9. [Webhook entrante de Meta (referencia)](#9-webhook-entrante-de-meta-referencia)
10. [Flujos](#10-flujos)
11. [Códigos de error comunes](#11-códigos-de-error-comunes)
12. [Ejemplo end-to-end (curl)](#12-ejemplo-end-to-end-curl)

## Antes de empezar

- [ ] Tener tu API key (**Configuración → API Key**).
- [ ] Confirmar tu `APP_URL` (dominio donde está desplegado Metabridge).
- [ ] Tener al menos una cuenta conectada activa (**Cuentas** en el panel, o `POST /api/v1/accounts`).
- [ ] Importar la colección de Postman y cargar tu API key en la variable `api_key` del entorno.

## 1. Autenticación

Todas las rutas de `/api/v1/*` requieren tu API key, enviada en el header:

```
X-API-Key: mb_live_xxxxxxxxxxxxxxxx
```

Ya **no** se acepta como query param (`?api_key=...`), porque la URL queda guardada en logs de servidores y proxies. Si la mandas así recibirás un `401`.

**Límite de peticiones:** cada API key puede hacer hasta 120 peticiones por minuto (configurable con `API_RATE_LIMIT_PER_MINUTE`). Si te pasas, la API responde `429` con el header `Retry-After` indicando cuántos segundos esperar.

Tu API key se genera y regenera desde el panel en **Configuración → API Key** (`/settings/api-key`). Regenerarla invalida la anterior de inmediato — si tienes integraciones en producción, coordina el cambio antes de regenerar.

No existe otro método de autenticación (no hay OAuth ni JWT) para estas rutas. Las páginas del panel web (`/dashboard`, `/inbox`, etc.) usan sesión de navegador y no aplican a integraciones externas.

## 2. Base URL

```
{APP_URL}/api/v1
```

Donde `APP_URL` es el dominio donde tienes desplegado Metabridge (en desarrollo: `http://localhost:8000`).

Todas las respuestas son JSON. En `POST`/`PUT` envía siempre `Content-Type: application/json`.

Metabridge expone además documentación interactiva autogenerada (útil para explorar el esquema, no reemplaza esta guía porque no describe el header `X-API-Key`):

- `GET {APP_URL}/docs` — Swagger UI.
- `GET {APP_URL}/openapi.json` — esquema OpenAPI crudo.

---

## 3. Enviar un mensaje libre

`POST /api/v1/messages/send`

Envía texto (u otro tipo de contenido soportado por la plataforma) sin pasar por una plantilla.

```json
{
  "account_id": 1,
  "to": "5215512345678",
  "type": "text",
  "content": { "text": "Hola, ¿en qué te ayudamos?" }
}
```

- `account_id`: id de la cuenta conectada (`GET /api/v1/accounts` para listarlas).
- `to`: identificador del destinatario en esa plataforma (teléfono en WhatsApp, PSID en Messenger/Instagram).
- `content`: para `type: "text"` usa `{"text": "..."}`; para WhatsApp también puedes pasar el payload nativo de la Cloud API (imagen, plantilla de Meta, etc.) directamente en `content`.

Respuesta:
```json
{ "status": "sent", "result": { "...": "respuesta cruda de la plataforma" } }
```

---

## 4. Plantillas

Las plantillas se crean y editan desde el panel (**Plantillas**), pero **ya no se envían solas**: tu sistema decide cuándo enviarlas llamando a esta API. Los mensajes con `{variable}` en el cuerpo requieren que se los envíes al llamar `templates/send`.

### 4.1 Listar plantillas

`GET /api/v1/templates`

```json
[
  {
    "id": 4,
    "name": "Pedido confirmado",
    "category": "pedido",
    "platforms": ["whatsapp"],
    "body": "¡Tu pedido #{numero_pedido} está confirmado! Lo enviamos en 24-48h.",
    "required_variables": ["numero_pedido"]
  }
]
```

`platforms: []` significa que aplica a todas las plataformas conectadas.

### 4.2 Enviar una plantilla

`POST /api/v1/templates/send`

```json
{
  "platform": "whatsapp",
  "to": "5215512345678",
  "template_id": 4,
  "variables": { "numero_pedido": "10293" }
}
```

- `platform`: `whatsapp` | `facebook` | `instagram`.
- `to`: destinatario en esa plataforma.
- `template_id`: id obtenido de `GET /api/v1/templates`.
- `variables`: valores para cada `{variable}` que la plantilla requiera (`required_variables`). Si falta alguna, la API responde `422` con el detalle de cuáles faltan.
- `account_id` (opcional): solo necesario si tienes más de una cuenta conectada activa en esa `platform`; si solo tienes una, se usa automáticamente.

Respuesta:
```json
{ "status": "sent", "rendered_text": "¡Tu pedido #10293 está confirmado! Lo enviamos en 24-48h.", "result": { "...": "..." } }
```

Errores comunes: `404` (cuenta o plantilla no encontrada / plataforma sin cuenta activa), `422` (plantilla no aplica a esa plataforma, variables faltantes, o hay más de una cuenta y falta `account_id`).

---

## 5. Conversaciones

`GET /api/v1/conversations?page=1` — lista paginada (20 por página) de tus conversaciones, más recientes primero.

`GET /api/v1/conversations/{id}/messages?page=1` — historial de mensajes de una conversación (50 por página, más recientes primero).

---

## 6. Cuentas conectadas

CRUD sobre `/api/v1/accounts` (`GET`, `POST`, `GET /{id}`, `PUT /{id}`, `DELETE /{id}`). `platform` debe ser `whatsapp`, `facebook` o `instagram`; en WhatsApp se requiere además `phone_number_id`.

---

## 7. Contactos (CRM)

Cada conversación queda ligada automáticamente a una ficha de contacto (se crea sola en el primer mensaje) con etiquetas, notas, etapa de venta (`pipeline_stage`) y campos personalizados libres. Sirve para llevar el CRM de tus clientes sin importar por qué canal escribieron.

### 7.1 Listar contactos

`GET /api/v1/contacts` — admite filtros `?tag=vip` y `?stage=negotiating`.

```json
[
  {
    "id": 12,
    "name": "Ana Pérez",
    "phone": "5215512345678",
    "email": null,
    "tags": ["vip", "mayorista"],
    "pipeline_stage": "negotiating",
    "notes": "Pidió cotización para 50 unidades.",
    "custom_fields": { "rut": "12.345.678-9" },
    "created_at": "2026-07-28T15:04:00+00:00",
    "updated_at": "2026-08-01T10:00:00+00:00"
  }
]
```

### 7.2 Obtener / actualizar un contacto

`GET /api/v1/contacts/{id}`

`PATCH /api/v1/contacts/{id}` — envía solo los campos que quieras cambiar:

```json
{ "pipeline_stage": "won", "tags": ["vip", "cliente-activo"], "custom_fields": { "rut": "12.345.678-9" } }
```

`pipeline_stage` debe ser uno de: `lead`, `contacted`, `negotiating`, `won`, `lost`.

---

## 8. Webhooks salientes (notificaciones a tu sistema)

Regístralos vía API (`/api/v1/webhooks`) o desde el panel (**Webhooks**). Cada webhook tiene una URL, un `secret` (para verificar la firma) y una lista de eventos a los que está suscrito (si `events` es `null`, recibe todos).

`POST /api/v1/webhooks`
```json
{ "url": "https://tu-sistema.com/hooks/metabridge", "events": ["message.received", "lead.interested", "sale.completed"] }
```
La respuesta incluye el `secret` **una sola vez**; guárdalo.

### 7.1 Catálogo de eventos

| Evento | Cuándo se dispara |
|---|---|
| `message.received` | Llega un mensaje entrante de un contacto (WhatsApp/Messenger/Instagram). |
| `message.sent` | Se envió un mensaje saliente (por `/messages/send`, `/templates/send` o desde el inbox). |
| `lead.interested` | Una regla de un Flujo detectó interés del contacto (ej. preguntó precio o quiere agendar). |
| `sale.completed` | Una regla de un Flujo detectó que la venta se cerró. |
| `appointment.booked` | Una regla de un Flujo confirmó una cita agendada. |
| `question.received` | Una regla de un Flujo detectó una pregunta que requiere atención humana. |

Los últimos cuatro dependen de las reglas de **Flujos** configuradas para tu cuenta: cada regla puede declarar un `notify_event` con cualquier nombre, estos son solo los que traen los flujos preconstruidos. Los Flujos no se configuran por API (ver sección 9) — tu integración solo necesita suscribirse a estos eventos por webhook, no le corresponde crear ni editar los flujos.

### 7.2 Formato del payload

```json
{
  "event": "lead.interested",
  "message": {
    "id": 152,
    "direction": "inbound",
    "type": "text",
    "content": { "text": "sí, quiero comprarlo" },
    "sent_at": "2026-07-28T15:04:00+00:00",
    "conversation": { "contact_id": "5215512345678", "contact_name": "Ana" }
  }
}
```

### 7.3 Verificar la firma

Cada entrega incluye el header `X-Metabridge-Signature: sha256=<hex>`, un HMAC-SHA256 del cuerpo crudo (JSON serializado tal cual se envía) usando tu `secret`.

```python
import hmac, hashlib

def verify(raw_body: bytes, signature_header: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)
```

### 7.4 Reintentos

Los eventos se envían en segundo plano desde una cola: Metabridge no espera a tu sistema para seguir trabajando, y si el servidor se reinicia, las entregas que quedaron pendientes se vuelven a encolar al arrancar. Cada evento se intenta entregar hasta **3 veces** (configurable con `WEBHOOK_MAX_ATTEMPTS`), con timeout de 10s por intento y espera creciente entre intentos (2s, 4s...). Se reintenta cuando tu endpoint no responde, responde `5xx` o responde `429`. Otros `4xx` no se reintentan, porque indican que tu sistema rechazó el payload. Si después de todos los intentos no hay un `2xx`, la entrega queda marcada como `failed` con el número de intentos. Desde el panel (**Webhooks**) puedes ver las entregas fallidas recientes de cada webhook y reenviarlas con el botón **Reenviar**, por ejemplo después de que tu sistema estuvo caído un rato.

Como un evento puede llegar más de una vez (por ejemplo, si tu endpoint lo procesó pero tardó más de 10s en responder), usa `message.id` para descartar duplicados.

---

## 9. Webhook entrante de Meta (referencia)

`GET /api/webhook/meta` y `POST /api/webhook/meta` son las rutas que configuras en el panel de Meta for Developers para que tu app reciba los mensajes de WhatsApp/Messenger/Instagram. No las llamas tú directamente; se documentan aquí solo como referencia de arquitectura.

---

## 10. Flujos

Los Flujos (respuestas automáticas por reglas/palabras clave, con estados encadenables, que disparan eventos como `lead.interested` o `sale.completed`) **no se crean ni se editan por API**. Se configuran entrando con tu usuario al panel web de Metabridge (**Flujos**), no desde tu backend.

En otras palabras: la configuración de reglas es una tarea manual, puntual, que hace una persona desde el navegador; la integración por API es para lo operativo y de alto volumen (enviar mensajes, recibir eventos). Tu sistema no necesita —ni puede— tocar los Flujos por API; solo necesita registrar un webhook (sección 8) para reaccionar cuando una regla ya configurada se dispare.

Hay dos plantillas de flujo listas para usar y editar desde el panel: "Ventas de producto" y "Agendar citas".

---

## 11. Códigos de error comunes

Los errores no usan un sobre propio: son la respuesta estándar de FastAPI, `{"detail": "..."}` (o, en errores de validación de esquema, `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}`).

| Código | Motivo |
|---|---|
| 401 | Falta o es inválida la `X-API-Key`. |
| 404 | El recurso no existe o no pertenece a tu cuenta. |
| 429 | Superaste el límite de peticiones por minuto. Espera los segundos que indica `Retry-After`. |
| 422 | Datos inválidos (plataforma no soportada, variables faltantes, ambigüedad de cuenta, etc.) — revisa `detail` en la respuesta. |
| 500 | Error inesperado del servidor o de la plataforma (WhatsApp/Messenger/Instagram) al procesar la solicitud. |

## 12. Ejemplo end-to-end (curl)

```bash
# 1. Listar plantillas
curl -s "$APP_URL/api/v1/templates" -H "X-API-Key: $API_KEY"

# 2. Enviar una plantilla por WhatsApp
curl -s -X POST "$APP_URL/api/v1/templates/send" \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"platform":"whatsapp","to":"5215512345678","template_id":4,"variables":{"numero_pedido":"10293"}}'

# 3. Registrar un webhook para recibir notificaciones
curl -s -X POST "$APP_URL/api/v1/webhooks" \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"url":"https://tu-sistema.com/hooks/metabridge","events":["message.received","lead.interested","sale.completed"]}'
```
