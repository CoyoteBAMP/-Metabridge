# Manual de pruebas — Metabridge

Guía para validar Metabridge simulando clientes de distintos giros de negocio: qué configurar, qué mensajes mandar y qué deberías ver en el panel. Sirve tanto para QA interno como para hacer una demo guiada a un prospecto de un giro específico.

## 1. Prerrequisitos

- [ ] Servidor corriendo con la base de datos migrada: `alembic upgrade head`.
- [ ] Al menos una cuenta conectada activa (**Cuentas**) — para pruebas rápidas sin credenciales reales de Meta, usa **Telegram** (solo necesitas crear un bot con [@BotFather](https://t.me/BotFather) y pegar el token).
- [ ] `ANTHROPIC_API_KEY` configurada en `.env` (pídela en [console.anthropic.com](https://console.anthropic.com)) y servidor reiniciado.
- [ ] IA activada en **Asistente IA** (`/settings/ai`) con un `business_context` de prueba — cada escenario abajo trae uno sugerido.
- [ ] Tu API key de Metabridge (**Configuración → API Key**) si vas a probar la API pública.

## 2. Cómo simular un mensaje entrante sin depender de Meta

La forma más simple de probar flujos + IA sin tener WhatsApp/Instagram reales conectados es usando el bot de Telegram de pruebas: lo agregas en Telegram y le escribes normal — Metabridge lo procesa exactamente igual que a un cliente real. Es la ruta recomendada para todos los escenarios de este manual.

Si necesitas simular un webhook de Meta directamente (sin cuenta real), puedes hacer `POST` a `{APP_URL}/api/webhook/meta` con un payload de WhatsApp de ejemplo — pero requiere que ya exista una `ConnectedAccount` de WhatsApp con el `phone_number_id` que uses en el payload, o el evento se ignora con `account_not_found`.

## 3. Checklist de regresión general

Antes de entrar a los escenarios por giro, confirma lo básico:

- [ ] Enviar un mensaje de texto desde `/inbox` y verlo llegar a la plataforma real.
- [ ] Recibir un mensaje entrante y verlo aparecer en tiempo real en `/inbox`.
- [ ] Al recibir el primer mensaje de un contacto nuevo, se crea automáticamente su ficha en `/contacts`.
- [ ] Enviar una plantilla con variables desde el inbox.
- [ ] Una regla de Flujo con match por keyword responde correctamente.
- [ ] Un mensaje que **no** matchea ninguna regla de Flujo, con IA activada, recibe una respuesta generada por Claude coherente con el `business_context`.
- [ ] Un mensaje que sí matchea una regla **no** dispara la IA (el flujo tiene prioridad — revisa los logs, no debería haber llamada a Anthropic).
- [ ] Editar tags/etapa/notas en la ficha de un contacto y confirmar que persiste tras recargar.
- [ ] Un webhook saliente registrado en `/webhooks` recibe el evento `message.received` con la firma correcta.
- [ ] Desde el inbox, el link "Ver ficha CRM" en el header de una conversación lleva a la ficha correcta.

## 4. Escenarios por giro de negocio

Cada escenario da: un `business_context` sugerido para `/settings/ai`, un flujo con 1-2 reglas para crear en `/flows`, y un guión de mensajes con el resultado esperado.

### 4.1 Retail / E-commerce (ej. tienda de ropa)

**Business context sugerido:**
> Somos una tienda de ropa deportiva online. Envíos a todo el país en 2-4 días hábiles, costo fijo $5.000. Aceptamos cambios dentro de 15 días con etiqueta original. Horario de atención humana: lunes a sábado 9am-7pm.

**Regla de flujo:** keyword `precio,catálogo` → enviar plantilla con el link al catálogo, `notify_event = lead.interested`.

**Guión de prueba:**
1. Cliente escribe *"hola, tienen catálogo?"* → debe responder la plantilla (regla de flujo, no IA).
2. Cliente escribe *"puedo pagar contraentrega?"* → sin regla que matchee, la IA debe responder usando el contexto (puede decir que no tiene esa info y ofrecer derivar).
3. Verificar en `/contacts` que el contacto quedó creado con la conversación vinculada.
4. Verificar en `/monitor` que ambos eventos quedaron registrados sin errores.

### 4.2 Restaurante

**Business context sugerido:**
> Somos un restaurante de comida italiana. Abrimos de martes a domingo, 12pm-11pm. Hacemos reservas para grupos de hasta 10 personas. Tenemos menú vegetariano. No hacemos delivery propio, solo por Rappi/Uber Eats.

**Regla de flujo:** keyword `reserva,reservar` → `send_text` pidiendo fecha/hora/número de personas, `next_state = esperando_datos_reserva`.

**Guión de prueba:**
1. Cliente escribe *"quiero reservar para el sábado"* → dispara la regla, cambia `flow_state` de la conversación.
2. Cliente escribe *"tienen opciones sin gluten?"* → sin regla en ese estado, responde la IA.
3. Confirmar en `/contacts/{id}` que puedes anotar en **Notas** los detalles de la reserva manualmente (uso real de un anfitrión).

### 4.3 Servicios profesionales / clínica

**Business context sugerido:**
> Somos una clínica dental. Atendemos con cita previa, lunes a viernes 8am-6pm. Aceptamos la mayoría de seguros privados (confirmar cada caso). Urgencias fuera de horario: derivar al número de guardia.

**Regla de flujo (Telegram):** keyword `cita,agendar` → `send_template` con instrucciones para agendar, `notify_event = appointment.booked`.

**Guión de prueba:**
1. Escribir *"necesito agendar una cita"* → responde el flujo.
2. Escribir *"cubren mi seguro X?"* → responde la IA (debería admitir que no puede confirmarlo y ofrecer derivar).
3. Marcar el contacto con tag `urgente` y etapa `contacted` desde `/contacts/{id}`, confirmar que aparece al filtrar por esa etiqueta en `/contacts`.

### 4.4 Inmobiliaria

**Business context sugerido:**
> Somos una inmobiliaria. Manejamos arriendo y venta de departamentos en la ciudad. Para agendar una visita necesitamos nombre completo y comuna de interés. No damos precios exactos por chat sin antes calificar al interesado.

**Sin regla de flujo específica** (a propósito): este escenario prueba la IA como calificador de leads de punta a punta.

**Guión de prueba:**
1. Escribir *"vi un depto en instagram, cuánto cuesta?"* → la IA debe pedir más datos en vez de inventar un precio (validar contra el `business_context`).
2. Ir a `/contacts`, mover manualmente el contacto por las etapas `lead → contacted → negotiating` y confirmar que el badge de color cambia.
3. Agregar un campo personalizado (ej. `comuna_interes: Providencia`) y confirmar que persiste.

### 4.5 Educación / cursos

**Business context sugerido:**
> Somos una academia de inglés online. Cursos de 3 meses, clases 2 veces por semana. Matrícula $50.000, mensualidad $80.000. Hay descuento del 20% para grupos de 3+ inscritos juntos.

**Regla de flujo:** keyword `inscrib,matricul` → `send_template` con el link de inscripción, `notify_event = sale.completed` cuando confirme el pago (regla adicional con estado `esperando_pago`).

**Guión de prueba:**
1. Escribir *"cómo me inscribo?"* → responde el flujo con el link.
2. Escribir *"tienen curso de portugués también?"* → sin match, responde la IA (debería decir que no ofrecen ese curso, sin inventarlo).
3. Confirmar que el webhook saliente (si tienes uno registrado) recibió `lead.interested` o el evento que hayas configurado.

## 5. Probar la API pública (`curl`)

Reemplaza `$APP_URL` y `$API_KEY` por los tuyos (ver `docs/API.md` sección 1-2).

```bash
# Ver contactos creados durante las pruebas
curl -s "$APP_URL/api/v1/contacts" -H "X-API-Key: $API_KEY"

# Filtrar por etapa
curl -s "$APP_URL/api/v1/contacts?stage=negotiating" -H "X-API-Key: $API_KEY"

# Actualizar la etapa de un contacto (simula que tu CRM externo lo calificó)
curl -s -X PATCH "$APP_URL/api/v1/contacts/1" \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"pipeline_stage": "won", "tags": ["cliente-activo"]}'
```

## 6. Qué reportar si algo falla

Para cada falla, anota: giro/escenario, mensaje enviado, plataforma, y lo que viste en `/monitor` (el evento debería quedar registrado ahí incluso si algo salió mal — revisa el `detail` del evento antes de asumir que es un bug del código).
