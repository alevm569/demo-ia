import copy

import pytest

from app.orquestador.agentes import documentador, identidad, respuesta, riesgo
from app.orquestador.configuracion import cargar_permisos, cargar_reglas
from app.orquestador.permisos import PermisoDenegado, filtrar

REGLAS = cargar_reglas()

CEDULA_VALIDA = "1712345675"
CEDULA_EN_LISTA = "1700000001"          # válida, pero está en lista de riesgos
CEDULA_MAL_VERIFICADOR = "1712345678"   # provincia ok, dígito verificador mal
CEDULA_MALA_PROVINCIA = "9900000002"    # verificador ok, provincia 99 no existe


# --- Identidad -------------------------------------------------------------

@pytest.mark.parametrize("cedula", [CEDULA_VALIDA, CEDULA_EN_LISTA, "0926687856"])
def test_digito_verificador_valido(cedula):
    assert identidad.digito_verificador(cedula)


def test_identidad_cedula_valida_confianza_total():
    r = identidad.ejecutar({"numero_id": CEDULA_VALIDA}, REGLAS["identidad"])
    assert r.salida == {"confianza": 1.0, "verificado": True}
    assert not r.escalar
    assert all(a["cumple"] for a in r.analisis)


@pytest.mark.parametrize(
    ("cedula", "detonante"),
    [(CEDULA_MAL_VERIFICADOR, "digito_verificador"), (CEDULA_MALA_PROVINCIA, "provincia_valida")],
)
def test_identidad_escala_con_detonante(cedula, detonante):
    r = identidad.ejecutar({"numero_id": cedula}, REGLAS["identidad"])
    assert r.escalar
    assert r.salida["confianza"] == 0.7
    assert r.detonante["regla"] == detonante
    assert "0.7" in r.motivo and "0.8" in r.motivo


def test_identidad_formato_invalido_es_causa_raiz():
    r = identidad.ejecutar({"numero_id": "12345"}, REGLAS["identidad"])
    assert r.salida["confianza"] == 0.0
    assert r.detonante["regla"] == "formato_10_digitos"
    assert [s["regla"] for s in r.soporte] == ["provincia_valida", "digito_verificador"]


# --- Riesgo ----------------------------------------------------------------

def _riesgo(cedula=CEDULA_VALIDA, tipo_cliente="personal", confianza=1.0):
    entrada = {"numero_id": cedula, "tipo_cliente": tipo_cliente, "identidad": {"confianza": confianza}}
    return riesgo.ejecutar(entrada, REGLAS["riesgo"])


def test_riesgo_bajo():
    r = _riesgo()
    assert r.salida == {"nivel": "BAJO"} and not r.escalar
    assert r.detonante["regla"] == "tipo_cliente"


def test_riesgo_lista_es_detonante_y_escala():
    r = _riesgo(cedula=CEDULA_EN_LISTA, tipo_cliente="empresa", confianza=0.85)
    assert r.salida == {"nivel": "ALTO"} and r.escalar
    assert r.detonante["regla"] == "lista_riesgos"
    assert {s["regla"] for s in r.soporte} == {"confianza_baja", "tipo_cliente"}
    assert "lista_riesgos" in r.motivo


def test_riesgo_empate_gana_la_primera_regla():
    r = _riesgo(tipo_cliente="empresa", confianza=0.85)  # ambas dan MEDIO
    assert r.salida["nivel"] == "MEDIO" and not r.escalar
    assert r.detonante["regla"] == "confianza_baja"
    assert [s["regla"] for s in r.soporte] == ["tipo_cliente"]


def test_riesgo_analisis_incluye_todas_las_reglas():
    r = _riesgo()
    assert [a["regla"] for a in r.analisis] == ["lista_riesgos", "confianza_baja", "tipo_cliente"]


# --- Documentador ----------------------------------------------------------

@pytest.mark.parametrize(
    ("nivel", "documentos"),
    [
        ("BAJO", ["cedula"]),
        ("MEDIO", ["cedula", "planilla_servicios"]),
        ("ALTO", ["cedula", "planilla_servicios", "declaracion_fondos"]),
    ],
)
def test_documentos_por_riesgo(nivel, documentos):
    r = documentador.ejecutar({"tipo_cuenta": "ahorros", "riesgo": {"nivel": nivel}}, REGLAS["documentador"])
    assert r.salida["documentos"] == documentos


def test_documentos_adicionales_por_tipo_cuenta_sin_duplicados():
    reglas = copy.deepcopy(REGLAS["documentador"])
    reglas["adicionales_por_tipo_cuenta"]["corriente"] = ["referencia_bancaria", "cedula"]
    r = documentador.ejecutar({"tipo_cuenta": "corriente", "riesgo": {"nivel": "BAJO"}}, reglas)
    assert r.salida["documentos"] == ["cedula", "referencia_bancaria"]


# --- Respuesta -------------------------------------------------------------

def test_respuesta_completado_con_documentos():
    entrada = {"nombre": "Ana", "tipo_cuenta": "ahorros",
               "documentador": {"documentos": ["cedula", "planilla_servicios"]}}
    r = respuesta.ejecutar(entrada, REGLAS["respuesta"])
    assert r.salida["mensaje"] == (
        "Hola Ana, tu solicitud de cuenta ahorros está en proceso. "
        "Por favor envía: cedula, planilla servicios."
    )


def test_respuesta_en_revision_no_expone_detalles():
    r = respuesta.ejecutar({"nombre": "Ana", "resultado": "en_revision"}, REGLAS["respuesta"])
    assert r.salida["mensaje"] == "Hola Ana, tu solicitud está en revisión. Te contactaremos pronto."


# --- Permisos --------------------------------------------------------------

def test_permisos_filtran_campos_y_anidados():
    vista = {"nombre": "Ana", "numero_id": CEDULA_VALIDA, "tipo_cliente": "personal",
             "tipo_cuenta": "ahorros", "identidad": {"confianza": 1.0, "verificado": True}}
    entrada = filtrar(cargar_permisos(), "riesgo", vista)
    assert entrada == {"numero_id": CEDULA_VALIDA, "tipo_cliente": "personal",
                       "tipo_cuenta": "ahorros", "identidad": {"confianza": 1.0}}
    assert "nombre" not in entrada


def test_respuesta_no_ve_la_cedula():
    vista = {"nombre": "Ana", "numero_id": CEDULA_VALIDA, "tipo_cuenta": "ahorros"}
    assert "numero_id" not in filtrar(cargar_permisos(), "respuesta", vista)


def test_agente_deshabilitado_lanza_permiso_denegado():
    permisos = copy.deepcopy(cargar_permisos())
    permisos["riesgo"]["habilitado"] = False
    with pytest.raises(PermisoDenegado):
        filtrar(permisos, "riesgo", {})
    with pytest.raises(PermisoDenegado):
        filtrar(permisos, "agente_inexistente", {})
