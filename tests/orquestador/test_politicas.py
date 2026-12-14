import pytest

from app.db.models import ResolucionHumana
from app.orquestador import politicas
from app.orquestador.configuracion import cargar_reglas
from app.orquestador.estados import Decision, Estado
from app.orquestador.orquestador import Orquestador

REGLAS = cargar_reglas()
CEDULA_MAL_VERIFICADOR = "1712345678"
CEDULA_EN_LISTA = "1700000001"
FIRMA_IDENTIDAD = {"paso": "identidad", "detonante": "digito_verificador", "nivel_riesgo": None,
                   "tipo_cliente": "personal", "tipo_cuenta": "ahorros"}


def _datos(**cambios):
    return {"nombre": "Juan Pérez", "tipo_cliente": "personal", "tipo_cuenta": "ahorros",
            "tipo_documento": "cedula", "numero_id": "1712345675", "mensaje": "", **cambios}


@pytest.fixture
def orq(session):
    return Orquestador(session)


def _precedentes(orq, decision, n, **cambios):
    for _ in range(n):
        ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR, **cambios))
        assert ob.estado == Estado.en_revision_humana
        orq.resolver(ob.id, decision, "ok", "analista1")


def test_candidatas_muestran_metricas_y_si_son_habilitables(orq, session):
    _precedentes(orq, Decision.aprobar, 5)
    _precedentes(orq, Decision.aprobar, 2, tipo_cuenta="corriente")
    candidatas = {c["firma"]["tipo_cuenta"]: c for c in politicas.listar_candidatas(session, REGLAS)}
    assert candidatas["ahorros"]["habilitable"] is True
    assert candidatas["ahorros"]["metricas"]["total"] == 5
    assert candidatas["corriente"]["habilitable"] is False
    assert "No cumple las métricas" in candidatas["corriente"]["motivo"]


def test_no_se_habilita_sin_metricas(orq, session):
    _precedentes(orq, Decision.aprobar, 2)
    with pytest.raises(politicas.PoliticaNoPermitida, match="métricas"):
        politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)


def test_no_se_habilitan_rechazos(orq, session):
    _precedentes(orq, Decision.rechazar, 5)
    with pytest.raises(politicas.PoliticaNoPermitida, match="rechazar"):
        politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)


def test_no_se_habilita_riesgo_alto(session):
    firma = {"paso": "riesgo", "detonante": "lista_riesgos", "nivel_riesgo": "ALTO",
             "tipo_cliente": "personal", "tipo_cuenta": "ahorros"}
    with pytest.raises(politicas.PoliticaNoPermitida, match="ALTO"):
        politicas.habilitar(session, firma, "supervisor1", REGLAS)


def test_sin_politica_solo_sugiere(orq):
    _precedentes(orq, Decision.aprobar, 5)
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    assert ob.estado == Estado.en_revision_humana
    assert ob.escalamiento["precedentes"]["candidato_auto_resolucion"] is True
    assert ob.escalamiento["auto_resolucion"]["aplicada"] is False
    assert "supervisor puede habilitar" in ob.escalamiento["solucion_propuesta"]


def test_politica_habilitada_auto_resuelve(orq, session):
    _precedentes(orq, Decision.aprobar, 5)
    politica = politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)

    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    assert ob.estado == Estado.completado
    session.expire_all()
    eventos = [(e.evento, e.paso) for e in orq.obtener(ob.id).eventos]
    assert ("escalado", "identidad") in eventos
    assert ("auto_resuelto", "identidad") in eventos
    detalle = next(e.detalle for e in orq.obtener(ob.id).eventos if e.evento == "auto_resuelto")
    assert detalle["politica_id"] == politica.id
    # La auto-resolución NO cuenta como precedente humano (no se auto-refuerza).
    assert session.query(ResolucionHumana).count() == 5


def test_politica_no_aplica_a_otra_firma(orq, session):
    _precedentes(orq, Decision.aprobar, 5)
    politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR, tipo_cuenta="corriente"))
    assert ob.estado == Estado.en_revision_humana


def test_riesgo_alto_nunca_se_auto_resuelve(orq, session):
    ob = orq.iniciar(_datos(numero_id=CEDULA_EN_LISTA))
    assert ob.estado == Estado.en_revision_humana
    assert ob.escalamiento["firma"]["nivel_riesgo"] == "ALTO"


def test_politica_se_desactiva_si_baja_la_consistencia(orq, session):
    _precedentes(orq, Decision.aprobar, 5)
    politica = politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)
    _precedentes_manuales = [
        ResolucionHumana(onboarding_id=orq.iniciar(_datos()).id, **FIRMA_IDENTIDAD,
                         decision="rechazar", justificacion="x", resuelto_por="analista2")
    ]
    session.add_all(_precedentes_manuales)
    session.commit()  # 5 aprobar + 1 rechazar = 83% < 90%

    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    assert ob.estado == Estado.en_revision_humana
    assert "Política desactivada" in ob.escalamiento["auto_resolucion"]["motivo"]
    session.refresh(politica)
    assert politica.activa is False
    assert politica.desactivada_por == "sistema"


def test_desactivar_manual(orq, session):
    _precedentes(orq, Decision.aprobar, 5)
    politica = politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)
    politicas.desactivar(session, politica, "Cambio normativo", por="supervisor1")
    ob = orq.iniciar(_datos(numero_id=CEDULA_MAL_VERIFICADOR))
    assert ob.estado == Estado.en_revision_humana


def test_habilitar_dos_veces_devuelve_la_misma(orq, session):
    _precedentes(orq, Decision.aprobar, 5)
    a = politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor1", REGLAS)
    b = politicas.habilitar(session, FIRMA_IDENTIDAD, "supervisor2", REGLAS)
    assert a.id == b.id


def test_fallo_auto_resuelto_no_entra_en_bucle(session):
    """Si un fallo se auto-aprueba y el reintento vuelve a fallar, va a humano."""
    from app.orquestador.agentes import AGENTES

    def documentador_roto(entrada, reglas):
        raise TimeoutError("caído")

    roto = Orquestador(session, agentes={**AGENTES, "documentador": documentador_roto})
    for _ in range(5):
        ob = roto.iniciar(_datos())
        roto.resolver(ob.id, Decision.aprobar, "reintentar", "analista1")
        # cada reintento vuelve a fallar y escala de nuevo; se cierra con rechazo
        roto.resolver(ob.id, Decision.rechazar, "sigue caído", "analista1")
    firma = {"paso": "documentador", "detonante": "error:TimeoutError", "nivel_riesgo": "BAJO",
             "tipo_cliente": "personal", "tipo_cuenta": "ahorros"}
    # 5 aprobar + 5 rechazar -> no habilitable; forzamos una política para probar el freno.
    from app.db.models import PoliticaAutoResolucion
    session.add(PoliticaAutoResolucion(**firma, decision="aprobar", habilitada_por="test"))
    session.query(ResolucionHumana).filter_by(decision="rechazar").delete()
    session.commit()

    ob = roto.iniciar(_datos())
    assert ob.estado == Estado.en_revision_humana
    assert ob.escalamiento["auto_resolucion"]["motivo"].startswith("Este paso ya se auto-resolvió")
