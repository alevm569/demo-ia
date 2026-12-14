import json
from types import SimpleNamespace

from app.orquestador.agentes import construir_agentes, respuesta
from app.orquestador.agentes.respuesta_claude import LIMITE_CARACTERES, crear_agente
from app.orquestador.configuracion import cargar_reglas

REGLAS = cargar_reglas()["respuesta"]
ENTRADA = {"nombre": "Ana", "tipo_cuenta": "ahorros",
           "documentador": {"documentos": ["cedula", "planilla_servicios"]}}


class ClienteFalso:
    """Imita client.beta.messages.create y guarda lo que se le envió."""

    def __init__(self, texto="Hola Ana, ...", stop_reason="end_turn", error=None):
        self.llamadas = []
        self._texto, self._stop, self._error = texto, stop_reason, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.llamadas.append(kwargs)
        if self._error:
            raise self._error
        return SimpleNamespace(
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=self._texto)],
            stop_reason=self._stop, model="claude-opus-5-5", _request_id="req_test",
            usage=SimpleNamespace(input_tokens=100, output_tokens=40),
        )


def _generador(resultado):
    return next(a for a in resultado.analisis if a["regla"] == "generador")


def test_usa_el_texto_de_claude():
    cliente = ClienteFalso(texto="  Hola Ana, envía tu cédula y planilla de servicios.  ")
    r = crear_agente(cliente)(ENTRADA, REGLAS)
    assert r.salida == {"plantilla": "completado",
                        "mensaje": "Hola Ana, envía tu cédula y planilla de servicios."}
    assert _generador(r)["valor"] == "claude"


def test_envia_modelo_y_datos_permitidos():
    cliente = ClienteFalso()
    entrada = {**ENTRADA, "resultado": "en_revision", "ejemplos_respuesta": ["Te llamaremos mañana."]}
    crear_agente(cliente)(entrada, REGLAS)
    kwargs = cliente.llamadas[0]
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["fallbacks"] == "default"
    contenido = kwargs["messages"][0]["content"]
    solicitud = json.loads(contenido.removeprefix("<solicitud>\n").removesuffix("\n</solicitud>"))
    assert solicitud["tipo_respuesta"] == "en_revision"
    assert solicitud["respuestas_previas_de_analistas"] == ["Te llamaremos mañana."]
    assert "numero_id" not in contenido


def test_fallback_a_plantilla_si_falla_la_api():
    r = crear_agente(ClienteFalso(error=RuntimeError("sin red")))(ENTRADA, REGLAS)
    assert r.salida == respuesta.ejecutar(ENTRADA, REGLAS).salida
    assert _generador(r)["valor"] == "plantilla"
    assert "sin red" in _generador(r)["error"]


def test_fallback_si_el_modelo_declina():
    r = crear_agente(ClienteFalso(stop_reason="refusal"))(ENTRADA, REGLAS)
    assert _generador(r)["valor"] == "plantilla"


def test_fallback_si_respuesta_vacia_o_muy_larga():
    assert _generador(crear_agente(ClienteFalso(texto="  "))(ENTRADA, REGLAS))["valor"] == "plantilla"
    largo = "x" * (LIMITE_CARACTERES + 1)
    assert _generador(crear_agente(ClienteFalso(texto=largo))(ENTRADA, REGLAS))["valor"] == "plantilla"


def test_sin_api_key_usa_plantilla():
    assert construir_agentes()["respuesta"] is respuesta.ejecutar


def test_con_api_key_usa_claude(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    construir_agentes.cache_clear()
    assert construir_agentes()["respuesta"] is not respuesta.ejecutar
