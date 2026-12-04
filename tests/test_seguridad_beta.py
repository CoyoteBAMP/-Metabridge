"""Pruebas de los arreglos de seguridad previos a la beta:
archivos privados, tokens cifrados, separación del monitor entre clientes,
errores internos ocultos y SECRET_KEY obligatoria en producción."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import crypto, webhook_monitor
from app.main import app
from app.models.connected_account import ConnectedAccount
from app.routers import meta_webhook
from app.services import media_storage
from tests.helpers import sqlite_session_factory

client = TestClient(app)
PROJECT = Path(__file__).resolve().parent.parent


class ArchivosRecibidosTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.legacy = self.root / "static/uploads/in"
        self.private = self.root / "storage/media/in"
        self.out = self.root / "static/uploads/out"
        for p in [
            mock.patch.object(media_storage, "LEGACY_INBOUND_DIR", self.legacy),
            mock.patch.object(media_storage, "INBOUND_DIR", self.private),
            mock.patch.object(media_storage, "UPLOAD_ROOT", self.root / "static/uploads"),
            mock.patch.object(media_storage, "OUTBOUND_DIR", self.out),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def test_mueve_los_archivos_viejos_a_la_carpeta_privada(self):
        self.legacy.mkdir(parents=True)
        (self.legacy / "277.jpg").write_bytes(b"foto del cliente")
        self.assertEqual(media_storage.move_legacy_inbound(), 1)
        self.assertEqual((self.private / "277.jpg").read_bytes(), b"foto del cliente")
        self.assertFalse(self.legacy.exists())

    def test_los_archivos_nuevos_se_guardan_fuera_de_static(self):
        path = media_storage.save_inbound(300, b"audio", "audio/ogg")
        self.assertTrue(path.is_relative_to(self.private))

    def test_url_con_puntos_no_sale_de_la_carpeta_de_envios(self):
        self.out.mkdir(parents=True)
        (self.root / ".env").write_text("SECRET_KEY=no-me-mandes")
        url = "https://app.test/static/uploads/out/../../../.env"
        self.assertIsNone(media_storage.local_path_for_url(url))

    def test_url_valida_de_envio_si_se_resuelve(self):
        self.out.mkdir(parents=True)
        (self.out / "abc123.jpg").write_bytes(b"x")
        self.assertEqual(media_storage.local_path_for_url("https://app.test/static/uploads/out/abc123.jpg"),
                         (self.out / "abc123.jpg").resolve())


class ArchivosNoPublicosTest(unittest.TestCase):
    def test_static_ya_no_sirve_archivos_recibidos(self):
        carpeta = PROJECT / "static/uploads/in"
        creada = not carpeta.exists()
        carpeta.mkdir(parents=True, exist_ok=True)
        archivo = carpeta / "prueba_privada.jpg"
        archivo.write_bytes(b"foto privada")
        try:
            for ruta in ["uploads/in", "uploads/IN", "Uploads/In", "uploads/./in", "uploads/out/../in"]:
                with self.subTest(ruta=ruta):
                    self.assertEqual(client.get(f"/static/{ruta}/prueba_privada.jpg").status_code, 404)
        finally:
            archivo.unlink()
            if creada:
                carpeta.rmdir()

    def test_static_sigue_sirviendo_lo_publico(self):
        self.assertEqual(client.get("/static/js/realtime.js").status_code, 200)


class TokensCifradosTest(unittest.TestCase):
    def setUp(self):
        self.Session = sqlite_session_factory()
        self.db = self.Session()
        self.addCleanup(self.db.close)

    def raw(self, account_id):
        return self.db.execute(
            text("select access_token, credentials from connected_accounts where id = :id"), {"id": account_id}
        ).fetchone()

    def test_en_la_base_quedan_cifrados_y_en_el_codigo_se_leen_en_claro(self):
        acc = ConnectedAccount(user_id=1, platform="email", access_token="EAAG-token-secreto",
                               credentials={"password": "clave-del-correo", "imap_host": "imap.test"})
        self.db.add(acc)
        self.db.commit()

        token, creds = self.raw(acc.id)
        self.assertTrue(token.startswith("enc:v1:"))
        self.assertNotIn("EAAG-token-secreto", token)
        self.assertNotIn("clave-del-correo", creds)

        self.db.expire_all()
        acc = self.db.get(ConnectedAccount, acc.id)
        self.assertEqual(acc.access_token, "EAAG-token-secreto")
        self.assertEqual(acc.credentials["password"], "clave-del-correo")

    def test_se_pueden_leer_los_valores_viejos_sin_cifrar(self):
        self.db.execute(text(
            "insert into connected_accounts (id, user_id, platform, access_token, credentials, active) "
            "values (5, 1, 'telegram', 'token-viejo', :c, 1)"), {"c": json.dumps({"password": "vieja"})})
        self.db.commit()
        acc = self.db.get(ConnectedAccount, 5)
        self.assertEqual(acc.access_token, "token-viejo")
        self.assertEqual(acc.credentials, {"password": "vieja"})

    def test_la_migracion_cifra_lo_que_ya_estaba_guardado(self):
        self.db.execute(text(
            "insert into connected_accounts (id, user_id, platform, access_token, credentials, active) "
            "values (7, 1, 'email', 'token-viejo', :c, 1)"), {"c": json.dumps({"password": "vieja"})})
        self.db.commit()

        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "mig", PROJECT / "alembic/versions/c9d0e1f2a3b4_encrypt_account_secrets.py")
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)
        with self.Session().get_bind().begin() as conn,                 mock.patch.object(mig.op, "get_bind", return_value=conn, create=True):
            mig.upgrade()

        token, creds = self.raw(7)
        self.assertTrue(crypto.is_encrypted(token))
        self.assertTrue(crypto.is_encrypted(json.loads(creds)))
        self.db.expire_all()
        acc = self.db.get(ConnectedAccount, 7)
        self.assertEqual((acc.access_token, acc.credentials), ("token-viejo", {"password": "vieja"}))


class MonitorPorClienteTest(unittest.TestCase):
    def setUp(self):
        webhook_monitor.clear_events()
        self.addCleanup(webhook_monitor.clear_events)

    def test_cada_cliente_solo_ve_sus_eventos(self):
        webhook_monitor.record_event(kind="event", status="ok", detail="de A", payload={"tel": "111"}, user_id=1)
        webhook_monitor.record_event(kind="event", status="ok", detail="de B", payload={"tel": "222"}, user_id=2)
        vistos = webhook_monitor.get_events(1)
        self.assertEqual([e["detail"] for e in vistos], ["de A"])

    def test_eventos_sin_dueno_se_ven_sin_payload(self):
        webhook_monitor.record_event(kind="event", status="account_not_found", detail="cuenta X",
                                     payload={"mensaje": "de quién sabe quién"})
        [e] = webhook_monitor.get_events(1)
        self.assertEqual(e["detail"], "cuenta X")
        self.assertIsNone(e["payload"])


class ErroresInternosTest(unittest.TestCase):
    def test_webhook_de_meta_no_expone_el_error(self):
        with mock.patch.object(meta_webhook, "META_APP_SECRET", ""), \
             mock.patch.object(meta_webhook.normalizer, "detect_platform",
                               side_effect=RuntimeError("password=supersecreta host=db-interna")):
            r = client.post("/api/webhook/meta", json={"object": "page", "entry": []})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.json(), {"status": "error"})


class SecretKeyEnProduccionTest(unittest.TestCase):
    def importar_config(self, **env):
        base = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "APP_URL")}
        code = "import sys; sys.modules['dotenv'] = type(sys)('dotenv'); sys.modules['dotenv'].load_dotenv = lambda *a, **k: None; import app.config"
        return subprocess.run([sys.executable, "-c", code], cwd=PROJECT, env={**base, **env},
                              capture_output=True, text=True)

    def test_produccion_sin_secret_key_no_arranca(self):
        r = self.importar_config(APP_URL="https://metabridge.example.com")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("SECRET_KEY", r.stderr)

    def test_produccion_con_secret_key_arranca(self):
        r = self.importar_config(APP_URL="https://metabridge.example.com", SECRET_KEY="x" * 64)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_local_sin_secret_key_si_arranca(self):
        r = self.importar_config(APP_URL="http://localhost:8000")
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
