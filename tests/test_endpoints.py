"""Pruebas de endpoints que se resuelven antes de tocar la base de datos.

Se usa TestClient sin `with`, así no corren los eventos de arranque
(poller de email, re-registro de Telegram) que necesitan MySQL.
"""
import hashlib
import hmac
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.main import app
from app.routers import meta_webhook

client = TestClient(app)


class ApiKeyTest(unittest.TestCase):
    def test_sin_api_key(self):
        r = client.get("/api/v1/conversations")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["detail"], "API key requerida")

    def test_api_key_en_query_param_se_rechaza(self):
        r = client.get("/api/v1/conversations", params={"api_key": "mb_live_x"})
        self.assertEqual(r.status_code, 401)
        self.assertIn("X-API-Key", r.json()["detail"])


class MetaWebhookSignatureTest(unittest.TestCase):
    SECRET = "app-secret-de-prueba"
    BODY = b'{"object":"page","entry":[]}'

    def test_sin_firma_se_rechaza(self):
        with mock.patch.object(meta_webhook, "META_APP_SECRET", self.SECRET):
            r = client.post("/api/webhook/meta", content=self.BODY,
                            headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 403)

    def test_firma_incorrecta_se_rechaza(self):
        with mock.patch.object(meta_webhook, "META_APP_SECRET", self.SECRET):
            r = client.post("/api/webhook/meta", content=self.BODY, headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": "sha256=" + "0" * 64,
            })
        self.assertEqual(r.status_code, 403)

    def test_firma_correcta_pasa(self):
        firma = "sha256=" + hmac.new(self.SECRET.encode(), self.BODY, hashlib.sha256).hexdigest()
        with mock.patch.object(meta_webhook, "META_APP_SECRET", self.SECRET):
            r = client.post("/api/webhook/meta", content=self.BODY, headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": firma,
            })
        # El payload no trae plataforma reconocible, así que se ignora sin tocar la DB.
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ignored")


if __name__ == "__main__":
    unittest.main()
