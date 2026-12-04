import unittest

from app.tasks import post_with_retries


class FakeResponse:
    def __init__(self, status_code: int, text: str = ""):
        self.status_code = status_code
        self.text = text

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300


def fake_post(respuestas):
    """Devuelve un post() falso que responde (o lanza) en el orden dado."""
    llamadas = []

    def post(url, **kwargs):
        llamadas.append(url)
        r = respuestas[len(llamadas) - 1]
        if isinstance(r, Exception):
            raise r
        return r

    return post, llamadas


class PostWithRetriesTest(unittest.TestCase):
    def setUp(self):
        self.esperas = []

    def enviar(self, respuestas, max_attempts=3):
        post, llamadas = fake_post(respuestas)
        result = post_with_retries(
            "https://tuin.example/webhook", "{}", {},
            max_attempts=max_attempts, base_delay=2,
            sleep=self.esperas.append, post=post,
        )
        return result, llamadas

    def test_exito_al_primer_intento(self):
        result, llamadas = self.enviar([FakeResponse(200, "ok")])
        self.assertTrue(result["success"])
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(len(llamadas), 1)
        self.assertEqual(self.esperas, [])

    def test_reintenta_si_tuin_esta_caido_y_luego_responde(self):
        result, llamadas = self.enviar([
            ConnectionError("conexión rechazada"),
            FakeResponse(503),
            FakeResponse(200),
        ])
        self.assertTrue(result["success"])
        self.assertEqual(result["attempts"], 3)
        self.assertEqual(self.esperas, [2, 4])

    def test_falla_despues_de_todos_los_intentos(self):
        result, llamadas = self.enviar([FakeResponse(500, "error")] * 3)
        self.assertFalse(result["success"])
        self.assertEqual(result["attempts"], 3)
        self.assertEqual(result["status_code"], 500)
        self.assertEqual(len(llamadas), 3)

    def test_no_reintenta_un_4xx(self):
        result, llamadas = self.enviar([FakeResponse(400, "payload inválido")])
        self.assertFalse(result["success"])
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(self.esperas, [])

    def test_reintenta_un_429(self):
        result, llamadas = self.enviar([FakeResponse(429), FakeResponse(200)])
        self.assertTrue(result["success"])
        self.assertEqual(result["attempts"], 2)

    def test_guarda_el_error_de_red(self):
        result, _ = self.enviar([TimeoutError("timeout")], max_attempts=1)
        self.assertFalse(result["success"])
        self.assertIsNone(result["status_code"])
        self.assertIn("timeout", result["body"])


if __name__ == "__main__":
    unittest.main()
