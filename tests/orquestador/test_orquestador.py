import copy
import uuid

import pytest

from app.db.models import ResolucionHumana
from app.orquestador.agentes import AGENTES
from app.orquestador.configuracion import cargar_permisos, cargar_reglas
from app.orquestador.estados import Decision, Estado
from app.orquestador.orquestador import EstadoInvalido, OnboardingNoEncontrado, Orquestador

CEDULA_VALIDA = "1712345675"
CEDULA_EN_LISTA = "1700000001"
CEDULA_MAL_VERIFICADOR = "1712345678"


def _datos(**cambios):
    return {
        "nombre": "Juan Pérez", "tipo_cliente": "personal", "tipo_cuenta": "ahorros",
        "tipo_documento": "cedula", "numero_id": CEDULA_VALIDA, "mensaje": "", **cambios,
    }


def _eventos(onboarding):
    return [(e.evento, e.paso) for e in onboarding.eventos]


@pytest.fixture
def orq(session):
    return Orquestador(session)


# --- Flujo feliz -------------------------------------------------------------

def test_flujo_completo(orq, session):
    ob = orq.iniciar(_datos())
    assert ob.estado == Estado.completado
    assert ob.paso_actual is None
    assert list(ob.resultados) == ["identidad", "riesgo", "documentador", "respuesta"]
    assert ob.resultados["riesgo"]["salida"] == {"nivel": "BAJO"}
    assert ob.respuesta_cliente.startswith("Hola Juan Pérez, tu solicitud de cuenta ahorros")

    session.expire_all()  # releer desde Postgres
    eventos = _eventos(orq.obtener(ob.id))
    assert eventos[0] == ("recibido", None)
    assert eventos[-1] == ("completado", None)
    assert ("paso_completado", "documentador") in eventos
    assert len(eventos) == 1 + 4 * 2 + 1


def test_empresa_pide_mas_documentos(orq):
    ob = orq.iniciar(_datos(tipo_cliente="empresa"))
    assert ob.resultados["documentador"]["salida"]["documentos"] == ["cedula", "planilla_servicios"]


# --- Escalamientos ---------------------------------------------------------

def test_identidad_escala_y_se_detiene(orq):
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    assert ob.estado == Estado.en_revision_humana
    assert ob.paso_actual == "identidad"
    assert "riesgo" not in ob.resultados

    esc = ob.escalamiento
    assert esc["tipo"] == "regla"
    assert esc["detonante"]["regla"] == "digito_verificador"
    assert len(esc["analisis"]) == 3
    assert esc["firma"] == {
        "paso": "identidad", "detonante": "digito_verificador", "nivel_riesgo": None,
        "tipo_cliente": "personal", "tipo_cuenta": "ahorros",
    }
    assert esc["precedentes"]["total"] == 0
    assert "Sin precedentes" in esc["solucion_propuesta"]
    # Al cliente no se le explica el motivo.
    assert ob.respuesta_cliente == "Hola Juan Pérez, tu solicitud está en revisión. Te contactaremos pronto."


def test_aprobar_identidad_continua_desde_el_siguiente_paso(orq, session):
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    ob = orq.resolver(ob.id, Decision.aprobar, "Verificado con cédula física", "analista1")

    assert ob.estado == Estado.completado
    assert ob.escalamiento is None
    # confianza 0.7 < 0.9 -> riesgo MEDIO por 'confianza_baja'
    assert ob.resultados["riesgo"]["salida"]["nivel"] == "MEDIO"
    assert ob.resultados["riesgo"]["detonante"]["regla"] == "confianza_baja"

    session.expire_all()
    eventos = _eventos(orq.obtener(ob.id))
    assert ("escalado", "identidad") in eventos
    assert ("resuelto", "identidad") in eventos
    assert eventos.count(("paso_iniciado", "identidad")) == 1  # no se repite


def test_lista_riesgos_escala_con_desglose(orq):
    ob = orq.iniciar(_datos(numero_id=CEDULA_EN_LISTA, tipo_cliente="empresa"))
    esc = ob.escalamiento
    assert ob.estado == Estado.en_revision_humana
    assert esc["paso"] == "riesgo"
    assert esc["detonante"]["regla"] == "lista_riesgos"
    assert [s["regla"] for s in esc["soporte"]] == ["tipo_cliente"]
    assert esc["firma"]["nivel_riesgo"] == "ALTO"
    assert "lista_riesgos" in esc["motivo"]


