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
from app.models.developer_webhook import DeveloperWebhook
from app.models.message import Message
from app.models.user import User
from app.models.webhook_delivery import WebhookDelivery
from app.routers import auth
from app.services import metrics
from tests.helpers import sqlite_session_factory

pwd = CryptContext(schemes=["bcrypt"])
# "Ahora" fijo: 20 nov 2026, 18:00 UTC = 12:00 en Ciudad de México.
NOW = datetime(2026, 11, 20, 18, 0)


class MetricasTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()
        db = self.Session()
        u = User(name="Ana", email="ana@example.com", password=pwd.hash("clave-123"), api_key="k",
                 email_verified_at=datetime.utcnow())
        db.add(u); db.flush()
        wa = ConnectedAccount(user_id=u.id, platform="whatsapp", phone_number_id="P", access_token="t", active=True)
        tg = ConnectedAccount(user_id=u.id, platform="telegram", platform_account_id="b", access_token="t", active=True)
        db.add_all([wa, tg]); db.flush()
        c1 = Conversation(connected_account_id=wa.id, contact_id="1", last_message_at=NOW, created_at=NOW - timedelta(days=1))
        c2 = Conversation(connected_account_id=tg.id, contact_id="2", last_message_at=NOW, created_at=NOW - timedelta(days=40))
        db.add_all([c1, c2]); db.flush()

        def msg(conv, direction, at, n=[0]):
            n[0] += 1
            db.add(Message(conversation_id=conv.id, platform_message_id=f"m{n[0]}", direction=direction,
                           type="text", content={"text": "x"}, sent_at=at))

        # Conversación 1: el cliente escribe 2 veces, se le responde a los 10 min del primero.
        msg(c1, "inbound", NOW - timedelta(hours=2))
        msg(c1, "inbound", NOW - timedelta(hours=2) + timedelta(minutes=5))
        msg(c1, "outbound", NOW - timedelta(hours=2) + timedelta(minutes=10))
        # Conversación 2: escribe y se le responde a los 30 min.
        msg(c2, "inbound", NOW - timedelta(hours=1))
        msg(c2, "outbound", NOW - timedelta(minutes=30))
        # 19 nov 23:30 en CDMX = 20 nov 05:30 UTC: debe contar el 19, no el 20.
        msg(c2, "inbound", datetime(2026, 11, 20, 5, 30))
        # Fuera del periodo
        msg(c2, "inbound", NOW - timedelta(days=30))

        hook = DeveloperWebhook(user_id=u.id, url="https://x", secret="s", active=True)
        db.add(hook); db.flush()
        db.add(WebhookDelivery(developer_webhook_id=hook.id, message_id=1, status="failed", created_at=NOW - timedelta(hours=1)))
        db.add(WebhookDelivery(developer_webhook_id=hook.id, message_id=1, status="delivered", created_at=NOW - timedelta(hours=1)))
        db.commit()
        self.user_id = u.id
        self.db = db
        self.addCleanup(db.close)

    def test_metricas_del_periodo(self):
        m = metrics.dashboard_metrics(self.db, self.user_id, days=7, now=NOW)
        self.assertEqual(m["received"], 4)
        self.assertEqual(m["sent"], 2)
        self.assertEqual(m["by_platform"], [("telegram", 2), ("whatsapp", 2)] if m["by_platform"][0][0] == "telegram" else [("whatsapp", 2), ("telegram", 2)])
        # Conv. 1: 10 min. Conv. 2: el cliente escribió a las 23:30 (CDMX) y se le respondió al día
        # siguiente a las 11:30 -> esperó 720 min (no 30: el reloj corre desde su PRIMER mensaje sin respuesta).
        self.assertEqual(m["median_response_minutes"], 365.0)
        self.assertEqual(m["responses_measured"], 2)
        self.assertEqual(m["failed_deliveries"], 1)
        self.assertEqual(m["new_conversations"], 1)
        self.assertEqual(len(m["daily"]), 7)

    def test_los_dias_se_cuentan_en_hora_de_mexico(self):
        m = metrics.dashboard_metrics(self.db, self.user_id, days=7, now=NOW)
        por_dia = {str(d["date"]): (d["inbound"], d["outbound"]) for d in m["daily"]}
        self.assertEqual(por_dia["2026-11-19"], (1, 0))
        self.assertEqual(por_dia["2026-11-20"], (3, 2))

    def test_formato_del_tiempo(self):
        self.assertEqual(metrics.format_minutes(None), "—")
        self.assertEqual(metrics.format_minutes(0.4), "< 1 min")
        self.assertEqual(metrics.format_minutes(20), "20 min")
        self.assertEqual(metrics.format_minutes(125), "2 h 5 min")

    def test_el_dashboard_se_renderiza(self):
        def override():
            s = self.Session()
            try:
                yield s
            finally:
                s.close()
        app.dependency_overrides[get_db] = override
        self.addCleanup(app.dependency_overrides.clear)
        for limiter in (auth.login_limiter_email, auth.login_limiter_ip):
            limiter._hits.clear()
        client = TestClient(app, base_url="https://testserver")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text).group(1)
        client.post("/login", data={"email": "ana@example.com", "password": "clave-123", "csrf_token": csrf})
        for days in (7, 14, 30, 99):
            with self.subTest(days=days):
                r = client.get("/dashboard", params={"days": days})
                self.assertEqual(r.status_code, 200)
                self.assertIn("Mensajes por día", r.text)


if __name__ == "__main__":
    unittest.main()
