import json
from types import SimpleNamespace

from app.orquestador.agentes import construir_agentes, documentador
from app.orquestador.agentes.documentador_claude import crear_agente
from app.orquestador.configuracion import cargar_reglas

REGLAS = cargar_reglas()["documentador"]
ENTRADA = {"tipo_cliente": "empresa", "tipo_cuenta": "corriente", "riesgo": {"nivel": "MEDIO"}}
IDS = ["cedula", "planilla_servicios"]


class ClienteFalso:
    def __init__(self, respuesta=None, stop_reason="end_turn", error=None):
        self.llamadas = []
        self._respuesta, self._stop, self._error = respuesta, stop_reason, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.llamadas.append(kwargs)
        if self._error:
            raise self._error
        texto = self._respuesta if isinstance(self._respuesta, str) else json.dumps(self._respuesta)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=texto)], stop_reason=self._stop,
            model="claude-opus-5-5", _request_id="req_test",
            usage=SimpleNamespace(input_tokens=10, output_tokens=10),
        )


def _doc(i, titulo="Título", instrucciones="Presenta el documento."):
    return {"id": i, "titulo": titulo, "instrucciones": instrucciones}


def _redactor(r):
    return next(a for a in r.analisis if a["regla"] == "redactor")["valor"]


def test_usa_la_redaccion_de_claude_en_el_orden_de_las_reglas():
    respuesta = {"documentos": [
        _doc("planilla_servicios", "Planilla de servicios", "De la dirección de la empresa."),
        _doc("cedula", "Cédula del representante legal", "Copia de ambos lados."),
    ]}
    r = crear_agente(ClienteFalso(respuesta))(ENTRADA, REGLAS)
    assert r.salida["documentos"] == IDS
    assert [d["id"] for d in r.salida["detalle_documentos"]] == IDS
    assert r.salida["detalle_documentos"][0]["titulo"] == "Cédula del representante legal"
    assert _redactor(r) == "claude"


def test_pide_json_schema_con_los_ids_de_las_reglas():
    cliente = ClienteFalso({"documentos": [_doc(i) for i in IDS]})
    crear_agente(cliente)(ENTRADA, REGLAS)
    formato = cliente.llamadas[0]["output_config"]["format"]
    assert formato["type"] == "json_schema"
    assert formato["schema"]["properties"]["documentos"]["items"]["properties"]["id"]["enum"] == IDS
    assert "Copia legible" in cliente.llamadas[0]["messages"][0]["content"]  # catálogo base


def _usa_catalogo(cliente):
    r = crear_agente(cliente)(ENTRADA, REGLAS)
    assert r.salida == documentador.ejecutar(ENTRADA, REGLAS).salida
    assert _redactor(r) == "catalogo"


def test_fallback_si_falta_un_documento():
    _usa_catalogo(ClienteFalso({"documentos": [_doc("cedula")]}))


def test_fallback_si_agrega_un_documento():
    _usa_catalogo(ClienteFalso({"documentos": [_doc(i) for i in [*IDS, "pasaporte"]]}))


def test_fallback_si_texto_vacio_o_largo():
    _usa_catalogo(ClienteFalso({"documentos": [_doc("cedula", " "), _doc("planilla_servicios")]}))
    _usa_catalogo(ClienteFalso({"documentos": [_doc("cedula", instrucciones="x" * 301), _doc("planilla_servicios")]}))


def test_fallback_si_json_invalido_error_o_rechazo():
    _usa_catalogo(ClienteFalso("no es json"))
    _usa_catalogo(ClienteFalso(error=RuntimeError("sin red")))
    _usa_catalogo(ClienteFalso({"documentos": [_doc(i) for i in IDS]}, stop_reason="refusal"))


def test_documentador_reglas_usa_catalogo():
    r = documentador.ejecutar(ENTRADA, REGLAS)
    assert r.salida["detalle_documentos"][0] == {
        "id": "cedula", "titulo": "Cédula de identidad",
        "instrucciones": "Copia legible de ambos lados de tu cédula de identidad vigente.",
    }


def test_con_api_key_documentador_usa_claude(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    construir_agentes.cache_clear()
    assert construir_agentes()["documentador"] is not documentador.ejecutar
