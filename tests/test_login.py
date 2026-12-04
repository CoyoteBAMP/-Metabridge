import re
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.routers import auth


def db_sin_usuarios():
    db = mock.MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    yield db


class LoginBloqueoTest(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_db] = db_sin_usuarios
        self.addCleanup(app.dependency_overrides.clear)
        auth.login_limiter_email.reset("ana@example.com")
        auth.login_limiter_ip.reset("testclient")
        self.client = TestClient(app, base_url="https://testserver")
        html = self.client.get("/login").text
        self.csrf = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def intentar(self, email="ana@example.com"):
        return self.client.post("/login", data={
            "email": email, "password": "incorrecta", "csrf_token": self.csrf,
        }, follow_redirects=False)

    def test_bloquea_despues_de_varios_intentos_fallidos(self):
        for _ in range(auth.LOGIN_MAX_FAILED_ATTEMPTS):
            self.assertEqual(self.intentar().status_code, 422)
        r = self.intentar()
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        self.assertIn("Demasiados intentos", r.text)

    def test_el_bloqueo_no_aplica_a_otro_email(self):
        for _ in range(auth.LOGIN_MAX_FAILED_ATTEMPTS):
            self.intentar()
        self.assertEqual(self.intentar("otra@example.com").status_code, 422)


if __name__ == "__main__":
    unittest.main()
