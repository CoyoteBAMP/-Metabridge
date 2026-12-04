import unittest

from app.services import normalizer


class DetectPlatformTest(unittest.TestCase):
    def test_instagram(self):
        self.assertEqual(normalizer.detect_platform({"object": "instagram", "entry": []}), "instagram")

    def test_whatsapp(self):
        payload = {"entry": [{"changes": [{"value": {"messaging_product": "whatsapp"}}]}]}
        self.assertEqual(normalizer.detect_platform(payload), "whatsapp")

    def test_facebook(self):
        payload = {"entry": [{"messaging": [{"message": {"text": "hola"}}]}]}
        self.assertEqual(normalizer.detect_platform(payload), "facebook")

    def test_desconocido(self):
        self.assertIsNone(normalizer.detect_platform({"object": "page", "entry": []}))


class NormalizeTelegramTest(unittest.TestCase):
    def test_mensaje_de_texto(self):
        payload = {"message": {
            "message_id": 7, "date": 1700000000, "text": "hola",
            "chat": {"id": 123}, "from": {"first_name": "Ana", "last_name": "Pérez"},
        }}
        result = normalizer.normalize("telegram", payload)
        self.assertEqual(result["type"], "text")
        self.assertEqual(result["content"], {"text": "hola"})
        self.assertEqual(result["from"], "123")
        self.assertEqual(result["platform_msg_id"], "tg_123_7")
        self.assertEqual(result["contact_name"], "Ana Pérez")
        self.assertIsNone(result["reply_to_platform_msg_id"])

    def test_sin_message_se_ignora(self):
        self.assertIsNone(normalizer.normalize("telegram", {"edited_message": {}}))


if __name__ == "__main__":
    unittest.main()
