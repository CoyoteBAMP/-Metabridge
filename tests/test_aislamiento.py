"""Un cliente (B) no puede ver ni tocar nada de otro cliente (A).

Se siembran dos clientes completos en SQLite. Para cada ruta que recibe un id, B
intenta usar los ids de A, por el panel y por la API. Después de cada intento se
compara la base completa con una copia previa: si algo cambió, o si en la respuesta
aparece un dato de A, la prueba falla.
"""
import re
import unittest
from datetime import datetime
from unittest import mock

from fastapi.testclient import TestClient
from passlib.context import CryptContext
from sqlalchemy import inspect, text

from app.database import get_db
from app.main import app
from app.models.connected_account import ConnectedAccount
from app.models.contact import Contact
from app.models.conversation import Conversation
from app.models.developer_webhook import DeveloperWebhook
from app.models.flow import Flow, FlowRule
from app.models.message import Message
from app.models.message_template import MessageTemplate
from app.models.user import User
from app.models.webhook_delivery import WebhookDelivery
from app.routers import auth
from app.routers.api import messages as api_messages, templates as api_templates
from app.routers.web import inbox as web_inbox
from tests.helpers import sqlite_session_factory

pwd = CryptContext(schemes=["bcrypt"])
SECRETO_A = "DATO-PRIVADO-DE-A"

# Campos de formulario genéricos: cada ruta toma los que necesita y FastAPI ignora el resto.
FORM = {
    "name": "cambiado por B", "body": "cambiado por B", "url": "https://b.example/hook",
    "text": "hola desde B", "access_token": "token-de-b", "platform_account_id": "x", "phone_number_id": "x",
    "match_type": "any", "match_value": "", "action_type": "send_text", "action_value": "x", "state": "start",
    "priority": "0", "category": "general", "platforms": "whatsapp", "email": "b@example.com", "phone": "1",
    "tags": "b", "pipeline_stage": "nuevo", "notes": "b", "description": "b", "events[]": "message.received",
}


def fake_send(*args, **kwargs):
    return {"messages": [{"id": "wamid.B"}]}


class AislamientoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.Session = sqlite_session_factory()
        db = cls.Session()
        cls.ids = {}
        for who in ("A", "B"):
            u = User(name=f"Cliente {who}", email=f"{who.lower()}@example.com",
                     password=pwd.hash("clave-123"), api_key=f"mb_live_{who}", email_verified_at=datetime.utcnow())
            db.add(u); db.flush()
            acc = ConnectedAccount(user_id=u.id, platform="whatsapp", platform_account_id=f"waba{who}",
                                   phone_number_id=f"phone{who}", access_token=f"token-{who}", active=True,
                                   name=f"{SECRETO_A} cuenta" if who == "A" else "Cuenta B")
            db.add(acc); db.flush()
            contact = Contact(user_id=u.id, name=f"{SECRETO_A} contacto" if who == "A" else "Contacto B", phone=f"52155{who}")
            db.add(contact); db.flush()
            conv = Conversation(connected_account_id=acc.id, contact_id=f"52155{who}", crm_contact_id=contact.id,
                                contact_name=f"{SECRETO_A} conv" if who == "A" else "Conv B")
            db.add(conv); db.flush()
            msg = Message(conversation_id=conv.id, platform_message_id=f"wamid.{who}", direction="inbound", type="text",
                          content={"text": f"{SECRETO_A} mensaje" if who == "A" else "mensaje B"}, sent_at=datetime.utcnow())
            db.add(msg); db.flush()
            tpl = MessageTemplate(user_id=u.id, name=f"{SECRETO_A} plantilla" if who == "A" else "Plantilla B",
                                  body="Hola", category="general", platforms="whatsapp")
            db.add(tpl); db.flush()
            flow = Flow(user_id=u.id, name=f"{SECRETO_A} flujo" if who == "A" else "Flujo B", is_active=True)
            db.add(flow); db.flush()
            rule = FlowRule(flow_id=flow.id, match_type="any", action_type="send_text", action_value="x")
            db.add(rule); db.flush()
            hook = DeveloperWebhook(user_id=u.id, url=f"https://{who.lower()}.example/{SECRETO_A if who == 'A' else 'b'}",
                                    secret=f"whsec_{who}", active=True)
            db.add(hook); db.flush()
            delivery = WebhookDelivery(developer_webhook_id=hook.id, message_id=msg.id, event="message.received",
                                       attempt=3, status="failed")
            db.add(delivery); db.flush()
            cls.ids[who] = dict(user=u.id, account=acc.id, contact=contact.id, conv=conv.id, message=msg.id,
                                template=tpl.id, flow=flow.id, rule=rule.id, webhook=hook.id, delivery=delivery.id)
        db.commit()
        db.close()

    def setUp(self):
        def override():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()
        app.dependency_overrides[get_db] = override
        self.addCleanup(app.dependency_overrides.clear)
        for limiter in (auth.login_limiter_email, auth.login_limiter_ip):
            limiter._hits.clear()
        for p in [
            mock.patch.dict(api_templates.SEND_FUNCS, {"whatsapp": fake_send}),
            mock.patch.object(api_messages.whatsapp, "send_text", fake_send),
            mock.patch.object(web_inbox, "deliver_webhooks", lambda *a, **k: None),
            mock.patch("app.tasks._queue"),
        ]:
            p.start()
            self.addCleanup(p.stop)

        self.web = TestClient(app, base_url="https://testserver")
        csrf = self._csrf("/login")
        r = self.web.post("/login", data={"email": "b@example.com", "password": "clave-123", "csrf_token": csrf},
                          follow_redirects=False)
        assert r.headers.get("location") == "/dashboard", r.status_code
        self.csrf = self._csrf("/dashboard")
        self.api = TestClient(app, base_url="https://testserver", headers={"X-API-Key": "mb_live_B"})
        self.A = self.ids["A"]

    def _csrf(self, path):
        return re.search(r'name="csrf_token" value="([^"]+)"', self.web.get(path).text).group(1)

    def snapshot(self):
        db = self.Session()
        try:
            tables = inspect(db.get_bind()).get_table_names()
            return {t: sorted(map(tuple, db.execute(text(f"select * from {t}")).fetchall()), key=repr) for t in tables}
        finally:
            db.close()

    def assert_sin_efecto(self, nombre, hacer):
        antes = self.snapshot()
        r = hacer()
        despues = self.snapshot()
        cambios = [t for t in antes if antes[t] != despues[t]]
        self.assertEqual(cambios, [], f"{nombre}: B modificó datos ({cambios}), respuesta {r.status_code}")
        self.assertNotIn(SECRETO_A, r.text, f"{nombre}: B vio datos de A (respuesta {r.status_code})")
        self.assertNotIn(f"token-A", r.text, f"{nombre}: B vio el token de A")
        return r

    # ------------------------------------------------------------------ panel
    def test_panel_paginas_de_detalle(self):
        A = self.A
        for path in [f"/inbox/{A['conv']}", f"/contacts/{A['contact']}", f"/flows/{A['flow']}", f"/inbox/media/{A['message']}"]:
            with self.subTest(path=path):
                self.assert_sin_efecto(path, lambda: self.web.get(path, follow_redirects=True))

    def test_panel_listados_no_muestran_datos_de_a(self):
        for path in ["/dashboard", "/inbox", "/contacts", "/templates", "/flows", "/accounts", "/webhooks", "/monitor"]:
            with self.subTest(path=path):
                r = self.assert_sin_efecto(path, lambda: self.web.get(path))
                self.assertEqual(r.status_code, 200)

    def test_panel_acciones_sobre_recursos_de_a(self):
        A = self.A
        rutas = [
            f"/inbox/{A['conv']}/send",
            f"/accounts/{A['account']}/update", f"/accounts/{A['account']}/toggle", f"/accounts/{A['account']}/delete",
            f"/contacts/{A['contact']}/update", f"/contacts/{A['contact']}/delete",
            f"/flows/{A['flow']}/update", f"/flows/{A['flow']}/toggle", f"/flows/{A['flow']}/delete",
            f"/flows/{A['flow']}/rules", f"/flows/{A['flow']}/rules/{A['rule']}/delete",
            f"/flows/{self.ids['B']['flow']}/rules/{A['rule']}/delete",  # regla de A colgada de un flujo de B
            f"/templates/{A['template']}/update", f"/templates/{A['template']}/delete",
            f"/webhooks/{A['webhook']}/toggle", f"/webhooks/{A['webhook']}/delete",
            f"/webhooks/deliveries/{A['delivery']}/retry",
        ]
        for path in rutas:
            with self.subTest(path=path):
                self.assert_sin_efecto(path, lambda: self.web.post(path, data={**FORM, "csrf_token": self.csrf},
                                                                   follow_redirects=False))

    def test_control_la_prueba_si_detecta_cambios(self):
        """Si B hace lo mismo sobre SUS datos, sí debe cambiar algo; si no, la prueba no estaría midiendo nada."""
        B = self.ids["B"]
        for path in [f"/webhooks/{B['webhook']}/toggle", f"/flows/{B['flow']}/toggle", f"/accounts/{B['account']}/toggle"]:
            with self.subTest(path=path):
                antes = self.snapshot()
                self.web.post(path, data={"csrf_token": self.csrf}, follow_redirects=False)
                self.assertNotEqual(antes, self.snapshot(), f"{path} no cambió nada: la comparación no sirve")
                self.web.post(path, data={"csrf_token": self.csrf}, follow_redirects=False)  # deja todo como estaba
        r = self.api.get(f"/api/v1/contacts/{B['contact']}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Contacto B", r.text)

    # -------------------------------------------------------------------- API
    def test_api_lectura(self):
        A = self.A
        for path in [f"/api/v1/accounts/{A['account']}", f"/api/v1/contacts/{A['contact']}",
                     f"/api/v1/conversations/{A['conv']}/messages", f"/api/v1/webhooks/{A['webhook']}"]:
            with self.subTest(path=path):
                r = self.assert_sin_efecto(path, lambda: self.api.get(path))
                self.assertEqual(r.status_code, 404)
        for path in ["/api/v1/accounts", "/api/v1/contacts", "/api/v1/conversations", "/api/v1/templates", "/api/v1/webhooks"]:
            with self.subTest(path=path):
                self.assert_sin_efecto(path, lambda: self.api.get(path))

    def test_api_escritura(self):
        A = self.A
        casos = [
            ("PUT", f"/api/v1/accounts/{A['account']}", {"name": "B"}),
            ("DELETE", f"/api/v1/accounts/{A['account']}", None),
            ("PATCH", f"/api/v1/contacts/{A['contact']}", {"name": "B"}),
            ("PUT", f"/api/v1/webhooks/{A['webhook']}", {"url": "https://b.example"}),
            ("DELETE", f"/api/v1/webhooks/{A['webhook']}", None),
            ("POST", "/api/v1/messages/send", {"account_id": A["account"], "to": "1", "type": "text", "content": {"text": "x"}}),
            ("POST", "/api/v1/templates/send", {"platform": "whatsapp", "to": "1", "template_id": A["template"]}),
            ("POST", "/api/v1/templates/send", {"platform": "whatsapp", "to": "1", "template_id": self.ids["B"]["template"],
                                                "account_id": A["account"]}),
        ]
        for method, path, body in casos:
            with self.subTest(method=method, path=path, body=body):
                r = self.assert_sin_efecto(f"{method} {path}", lambda: self.api.request(method, path, json=body))
                self.assertIn(r.status_code, (403, 404, 422))


if __name__ == "__main__":
    unittest.main()
