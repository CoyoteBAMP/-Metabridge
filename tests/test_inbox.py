"""Bandeja de entrada: búsqueda, filtros, no leídos, estados y notas internas."""
import re
import unittest
from datetime import datetime, timedelta
from unittest import mock

from fastapi.testclient import TestClient
from passlib.context import CryptContext

from app.database import get_db
from app.main import app
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.conversation_note import ConversationNote
from app.models.message import Message
from app.models.user import User
from app.routers import auth
from app.services import ingest, inbox_query
from tests.helpers import sqlite_session_factory

pwd = CryptContext(schemes=["bcrypt"])


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()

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

        db = self.Session()
        user = User(name="Ana", email="ana@example.com", password=pwd.hash("clave-123"), api_key="k",
                    email_verified_at=datetime.utcnow())
        db.add(user); db.flush()
        wa = ConnectedAccount(user_id=user.id, platform="whatsapp", phone_number_id="P1", access_token="t", active=True)
        tg = ConnectedAccount(user_id=user.id, platform="telegram", platform_account_id="bot", access_token="t", active=True)
        db.add_all([wa, tg]); db.flush()
        now = datetime.utcnow()

        def conv(account, contact_id, name, texts, read_at=None, status="open", minutes_ago=0):
            c = Conversation(connected_account_id=account.id, contact_id=contact_id, contact_name=name,
                             status=status, last_read_at=read_at, last_message_at=now - timedelta(minutes=minutes_ago))
            db.add(c); db.flush()
            for i, t in enumerate(texts):
                db.add(Message(conversation_id=c.id, platform_message_id=f"{contact_id}-{i}", direction="inbound",
                               type="text", content={"text": t}, sent_at=now - timedelta(minutes=minutes_ago + len(texts) - i)))
            return c

        self.luis = conv(wa, "5215511111111", "Luis Pérez", ["Hola", "¿Cuánto cuesta la casa de Coyoacan?"], minutes_ago=1)
        self.marta = conv(wa, "5215522222222", "Marta", ["Gracias"], read_at=now, minutes_ago=5)
        self.pedro = conv(tg, "777", "Pedro", ["quiero agendar visita"], status="pending", minutes_ago=10)
        self.vieja = conv(wa, "5215533333333", "Cerrada SA", ["ok"], read_at=now, status="closed", minutes_ago=60)
        db.commit()
        self.ids = {n: c.id for n, c in [("luis", self.luis), ("marta", self.marta), ("pedro", self.pedro), ("vieja", self.vieja)]}
        self.user_id = user.id
        self.wa_id = wa.id
        db.close()

        self.client = TestClient(app, base_url="https://testserver")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.client.get("/login").text).group(1)
        self.client.post("/login", data={"email": "ana@example.com", "password": "clave-123", "csrf_token": csrf})
        self.csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.client.get("/dashboard").text).group(1)

    def listed(self, **params):
        html = self.client.get("/inbox", params=params).text
        return [int(x) for x in re.findall(r'data-conv="(\d+)"', html)]

    def test_por_defecto_muestra_activas_sin_las_cerradas(self):
        self.assertEqual(self.listed(), [self.ids["luis"], self.ids["marta"], self.ids["pedro"]])

    def test_filtros_por_estado(self):
        self.assertEqual(self.listed(status="pending"), [self.ids["pedro"]])
        self.assertEqual(self.listed(status="closed"), [self.ids["vieja"]])
        self.assertEqual(len(self.listed(status="all")), 4)

    def test_busqueda_por_nombre_telefono_y_texto(self):
        self.assertEqual(self.listed(q="marta"), [self.ids["marta"]])
        self.assertEqual(self.listed(q="22222"), [self.ids["marta"]])
        self.assertEqual(self.listed(q="coyoacan"), [self.ids["luis"]])

    def test_filtro_por_plataforma(self):
        self.assertEqual(self.listed(platform="telegram"), [self.ids["pedro"]])

    def test_no_leidos(self):
        db = self.Session()
        counts = inbox_query.unread_counts(db, list(self.ids.values()))
        db.close()
        self.assertEqual(counts.get(self.ids["luis"]), 2)
        self.assertNotIn(self.ids["marta"], counts)
        self.assertEqual(self.listed(unread=1), [self.ids["luis"], self.ids["pedro"]])
        self.assertIn("3 sin leer", self.client.get("/inbox").text)

    def test_abrir_la_conversacion_la_marca_como_leida(self):
        self.client.get(f"/inbox/{self.ids['luis']}")
        self.assertEqual(self.listed(unread=1), [self.ids["pedro"]])

    def test_cambiar_estado(self):
        self.client.post(f"/inbox/{self.ids['luis']}/status", data={"status": "closed", "csrf_token": self.csrf})
        self.assertNotIn(self.ids["luis"], self.listed())
        self.assertIn(self.ids["luis"], self.listed(status="closed"))

    def test_estado_invalido_se_ignora(self):
        self.client.post(f"/inbox/{self.ids['luis']}/status", data={"status": "borrada", "csrf_token": self.csrf})
        db = self.Session()
        self.assertEqual(db.get(Conversation, self.ids["luis"]).status, "open")
        db.close()

    def test_si_el_cliente_vuelve_a_escribir_se_reabre(self):
        db = self.Session()
        account = db.get(ConnectedAccount, self.wa_id)
        with mock.patch.object(ingest, "realtime"), mock.patch.object(ingest, "record_event"):
            ingest.ingest_message({
                "platform": "whatsapp", "platform_msg_id": "nuevo-1", "from": "5215533333333", "direction": "inbound",
                "type": "text", "content": {"text": "Hola de nuevo"}, "contact_name": None, "timestamp": "1795452134",
            }, account, db)
        self.assertEqual(db.get(Conversation, self.ids["vieja"]).status, "open")
        db.close()

    def test_notas_internas(self):
        conv = self.ids["luis"]
        self.client.post(f"/inbox/{conv}/notes", data={"body": "Quiere visitar el sábado", "csrf_token": self.csrf})
        html = self.client.get(f"/inbox/{conv}").text
        self.assertIn("Quiere visitar el sábado", html)
        self.assertIn("Notas <span class=\"tabular-nums\">(1)</span>", html)

        db = self.Session()
        note_id = db.query(ConversationNote).one().id
        db.close()
        self.client.post(f"/inbox/{conv}/notes/{note_id}/delete", data={"csrf_token": self.csrf})
        self.assertNotIn("Quiere visitar el sábado", self.client.get(f"/inbox/{conv}").text)

    def test_nota_vacia_no_se_guarda(self):
        self.client.post(f"/inbox/{self.ids['luis']}/notes", data={"body": "   ", "csrf_token": self.csrf})
        db = self.Session()
        self.assertEqual(db.query(ConversationNote).count(), 0)
        db.close()


if __name__ == "__main__":
    unittest.main()
