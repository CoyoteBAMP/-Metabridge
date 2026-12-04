import hashlib
import hmac
import json
import unittest
from unittest import mock

from app import tasks


def resultado(success, attempts=1, status=200):
    return {"success": success, "attempts": attempts, "status_code": status, "body": "ok" if success else "error"}


class SendDeliveryTest(unittest.TestCase):
    def setUp(self):
        self.webhook = mock.Mock(url="https://tuin.example/webhook", secret="whsec_prueba")
        self.message = mock.Mock(
            id=10, direction="inbound", type="text", content={"text": "hola"}, sent_at=None,
            conversation=mock.Mock(contact_id="573001234567", contact_name="Ana"),
        )
        self.db = mock.MagicMock()

    def test_firma_el_payload_con_el_secreto(self):
        post = mock.Mock(return_value=resultado(True))
        delivery = mock.Mock(attempt=0)
        tasks.send_delivery(self.webhook, self.message, "message.received", delivery, self.db, post_func=post)

        url, payload_json, headers = post.call_args.args
        esperado = hmac.new(b"whsec_prueba", payload_json.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(headers["X-Metabridge-Signature"], f"sha256={esperado}")
        self.assertEqual(json.loads(payload_json)["event"], "message.received")
        self.assertEqual(delivery.status, "delivered")

    def test_reenvio_suma_los_intentos(self):
        post = mock.Mock(return_value=resultado(False, attempts=3, status=503))
        delivery = mock.Mock(attempt=3)
        ok = tasks.send_delivery(self.webhook, self.message, "message.received", delivery, self.db, post_func=post)
        self.assertFalse(ok)
        self.assertEqual(delivery.attempt, 6)
        self.assertEqual(delivery.status, "failed")


class RedeliverTest(unittest.TestCase):
    def db_con(self, delivery):
        db = mock.MagicMock()
        db.query.return_value.join.return_value.filter.return_value.first.return_value = delivery
        return db

    def entrega(self, **kwargs):
        datos = dict(status="failed", event="lead.created", attempt=3,
                     message=mock.Mock(direction="inbound"), webhook=mock.Mock())
        datos.update(kwargs)
        return mock.Mock(**datos)

    @mock.patch.object(tasks, "send_delivery", return_value=True)
    def test_reenvia_con_el_evento_original(self, send):
        d = self.entrega()
        self.assertEqual(tasks.redeliver(1, 7, self.db_con(d)), "delivered")
        self.assertEqual(send.call_args.args[2], "lead.created")

    @mock.patch.object(tasks, "send_delivery", return_value=False)
    def test_entrega_vieja_sin_evento_lo_deduce(self, send):
        d = self.entrega(event=None, message=mock.Mock(direction="outbound"))
        self.assertEqual(tasks.redeliver(1, 7, self.db_con(d)), "failed")
        self.assertEqual(send.call_args.args[2], "message.sent")

    @mock.patch.object(tasks, "send_delivery")
    def test_no_reenvia_las_que_ya_se_entregaron(self, send):
        self.assertEqual(tasks.redeliver(1, 7, self.db_con(self.entrega(status="delivered"))), "not_found")
        send.assert_not_called()

    @mock.patch.object(tasks, "send_delivery")
    def test_no_reenvia_entregas_de_otro_usuario(self, send):
        # La consulta filtra por user_id; si no encuentra nada, no se reenvía.
        self.assertEqual(tasks.redeliver(1, 7, self.db_con(None)), "not_found")
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
