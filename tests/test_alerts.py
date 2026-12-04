import queue
import unittest
from unittest import mock

from app import tasks
from app.services import alerts
from tests.helpers import seed_message, sqlite_session_factory


class DeteccionTest(unittest.TestCase):
    def test_errores_de_credenciales(self):
        self.assertTrue(alerts.is_auth_error({"error": {"code": 190, "message": "Error validating access token"}}))
        self.assertTrue(alerts.is_auth_error({"error": {"type": "OAuthException", "message": "x"}}))
        self.assertTrue(alerts.is_auth_error({"error": {"message": "Unauthorized"}}))
        self.assertTrue(alerts.is_auth_error({"error": {"message": "(535, b'5.7.8 Username and Password not accepted')"}}))

    def test_otros_errores_no_cuentan(self):
        self.assertFalse(alerts.is_auth_error({"messages": [{"id": "x"}]}))
        self.assertFalse(alerts.is_auth_error({"error": {"code": 131026, "message": "Message undeliverable"}}))
        self.assertFalse(alerts.is_auth_error({"error": {"message": "Bad Request: chat not found"}}))
        self.assertFalse(alerts.is_auth_error({}))


class AvisosTest(unittest.TestCase):
    def setUp(self):
        alerts._last_sent.clear()
        p = mock.patch.object(alerts, "_send_async")
        self.send = p.start()
        self.addCleanup(p.stop)

    def cuenta(self, id_=1):
        owner = mock.Mock(email="dueno@example.com")
        owner.name = "Ana"
        return mock.Mock(id=id_, platform="whatsapp", name="Ventas", platform_account_id="waba", user=owner)

    def test_cuenta_con_token_vencido_avisa_una_vez_por_hora(self):
        error = {"error": {"code": 190, "message": "token expired"}}
        self.assertTrue(alerts.check_send_result(self.cuenta(), error))
        self.assertFalse(alerts.check_send_result(self.cuenta(), error))  # dentro del enfriamiento
        self.assertTrue(alerts.check_send_result(self.cuenta(id_=2), error))  # otra cuenta sí
        self.assertEqual(self.send.call_count, 2)
        to, subject, text = self.send.call_args_list[0].args
        self.assertEqual(to, "dueno@example.com")
        self.assertIn("WhatsApp", subject)
        self.assertIn("/accounts", text)

    def test_envio_exitoso_no_avisa(self):
        self.assertFalse(alerts.check_send_result(self.cuenta(), {"messages": [{"id": "x"}]}))
        self.send.assert_not_called()

    def test_webhook_que_falla_tras_los_reintentos_avisa(self):
        Session = sqlite_session_factory()
        db = Session()
        self.addCleanup(db.close)
        with mock.patch.object(tasks, "_queue", queue.Queue()) as q:
            user, webhook, message = seed_message(db)
            tasks.deliver_webhooks(message.id, user.id, db, "message.received")
            caido = lambda *a, **k: {"success": False, "attempts": 3, "status_code": 503, "body": "down"}
            tasks.process_delivery(q.get_nowait(), Session, post_func=caido)
        self.send.assert_called_once()
        to, subject, text = self.send.call_args.args
        self.assertEqual(to, "ana@example.com")
        self.assertIn("no está respondiendo", subject)
        self.assertIn("503", text)

    def test_el_reenvio_manual_no_avisa(self):
        Session = sqlite_session_factory()
        db = Session()
        self.addCleanup(db.close)
        user, webhook, message = seed_message(db)
        delivery = mock.Mock(attempt=3, status="failed")
        tasks.send_delivery(webhook, message, "message.received", delivery, db,
                            post_func=lambda *a, **k: {"success": False, "attempts": 3, "status_code": 500, "body": ""})
        self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
