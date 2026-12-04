"""Tiempo real: suscribirse no ocupa hilos y los eventos llegan desde cualquier hilo."""
import asyncio
import threading
import unittest

from app import realtime


class RealtimeTest(unittest.TestCase):
    def test_evento_publicado_desde_otro_hilo_llega(self):
        async def main():
            q = realtime.subscribe(42)
            threading.Thread(target=realtime.publish, args=(42, {"type": "message", "data": {"x": 1}})).start()
            event = await asyncio.wait_for(q.get(), timeout=2)
            realtime.unsubscribe(42, q)
            return event
        self.assertEqual(asyncio.run(main())["data"], {"x": 1})

    def test_otro_usuario_no_recibe_el_evento(self):
        async def main():
            mio, ajeno = realtime.subscribe(1), realtime.subscribe(2)
            realtime.publish(1, {"type": "message", "data": {}})
            await asyncio.sleep(0.05)
            r = (mio.qsize(), ajeno.qsize())
            realtime.unsubscribe(1, mio)
            realtime.unsubscribe(2, ajeno)
            return r
        self.assertEqual(asyncio.run(main()), (1, 0))

    def test_muchas_pestanas_no_consumen_hilos(self):
        async def main():
            antes = threading.active_count()
            colas = [realtime.subscribe(7) for _ in range(200)]
            esperas = [asyncio.create_task(asyncio.wait_for(q.get(), timeout=5)) for q in colas]
            await asyncio.sleep(0.1)
            durante = threading.active_count()
            realtime.publish(7, {"type": "message", "data": {}})
            await asyncio.gather(*esperas)
            for q in colas:
                realtime.unsubscribe(7, q)
            return antes, durante
        antes, durante = asyncio.run(main())
        self.assertLessEqual(durante - antes, 1)

    def test_pestana_que_no_lee_no_acumula_sin_limite(self):
        async def main():
            q = realtime.subscribe(9)
            for _ in range(realtime.MAX_PENDING + 50):
                realtime.publish(9, {"type": "message", "data": {}})
            await asyncio.sleep(0.05)
            size = q.qsize()
            realtime.unsubscribe(9, q)
            return size
        self.assertEqual(asyncio.run(main()), realtime.MAX_PENDING)

    def test_al_desuscribirse_ya_no_recibe(self):
        async def main():
            q = realtime.subscribe(5)
            realtime.unsubscribe(5, q)
            realtime.publish(5, {"type": "message", "data": {}})
            await asyncio.sleep(0.05)
            return q.qsize(), 5 in realtime._subscribers
        self.assertEqual(asyncio.run(main()), (0, False))


if __name__ == "__main__":
    unittest.main()