def test_rechazar_cierra_el_caso(orq):
    ob = orq.iniciar(_datos(numero_id=CEDULA_EN_LISTA))
    ob = orq.resolver(ob.id, Decision.rechazar, "Coincidencia confirmada", "analista1")
    assert ob.estado == Estado.rechazado
    assert ob.respuesta_cliente == "Hola Juan Pérez, no pudimos continuar con tu solicitud."
    assert "documentador" not in ob.resultados


def test_rechazar_con_respuesta_personalizada(orq):
    ob = orq.iniciar(_datos(numero_id=CEDULA_EN_LISTA))
    ob = orq.resolver(ob.id, Decision.rechazar, "x", "analista1", respuesta_cliente="Acércate a una agencia.")
    assert ob.respuesta_cliente == "Acércate a una agencia."


# --- Fallos y permisos -----------------------------------------------------

def test_fallo_de_agente_escala_y_al_aprobar_reintenta(session):
    llamadas = {"n": 0}

    def documentador_inestable(entrada, reglas):
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            raise TimeoutError("servicio de documentos no responde")
        return AGENTES["documentador"](entrada, reglas)

    orq = Orquestador(session, agentes={**AGENTES, "documentador": documentador_inestable})
    ob = orq.iniciar(_datos())
    assert ob.estado == Estado.en_revision_humana
    assert ob.escalamiento["tipo"] == "fallo"
    assert ob.escalamiento["detonante"]["regla"] == "error:TimeoutError"
    assert "no responde" in ob.escalamiento["motivo"]

    ob = orq.resolver(ob.id, Decision.aprobar, "Servicio restablecido", "analista1")
    assert ob.estado == Estado.completado
    assert llamadas["n"] == 2


def test_agente_sin_permiso_escala(session):
    permisos = copy.deepcopy(cargar_permisos())
    permisos["riesgo"]["habilitado"] = False
    ob = Orquestador(session, permisos=permisos).iniciar(_datos())
    assert ob.estado == Estado.en_revision_humana
    assert ob.escalamiento["tipo"] == "permiso"
    assert ob.escalamiento["paso"] == "riesgo"


# --- Precedentes -------------------------------------------------------------

def _escalar_y_resolver(orq, decision, n):
    for _ in range(n):
        ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
        orq.resolver(ob.id, decision, f"Decisión {decision}", "analista1", "Respuesta usada")


def test_precedentes_se_guardan_con_firma(orq, session):
    _escalar_y_resolver(orq, Decision.aprobar, 1)
    r = session.query(ResolucionHumana).one()
    assert (r.paso, r.detonante, r.nivel_riesgo) == ("identidad", "digito_verificador", None)
    assert r.respuesta_cliente == "Respuesta usada"


def test_precedentes_sugieren_pero_no_auto_resuelven(orq):
    _escalar_y_resolver(orq, Decision.aprobar, 2)
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    p = ob.escalamiento["precedentes"]
    assert ob.estado == Estado.en_revision_humana  # sigue esperando a un humano
    assert p["total"] == 2
    assert p["decision_sugerida"] == "aprobar"
    assert p["consistencia"] == 1.0
    assert p["candidato_auto_resolucion"] is False  # faltan casos (min 5)
    assert p["ejemplos"][0]["respuesta_cliente"] == "Respuesta usada"
    assert "decisión mayoritaria 'aprobar' (100%)" in ob.escalamiento["solucion_propuesta"]


def test_candidato_auto_resolucion_al_cumplir_metricas(orq):
    _escalar_y_resolver(orq, Decision.aprobar, 5)
    p = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR)).escalamiento["precedentes"]
    assert p["total"] == 5 and p["candidato_auto_resolucion"] is True


def test_inconsistencia_impide_candidato(orq):
    _escalar_y_resolver(orq, Decision.aprobar, 4)
    _escalar_y_resolver(orq, Decision.rechazar, 1)
    p = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR)).escalamiento["precedentes"]
    assert p["total"] == 5 and p["consistencia"] == 0.8
    assert p["candidato_auto_resolucion"] is False


def test_precedentes_no_mezclan_firmas(orq):
    _escalar_y_resolver(orq, Decision.aprobar, 2)
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR, tipo_cuenta="corriente"))
    assert ob.escalamiento["precedentes"]["total"] == 0


# --- Validaciones de resolver ----------------------------------------------

def test_no_se_resuelve_un_caso_completado(orq):
    ob = orq.iniciar(_datos())
    with pytest.raises(EstadoInvalido):
        orq.resolver(ob.id, Decision.aprobar, "x", "analista1")


def test_resolver_id_inexistente(orq):
    with pytest.raises(OnboardingNoEncontrado):
        orq.resolver(uuid.uuid4(), Decision.aprobar, "x", "analista1")
