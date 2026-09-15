from sqlalchemy.orm import Session

from app.models.flow import Flow, FlowRule
from app.models.message_template import MessageTemplate

PRESETS = {
    "ventas": {
        "name": "Ventas de producto",
        "description": "Detecta interés, comparte precio/promoción y avisa cuando hay un lead o una venta cerrada.",
        "templates": {
            "precio": {
                "name": "Precio y promoción",
                "category": "pedido",
                "body": "Nuestro precio actual es {precio}. {promocion}",
            },
        },
        "rules": [
            {
                "state": "start", "priority": 0, "match_type": "keyword",
                "match_value": "precio,costo,cuanto cuesta,cuánto cuesta,promo,promoción,descuento",
                "action_type": "send_template", "template_key": "precio",
                "next_state": "cotizado",
            },
            {
                "state": "start", "priority": 1, "match_type": "keyword",
                "match_value": "comprar,quiero comprarlo,lo quiero,dale,sí quiero,si quiero",
                "action_type": "send_text",
                "action_value": "¡Genial! Cuéntanos cuántas unidades quieres y coordinamos el pago y el envío.",
                "notify_event": "lead.interested", "next_state": "cerrando",
            },
            {
                "state": "start", "priority": 99, "match_type": "any",
                "action_type": "send_text",
                "action_value": "¡Hola! Cuéntame, ¿qué producto te interesa?",
            },
            {
                "state": "cotizado", "priority": 0, "match_type": "keyword",
                "match_value": "comprar,confirmo,sí,si,acepto,dale",
                "action_type": "send_text",
                "action_value": "¡Genial! En breve un asesor te contacta para coordinar el pago y el envío.",
                "notify_event": "sale.completed", "next_state": "vendido",
            },
            {
                "state": "cerrando", "priority": 0, "match_type": "any",
                "action_type": "send_text",
                "action_value": "Perfecto, en breve un asesor te contacta para cerrar los detalles.",
                "notify_event": "sale.completed", "next_state": "vendido",
            },
        ],
    },
    "citas": {
        "name": "Agendar citas",
        "description": "Detecta cuándo alguien quiere agendar, pide día/hora y confirma la cita.",
        "templates": {},
        "rules": [
            {
                "state": "start", "priority": 0, "match_type": "keyword",
                "match_value": "cita,agendar,horario,disponibilidad,turno",
                "action_type": "send_text",
                "action_value": "Claro, ¿qué día y horario te queda mejor?",
                "notify_event": "lead.interested", "next_state": "agendando",
            },
            {
                "state": "start", "priority": 1, "match_type": "regex", "match_value": r"\?",
                "action_type": "send_text",
                "action_value": "Un asesor te responderá en breve.",
                "notify_event": "question.received",
            },
            {
                "state": "start", "priority": 99, "match_type": "any",
                "action_type": "send_text",
                "action_value": "¡Hola! Puedo darte información o agendar una cita, ¿qué necesitas?",
            },
            {
                "state": "agendando", "priority": 0, "match_type": "keyword",
                "match_value": "confirmo,sí,si,dale,listo,ok",
                "action_type": "send_text",
                "action_value": "¡Listo! Tu cita quedó agendada, en breve te confirmamos por este medio.",
                "notify_event": "appointment.booked", "next_state": "agendado",
            },
            {
                "state": "agendando", "priority": 99, "match_type": "any",
                "action_type": "send_text",
                "action_value": "Perfecto, anoto esa fecha y te confirmo en breve.",
            },
        ],
    },
}


def apply_preset(key: str, user_id: int, db: Session) -> Flow:
    preset = PRESETS.get(key)
    if not preset:
        raise ValueError(f"Preset desconocido: {key}")

    flow = Flow(user_id=user_id, name=preset["name"], description=preset["description"], is_active=True)
    db.add(flow)
    db.flush()

    template_ids = {}
    for tkey, tdata in preset.get("templates", {}).items():
        tpl = MessageTemplate(
            user_id=user_id, name=tdata["name"], body=tdata["body"],
            category=tdata.get("category", "general"),
        )
        db.add(tpl)
        db.flush()
        template_ids[tkey] = tpl.id

    for rdata in preset["rules"]:
        action_value = rdata.get("action_value")
        if rdata["action_type"] == "send_template":
            action_value = str(template_ids[rdata["template_key"]])

        db.add(FlowRule(
            flow_id=flow.id,
            priority=rdata.get("priority", 0),
            state=rdata["state"],
            match_type=rdata["match_type"],
            match_value=rdata.get("match_value"),
            action_type=rdata["action_type"],
            action_value=action_value,
            notify_event=rdata.get("notify_event"),
            next_state=rdata.get("next_state"),
        ))

    db.commit()
    db.refresh(flow)
    return flow
