import unittest
from unittest import mock

from app.models.flow import Flow, FlowRule
from app.services import flow_engine


def regla(**kwargs) -> FlowRule:
    datos = dict(id=1, priority=0, state="start", match_type="keyword", match_value=None,
                 action_type="send_text", action_value=None, notify_event=None, next_state=None)
    datos.update(kwargs)
    return FlowRule(**datos)


class MatchesTest(unittest.TestCase):
    def test_keyword_sin_importar_mayusculas(self):
        self.assertTrue(flow_engine._matches(regla(match_value="precio"), "¿Cuál es el PRECIO?"))

    def test_keyword_varias_separadas_por_coma(self):
        r = regla(match_value="horario, abierto")
        self.assertTrue(flow_engine._matches(r, "¿están abiertos hoy?"))
        self.assertFalse(flow_engine._matches(r, "quiero comprar"))

    def test_regex(self):
        r = regla(match_type="regex", match_value=r"pedido\s*#?\d+")
        self.assertTrue(flow_engine._matches(r, "mi Pedido #1234 no llega"))
        self.assertFalse(flow_engine._matches(r, "quiero hacer un pedido"))

    def test_regex_invalida_no_rompe(self):
        self.assertFalse(flow_engine._matches(regla(match_type="regex", match_value="(sin cerrar"), "x"))

    def test_any_siempre_aplica(self):
        self.assertTrue(flow_engine._matches(regla(match_type="any"), "lo que sea"))

    def test_keyword_vacia_no_aplica(self):
        self.assertFalse(flow_engine._matches(regla(match_value=""), "hola"))


class EvaluateTest(unittest.TestCase):
    def evaluar(self, flows, texto, estado=None, plataforma="whatsapp"):
        db = mock.MagicMock()
        db.query.return_value.filter.return_value.all.return_value = flows
        conversation = mock.Mock(flow_state=estado)
        return flow_engine.evaluate(1, plataforma, conversation, texto, db)

    def flujo(self, reglas, platforms=None):
        f = Flow(id=1, user_id=1, name="Ventas", platforms=platforms, is_active=True)
        f.rules = reglas
        return f

    def test_respeta_la_prioridad(self):
        general = regla(id=1, priority=5, match_type="any")
        precio = regla(id=2, priority=1, match_value="precio")
        self.assertIs(self.evaluar([self.flujo([general, precio])], "precio?"), precio)

    def test_solo_reglas_del_estado_actual(self):
        inicio = regla(id=1, state="start", match_type="any")
        esperando = regla(id=2, state="esperando_talla", match_type="any")
        self.assertIs(self.evaluar([self.flujo([inicio, esperando])], "M", estado="esperando_talla"), esperando)

    def test_sin_estado_usa_start(self):
        inicio = regla(id=1, state="start", match_type="any")
        self.assertIs(self.evaluar([self.flujo([inicio])], "hola", estado=None), inicio)

    def test_ignora_flujos_de_otra_plataforma(self):
        r = regla(match_type="any")
        self.assertIsNone(self.evaluar([self.flujo([r], platforms="telegram")], "hola", plataforma="whatsapp"))

    def test_ninguna_regla_aplica(self):
        self.assertIsNone(self.evaluar([self.flujo([regla(match_value="precio")])], "hola"))


class ExecuteTest(unittest.TestCase):
    def setUp(self):
        self.send = mock.Mock(return_value={"messages": [{"id": "wamid.OUT"}]})
        patches = [
            mock.patch.dict(flow_engine.SEND_FUNCS, {"whatsapp": self.send}),
            mock.patch.object(flow_engine, "_save_outbound"),
            mock.patch.object(flow_engine, "realtime"),
            mock.patch.object(flow_engine, "deliver_webhooks"),
        ]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.save_outbound, _, self.deliver = mocks[1], mocks[2], mocks[3]
        self.db = mock.MagicMock()
        self.conversation = mock.Mock(contact_id="573001234567", flow_state="start")
        self.message = mock.Mock(id=10)

    def ejecutar(self, r):
        flow_engine.execute(r, mock.Mock(), "whatsapp", self.conversation, self.message, 1, self.db)

    def test_send_text_envia_y_guarda(self):
        self.ejecutar(regla(action_type="send_text", action_value="Nuestro horario es de 9 a 6"))
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[1:], ("573001234567", "Nuestro horario es de 9 a 6"))
        self.save_outbound.assert_called_once()

    def test_cambia_de_estado(self):
        self.ejecutar(regla(action_type="set_state_only", next_state="esperando_talla"))
        self.send.assert_not_called()
        self.assertEqual(self.conversation.flow_state, "esperando_talla")
        self.db.commit.assert_called()

    def test_notifica_evento_al_webhook(self):
        self.ejecutar(regla(action_type="set_state_only", notify_event="lead.created"))
        self.deliver.assert_called_once_with(10, 1, self.db, "lead.created")

    def test_si_el_envio_falla_se_guarda_el_error(self):
        self.send.side_effect = RuntimeError("token vencido")
        self.ejecutar(regla(action_type="send_text", action_value="hola"))
        resultado = self.save_outbound.call_args.args[2]
        self.assertEqual(resultado, {"error": {"message": "token vencido"}})


if __name__ == "__main__":
    unittest.main()
