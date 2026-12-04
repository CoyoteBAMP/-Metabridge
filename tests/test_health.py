import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.main import app
from app.routers import health
from tests.helpers import sqlite_session_factory

client = TestClient(app)


class HealthTest(unittest.TestCase):
    def test_ok_con_base_de_datos(self):
        with mock.patch.object(health, "SessionLocal", sqlite_session_factory()):
            r = client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")
        self.assertIn("webhook_queue", r.json())

    def test_503_si_la_base_no_responde(self):
        roto = mock.MagicMock()
        roto.return_value.execute.side_effect = Exception("MySQL caído")
        with mock.patch.object(health, "SessionLocal", roto):
            r = client.get("/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["database"], "error")


if __name__ == "__main__":
    unittest.main()
