"""Recuperar contraseña y verificar correo, de punta a punta contra una base SQLite."""
import re
import unittest
from unittest import mock

from fastapi.testclient import TestClient
from passlib.context import CryptContext

from app.database import get_db
from app.main import app
from app.models.user import User
from app.routers import auth
from tests.helpers import sqlite_session_factory

pwd = CryptContext(schemes=["bcrypt"])


class CuentaTest(unittest.TestCase):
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
        for limiter in (auth.reset_limiter, auth.login_limiter_email, auth.login_limiter_ip):
            limiter._hits.clear()

        self.correos = []
        patcher = mock.patch.object(auth.mailer, "send", side_effect=lambda to, subject, text: self.correos.append((to, subject, text)) or True)
        patcher.start()
        self.addCleanup(patcher.stop)

        db = self.Session()
        db.add(User(name="Ana", email="ana@example.com", password=pwd.hash("vieja-123"), api_key="mb_live_x"))
        db.commit()
        db.close()
        self.client = TestClient(app, base_url="https://testserver")

    def csrf(self, path):
        return re.search(r'name="csrf_token" value="([^"]+)"', self.client.get(path).text).group(1)

    def enlace(self):
        return re.search(r"https?://\S+", self.correos[-1][2]).group(0)

    def login(self, email, password):
        return self.client.post("/login", data={"email": email, "password": password, "csrf_token": self.csrf("/login")},
                                follow_redirects=False)

    def pedir_reset(self, email="ana@example.com"):
        return self.client.post("/forgot-password", data={"email": email, "csrf_token": self.csrf("/forgot-password")})

    def test_recuperar_contrasena_completo(self):
        r = self.pedir_reset()
        self.assertIn("te enviamos un enlace", r.text)
        self.assertEqual(self.correos[-1][0], "ana@example.com")

        path = self.enlace().split("testserver", 1)[-1].replace("http://localhost:8000", "")
        path = path[path.index("/reset-password/"):]
        self.assertEqual(self.client.get(path).status_code, 200)
        r = self.client.post(path, data={"password": "nueva-456", "password_confirmation": "nueva-456",
                                         "csrf_token": self.csrf(path)}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/login")

        self.assertEqual(self.login("ana@example.com", "vieja-123").status_code, 422)
        self.assertEqual(self.login("ana@example.com", "nueva-456").headers.get("location"), "/dashboard")

        # El mismo enlace ya no sirve una vez usado.
        self.assertEqual(self.client.get(path).status_code, 400)

    def test_correo_inexistente_da_la_misma_respuesta_y_no_envia_nada(self):
        r = self.pedir_reset("nadie@example.com")
        self.assertIn("te enviamos un enlace", r.text)
        self.assertEqual(self.correos, [])

    def test_enlace_falso_no_sirve(self):
        self.assertEqual(self.client.get("/reset-password/inventado.123").status_code, 400)

    def test_contrasenas_distintas(self):
        self.pedir_reset()
        path = self.enlace()[self.enlace().index("/reset-password/"):]
        r = self.client.post(path, data={"password": "nueva-456", "password_confirmation": "otra-789",
                                         "csrf_token": self.csrf(path)})
        self.assertEqual(r.status_code, 422)
        self.assertIn("no coinciden", r.text)

    def test_limite_de_solicitudes(self):
        for _ in range(5):
            self.pedir_reset()
        self.assertEqual(len(self.correos), 3)

    def test_registro_manda_verificacion_y_el_enlace_verifica(self):
        r = self.client.post("/register", data={
            "name": "Luis", "email": "luis@example.com", "company": "Inmobiliaria Sol",
            "password": "secreta-123", "password_confirmation": "secreta-123",
            "csrf_token": self.csrf("/register"),
        }, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/dashboard")
        db = self.Session()
        user = db.query(User).filter(User.email == "luis@example.com").one()
        self.assertEqual(user.company, "Inmobiliaria Sol")
        self.assertIsNone(user.email_verified_at)
        db.close()

        to, subject, text = self.correos[-1]
        self.assertEqual(to, "luis@example.com")
        self.assertIn("Confirma tu correo", self.client.get("/dashboard").text)

        link = re.search(r"https?://\S+", text).group(0)
        self.client.get(link[link.index("/verify-email/"):], follow_redirects=False)
        db = self.Session()
        self.assertIsNotNone(db.query(User).filter(User.email == "luis@example.com").one().email_verified_at)
        db.close()
        self.assertNotIn("Confirma tu correo", self.client.get("/dashboard").text)


if __name__ == "__main__":
    unittest.main()
