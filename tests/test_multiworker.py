"""Estado compartido entre procesos: candado de entregas, límites en la base y turnos."""
import queue
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

from app import shared_lock, tasks
from app.models.webhook_delivery import WebhookDelivery
from app.security import DbRateLimiter
from tests.helpers import seed_message, sqlite_session_factory


class CandadoDeEntregasTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()
        self.db = self.Session()
        self.addCleanup(self.db.close)
        p = mock.patch.object(tasks, "_queue", queue.Queue())
        self.queue = p.start()
        self.addCleanup(p.stop)
        user, webhook, message = seed_message(self.db)
        tasks.deliver_webhooks(message.id, user.id, self.db, "message.received")
        self.delivery_id = self.queue.get_nowait()

    def test_dos_procesos_no_mandan_la_misma_entrega(self):
        envios = []
        barrera = threading.Barrier(2)

        def post(*args, **kwargs):
            envios.append(1)
            return {"success": True, "attempts": 1, "status_code": 200, "body": "ok"}

        def worker():
            barrera.wait()
            tasks.process_delivery(self.delivery_id, self.Session, post_func=post)

        hilos = [threading.Thread(target=worker) for _ in range(2)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(len(envios), 1)

    def test_entrega_tomada_por_un_proceso_caido_se_retoma(self):
        self.db.query(WebhookDelivery).filter(WebhookDelivery.id == self.delivery_id).update(
            {WebhookDelivery.locked_at: datetime.utcnow() - timedelta(minutes=30)})
        self.db.commit()
        ok = lambda *a, **k: {"success": True, "attempts": 1, "status_code": 200, "body": "ok"}
        self.assertEqual(tasks.process_delivery(self.delivery_id, self.Session, post_func=ok), "delivered")

    def test_entrega_tomada_hace_poco_no_se_toca(self):
        self.db.query(WebhookDelivery).filter(WebhookDelivery.id == self.delivery_id).update(
            {WebhookDelivery.locked_at: datetime.utcnow()})
        self.db.commit()
        post = mock.Mock()
        self.assertIsNone(tasks.process_delivery(self.delivery_id, self.Session, post_func=post))
        post.assert_not_called()

    def test_al_terminar_se_libera_el_candado(self):
        ok = lambda *a, **k: {"success": True, "attempts": 1, "status_code": 200, "body": "ok"}
        tasks.process_delivery(self.delivery_id, self.Session, post_func=ok)
        self.db.expire_all()
        self.assertIsNone(self.db.get(WebhookDelivery, self.delivery_id).locked_at)


class LimiteEnLaBaseTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()

    def test_dos_instancias_comparten_la_cuenta(self):
        a = DbRateLimiter(limit=3, window=60, session_factory=self.Session)
        b = DbRateLimiter(limit=3, window=60, session_factory=self.Session)  # "otro worker"
        t = 1_000_020.0
        self.assertTrue(a.hit("user:1", now=t)[0])
        self.assertTrue(b.hit("user:1", now=t + 1)[0])
        self.assertTrue(a.hit("user:1", now=t + 2)[0])
        permitido, retry = b.hit("user:1", now=t + 3)
        self.assertFalse(permitido)
        self.assertGreater(retry, 0)
        self.assertFalse(a.check("user:1", now=t + 4)[0])

    def test_la_ventana_siguiente_vuelve_a_permitir(self):
        lim = DbRateLimiter(limit=1, window=60, session_factory=self.Session)
        self.assertTrue(lim.hit("k", now=1_000_020.0)[0])
        self.assertFalse(lim.hit("k", now=1_000_030.0)[0])
        self.assertTrue(lim.hit("k", now=1_000_080.0)[0])

    def test_reset_y_claves_largas(self):
        lim = DbRateLimiter(limit=1, window=60, session_factory=self.Session)
        clave = "email:" + "x" * 300
        lim.hit(clave, now=1_000_020.0)
        self.assertFalse(lim.check(clave, now=1_000_021.0)[0])
        lim.reset(clave)
        self.assertTrue(lim.check(clave, now=1_000_022.0)[0])


class TurnosTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()

    def test_solo_un_proceso_tiene_el_turno(self):
        now = datetime(2026, 11, 24, 12, 0)
        self.assertTrue(shared_lock.acquire("email_poller", 90, self.Session, holder="A", now=now))
        self.assertFalse(shared_lock.acquire("email_poller", 90, self.Session, holder="B", now=now))
        self.assertTrue(shared_lock.acquire("email_poller", 90, self.Session, holder="A", now=now + timedelta(seconds=30)))

    def test_si_el_proceso_se_cae_otro_toma_el_turno(self):
        now = datetime(2026, 11, 24, 12, 0)
        shared_lock.acquire("email_poller", 90, self.Session, holder="A", now=now)
        self.assertTrue(shared_lock.acquire("email_poller", 90, self.Session, holder="B", now=now + timedelta(seconds=91)))
        self.assertFalse(shared_lock.acquire("email_poller", 90, self.Session, holder="A", now=now + timedelta(seconds=92)))


if __name__ == "__main__":
    unittest.main()
