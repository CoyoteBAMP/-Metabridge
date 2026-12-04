"""Nombre del remitente en Messenger e Instagram (el webhook de Meta no lo trae)."""
import unittest
from unittest import mock

from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.contact import Contact
from app.models.user import User
from app.services import ingest, profiles
from tests.helpers import sqlite_session_factory


class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    @property
    def is_success(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._data


class FetchNameTest(unittest.TestCase):
    def setUp(self):
        profiles._failed.clear()

    def cuenta(self, platform, id_=1):
        return mock.Mock(id=id_, platform=platform, access_token="tok")

    def test_messenger(self):
        with mock.patch.object(profiles.httpx, "get", return_value=FakeResponse({"first_name": "Ana", "last_name": "Pérez"})) as get:
            self.assertEqual(profiles.fetch_name(self.cuenta("facebook"), "psid1"), "Ana Pérez")
        self.assertIn("graph.facebook.com", get.call_args.args[0])

    def test_instagram_con_nombre(self):
        with mock.patch.object(profiles.httpx, "get", return_value=FakeResponse({"name": "Luis R", "username": "luisr"})) as get:
            self.assertEqual(profiles.fetch_name(self.cuenta("instagram"), "igsid1"), "Luis R")
        self.assertIn("graph.instagram.com", get.call_args.args[0])

    def test_instagram_sin_nombre_usa_el_usuario(self):
        with mock.patch.object(profiles.httpx, "get", return_value=FakeResponse({"username": "luisr"})):
            self.assertEqual(profiles.fetch_name(self.cuenta("instagram"), "igsid2"), "@luisr")

    def test_error_de_meta_no_rompe_y_no_reintenta_enseguida(self):
        error = FakeResponse({"error": {"message": "Unsupported get request"}}, status=400)
        with mock.patch.object(profiles.httpx, "get", return_value=error) as get:
            self.assertIsNone(profiles.fetch_name(self.cuenta("instagram"), "x"))
            self.assertIsNone(profiles.fetch_name(self.cuenta("instagram"), "x"))
        self.assertEqual(get.call_count, 1)

    def test_otras_plataformas_no_consultan(self):
        with mock.patch.object(profiles.httpx, "get") as get:
            self.assertIsNone(profiles.fetch_name(self.cuenta("whatsapp"), "521"))
        get.assert_not_called()


class IngestConNombreTest(unittest.TestCase):
    def setUp(self):
        profiles._failed.clear()
        self.db = sqlite_session_factory()()
        self.addCleanup(self.db.close)
        u = User(name="A", email="a@x.com", password="x")
        self.db.add(u); self.db.flush()
        self.account = ConnectedAccount(user_id=u.id, platform="instagram", platform_account_id="1784", access_token="IGAAx", active=True)
        self.db.add(self.account); self.db.commit()
        for p in [mock.patch.object(ingest, "realtime"), mock.patch.object(ingest, "record_event")]:
            p.start(); self.addCleanup(p.stop)

    def mensaje(self, mid, sender="2768203633544903"):
        return {"platform": "instagram", "platform_msg_id": mid, "from": sender, "direction": "inbound",
                "type": "text", "content": {"text": "Por fin respondes"}, "contact_name": None, "timestamp": "1795659274"}

    def test_primer_mensaje_trae_el_nombre_y_lo_guarda_en_contacto(self):
        with mock.patch.object(profiles.httpx, "get", return_value=FakeResponse({"name": "Mestizo", "username": "mestizo__22"})) as get:
            ingest.ingest_message(self.mensaje("m1"), self.account, self.db)
            ingest.ingest_message(self.mensaje("m2"), self.account, self.db)
        conv = self.db.query(Conversation).one()
        self.assertEqual(conv.contact_name, "Mestizo")
        self.assertEqual(self.db.get(Contact, conv.crm_contact_id).name, "Mestizo")
        self.assertEqual(get.call_count, 1)  # ya con nombre, no se vuelve a consultar

    def test_si_meta_falla_el_mensaje_se_guarda_igual(self):
        with mock.patch.object(profiles.httpx, "get", side_effect=TimeoutError("timeout")):
            result = ingest.ingest_message(self.mensaje("m3"), self.account, self.db)
        self.assertEqual(result["status"], "ok")
        self.assertIsNone(self.db.query(Conversation).one().contact_name)


if __name__ == "__main__":
    unittest.main()
