import hashlib
import hmac
import unittest

from app.security import RateLimiter, verify_meta_signature

SECRET = "app-secret-de-prueba"
BODY = b'{"object":"whatsapp_business_account","entry":[]}'


def firmar(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class VerifyMetaSignatureTest(unittest.TestCase):
    def test_firma_valida(self):
        self.assertTrue(verify_meta_signature(BODY, firmar(BODY), SECRET))

    def test_firma_con_otro_secreto(self):
        self.assertFalse(verify_meta_signature(BODY, firmar(BODY, "otro-secreto"), SECRET))

    def test_body_modificado(self):
        self.assertFalse(verify_meta_signature(BODY + b" ", firmar(BODY), SECRET))

    def test_header_ausente(self):
        self.assertFalse(verify_meta_signature(BODY, None, SECRET))

    def test_header_sin_prefijo(self):
        self.assertFalse(verify_meta_signature(BODY, firmar(BODY)[len("sha256="):], SECRET))


class RateLimiterTest(unittest.TestCase):
    def test_permite_hasta_el_limite(self):
        limiter = RateLimiter(limit=3, window=60)
        resultados = [limiter.hit("a", now=100 + i)[0] for i in range(3)]
        self.assertEqual(resultados, [True, True, True])

    def test_bloquea_al_pasarse(self):
        limiter = RateLimiter(limit=2, window=60)
        limiter.hit("a", now=100)
        limiter.hit("a", now=101)
        permitido, retry_after = limiter.hit("a", now=102)
        self.assertFalse(permitido)
        self.assertEqual(retry_after, 59)

    def test_se_libera_al_pasar_la_ventana(self):
        limiter = RateLimiter(limit=1, window=60)
        limiter.hit("a", now=100)
        self.assertFalse(limiter.hit("a", now=159)[0])
        self.assertTrue(limiter.hit("a", now=160)[0])

    def test_claves_independientes(self):
        limiter = RateLimiter(limit=1, window=60)
        limiter.hit("a", now=100)
        self.assertTrue(limiter.hit("b", now=100)[0])


if __name__ == "__main__":
    unittest.main()
