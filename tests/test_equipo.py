"""Equipos: invitaciones, datos compartidos con el dueño y permisos por rol."""
import re
import unittest
from datetime import datetime
from unittest import mock

from fastapi.testclient import TestClient
from passlib.context import CryptContext

from app import account_links
from app.database import get_db
from app.main import app
from app.models.connected_account import ConnectedAccount
from app.models.conversation import Conversation
from app.models.user import User
from app.routers import auth
from app.routers.web import team
from tests.helpers import sqlite_session_factory

pwd = CryptContext(schemes=["bcrypt"])


class EquipoTest(unittest.TestCase):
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
        for limiter in (auth.login_limiter_email, auth.login_limiter_ip, team.invite_limiter):
            limiter._hits.clear()
        self.correos = []
        p = mock.patch.object(team.mailer, "send", side_effect=lambda to, s, t: self.correos.append((to, t)) or True)
        p.start()
        self.addCleanup(p.stop)

        db = self.Session()
        for who in ("dueno", "otro"):
            u = User(name=f"Usuario {who}", email=f"{who}@example.com", password=pwd.hash("clave-123"),
                     api_key=f"k-{who}", email_verified_at=datetime.utcnow())
            db.add(u); db.flush()
            acc = ConnectedAccount(user_id=u.id, platform="whatsapp", phone_number_id=f"P{who}", access_token="t", active=True)
            db.add(acc); db.flush()
            db.add(Conversation(connected_account_id=acc.id, contact_id=f"52{who}", contact_name=f"Cliente de {who}",
                                last_message_at=datetime.utcnow()))
            setattr(self, f"{who}_id", u.id)
        db.commit()
        db.close()

    def client_for(self, email, password="clave-123"):
        c = TestClient(app, base_url="https://testserver")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/login").text).group(1)
        r = c.post("/login", data={"email": email, "password": password, "csrf_token": csrf}, follow_redirects=False)
        assert r.headers.get("location") == "/dashboard", (email, r.status_code)
        return c

    def csrf(self, client, path="/dashboard"):
        return re.search(r'name="csrf_token" value="([^"]+)"', client.get(path).text).group(1)

    def invitar(self, email="agente@example.com", role="agent"):
        owner = self.client_for("dueno@example.com")
        r = owner.post("/team/invite", data={"email": email, "role": role, "csrf_token": self.csrf(owner, "/team")})
        link = re.search(r'value="(https?://[^"]*/invite/[^"]+)"', r.text).group(1)
        return owner, link[link.index("/invite/"):]

    def aceptar(self, path, name="Ana Agente", password="secreta-123"):
        c = TestClient(app, base_url="https://testserver")
        r = c.post(path, data={"name": name, "password": password, "password_confirmation": password,
                               "csrf_token": self.csrf(c, "/login")}, follow_redirects=False)
        return c, r

    def test_invitacion_completa_y_datos_compartidos(self):
        owner, path = self.invitar()
        self.assertEqual(self.correos[-1][0], "agente@example.com")
        member, r = self.aceptar(path)
        self.assertEqual(r.headers["location"], "/dashboard")

        inbox = member.get("/inbox").text
        self.assertIn("Cliente de dueno", inbox)
        self.assertNotIn("Cliente de otro", inbox)
        self.assertIn("Ana Agente", owner.get("/team").text)

    def test_la_invitacion_sirve_una_sola_vez(self):
        _, path = self.invitar()
        self.aceptar(path)
        _, r = self.aceptar(path, name="Intruso")
        self.assertEqual(r.status_code, 400)

    def test_invitacion_alterada_no_sirve(self):
        _, path = self.invitar()
        c = TestClient(app, base_url="https://testserver")
        self.assertEqual(c.get(path[:-3] + "xyz").status_code, 400)

    def test_no_se_puede_invitar_un_correo_que_ya_existe(self):
        owner = self.client_for("dueno@example.com")
        r = owner.post("/team/invite", data={"email": "otro@example.com", "role": "agent", "csrf_token": self.csrf(owner, "/team")})
        self.assertEqual(r.status_code, 422)

    def test_el_agente_no_entra_a_la_configuracion(self):
        _, path = self.invitar(role="agent")
        member, _ = self.aceptar(path)
        for ruta in ["/accounts", "/webhooks", "/settings/api-key", "/settings/ai", "/flows", "/monitor", "/setup", "/team"]:
            with self.subTest(ruta=ruta):
                r = member.get(ruta, follow_redirects=False)
                self.assertEqual(r.headers.get("location"), "/dashboard")
        dash = member.get("/dashboard").text
        self.assertNotIn('href="/accounts"', dash)
        self.assertIn('href="/inbox"', dash)

    def test_el_administrador_si_configura_pero_no_maneja_el_equipo(self):
        _, path = self.invitar(email="admin@example.com", role="admin")
        member, _ = self.aceptar(path)
        self.assertEqual(member.get("/accounts", follow_redirects=False).status_code, 200)
        self.assertEqual(member.get("/team", follow_redirects=False).headers.get("location"), "/dashboard")

    def test_quitar_a_un_miembro_le_corta_el_acceso(self):
        owner, path = self.invitar()
        member, _ = self.aceptar(path)
        db = self.Session()
        member_id = db.query(User).filter(User.email == "agente@example.com").one().id
        db.close()
        owner.post(f"/team/{member_id}/delete", data={"csrf_token": self.csrf(owner, "/team")})
        self.assertEqual(member.get("/inbox", follow_redirects=False).headers.get("location"), "/login")

    def test_un_dueno_no_puede_tocar_miembros_de_otro(self):
        _, path = self.invitar()
        self.aceptar(path)
        db = self.Session()
        member_id = db.query(User).filter(User.email == "agente@example.com").one().id
        db.close()
        intruso = self.client_for("otro@example.com")
        csrf = self.csrf(intruso, "/team")
        intruso.post(f"/team/{member_id}/delete", data={"csrf_token": csrf})
        intruso.post(f"/team/{member_id}/role", data={"role": "admin", "csrf_token": csrf})
        db = self.Session()
        m = db.get(User, member_id)
        self.assertIsNotNone(m)
        self.assertEqual(m.role, "agent")
        db.close()

    def test_tenant_id(self):
        db = self.Session()
        owner = db.get(User, self.dueno_id)
        member = User(name="M", email="m@example.com", password="x", owner_id=owner.id, role="agent")
        self.assertEqual(owner.tenant_id, owner.id)
        self.assertEqual(member.tenant_id, owner.id)
        self.assertFalse(member.is_owner)
        self.assertFalse(member.can_configure)
        db.close()


if __name__ == "__main__":
    unittest.main()
