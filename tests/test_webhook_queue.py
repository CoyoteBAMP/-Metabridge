import queue
import unittest
from unittest import mock

from app import tasks
from app.models.webhook_delivery import WebhookDelivery
from tests.helpers import seed_message, sqlite_session_factory


def ok_post(*args, **kwargs):
    return {"success": True, "attempts": 1, "status_code": 200, "body": "ok"}


def caido_post(*args, **kwargs):
    return {"success": False, "attempts": 3, "status_code": 503, "body": "Service Unavailable"}


class ColaDeWebhooksTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()
        self.db = self.Session()
        # Cola aislada para que las pruebas no se mezclen con la del proceso.
        patcher = mock.patch.object(tasks, "_queue", queue.Queue())
        self.queue = patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.db.close)

    def entregas(self):
        self.db.expire_all()
        return self.db.query(WebhookDelivery).all()

    def test_deliver_webhooks_no_envia_solo_encola(self):
        user, webhook, message = seed_message(self.db)
        with mock.patch.object(tasks, "post_with_retries") as post:
            tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        post.assert_not_called()

        [d] = self.entregas()
        self.assertEqual(d.status, "pending")
        self.assertEqual(d.event, "message.received")
        self.assertEqual(self.queue.get_nowait(), d.id)

    def test_respeta_los_eventos_suscritos(self):
        user, webhook, message = seed_message(self.db, events=["lead.created"])
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        self.assertEqual(self.entregas(), [])
        self.assertTrue(self.queue.empty())

    def test_el_worker_entrega_el_evento(self):
        user, webhook, message = seed_message(self.db)
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        delivery_id = self.queue.get_nowait()

        self.assertEqual(tasks.process_delivery(delivery_id, self.Session, post_func=ok_post), "delivered")
        [d] = self.entregas()
        self.assertEqual(d.status, "delivered")
        self.assertEqual(d.attempt, 1)
        self.assertIsNotNone(d.delivered_at)

    def test_si_tuin_esta_caido_queda_fallida(self):
        user, webhook, message = seed_message(self.db)
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        delivery_id = self.queue.get_nowait()

        self.assertEqual(tasks.process_delivery(delivery_id, self.Session, post_func=caido_post), "failed")
        [d] = self.entregas()
        self.assertEqual((d.status, d.attempt, d.response_status), ("failed", 3, 503))

    def test_no_procesa_dos_veces(self):
        user, webhook, message = seed_message(self.db)
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        delivery_id = self.queue.get_nowait()
        tasks.process_delivery(delivery_id, self.Session, post_func=ok_post)

        post = mock.Mock(side_effect=ok_post)
        self.assertIsNone(tasks.process_delivery(delivery_id, self.Session, post_func=post))
        post.assert_not_called()

    def test_webhook_desactivado_antes_de_enviar(self):
        user, webhook, message = seed_message(self.db)
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        webhook.active = False
        self.db.commit()

        post = mock.Mock(side_effect=ok_post)
        self.assertEqual(tasks.process_delivery(self.queue.get_nowait(), self.Session, post_func=post), "failed")
        post.assert_not_called()

    def test_al_arrancar_reencola_las_pendientes(self):
        user, webhook, message = seed_message(self.db)
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        self.queue.get_nowait()  # simula que el proceso se reinició antes de enviarla

        self.assertEqual(tasks._requeue_pending(self.Session), 1)
        self.assertEqual(self.queue.qsize(), 1)


if __name__ == "__main__":
    unittest.main()
