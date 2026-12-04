import unittest
from unittest import mock

from app.services import ingest


class IngestDuplicadosTest(unittest.TestCase):
    """Meta reenvía el mismo webhook si no le respondemos rápido; no hay que guardarlo dos veces."""

    def normalized(self):
        return {
            "platform": "whatsapp", "platform_msg_id": "wamid.ABC", "from": "573001234567",
            "direction": "inbound", "type": "text", "content": {"text": "hola"},
        }

    @mock.patch.object(ingest, "record_event")
    def test_mensaje_repetido_se_descarta(self, record_event):
        db = mock.MagicMock()
        db.query.return_value.filter.return_value.first.return_value = mock.Mock(id=55)

        result = ingest.ingest_message(self.normalized(), mock.Mock(user_id=1), db)

        self.assertEqual(result["status"], "duplicate")
        self.assertIsNone(result["message"])
        db.add.assert_not_called()
        db.commit.assert_not_called()
        self.assertEqual(record_event.call_args.kwargs["status"], "duplicate")


if __name__ == "__main__":
    unittest.main()
