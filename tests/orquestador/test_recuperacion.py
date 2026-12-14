from datetime import timedelta

import pytest
from sqlalchemy import text

from app.db.models import OnboardingEvento
from app.orquestador.estados import Decision, Estado
from app.orquestador.orquestador import Orquestador
from app.orquestador.recuperacion import reanudar_pendientes

ANTIGUEDAD = timedelta(minutes=5)


def _datos(**cambios):
    return {"nombre": "Juan Pérez", "tipo_cliente": "personal", "tipo_cuenta": "ahorros",
            "tipo_documento": "cedula", "numero_id": "1712345675", "mensaje": "", **cambios}


def _envejecer(session, onboarding_id, minutos=10):
    session.execute(
        text("UPDATE onboardings SET actualizado_en = now() - make_interval(mins => :m) WHERE id = :id"),
        {"m": minutos, "id": onboarding_id},
    )
    session.commit()


def _eventos(session, onboarding_id):
    session.expire_all()
    return [(e.evento, e.paso) for e in session.query(OnboardingEvento)
            .filter_by(onboarding_id=onboarding_id).order_by(OnboardingEvento.id)]


@pytest.fixture
def orq(session):
    return Orquestador(session)


def test_retoma_un_caso_recibido_que_nunca_se_proceso(orq, session, fabrica):
    ob = orq.crear(_datos())  # el servidor "se cayó" antes de procesarlo
    _envejecer(session, ob.id)
    assert reanudar_pendientes(fabrica, ANTIGUEDAD) == 1
    session.expire_all()
    assert orq.obtener(ob.id).estado == Estado.completado
    assert ("reanudado", None) in _eventos(session, ob.id)


def test_no_toca_casos_recientes(orq, session, fabrica):
    ob = orq.crear(_datos())
    assert reanudar_pendientes(fabrica, ANTIGUEDAD) == 0
    session.expire_all()
    assert orq.obtener(ob.id).estado == Estado.recibido


def test_retoma_desde_el_paso_en_que_quedo(orq, session, fabrica):
    ob = orq.crear(_datos())
    # Simula una caída justo después de empezar 'documentador'.
    orq._ejecutar_desde(ob, 0)
    session.execute(text(
        "UPDATE onboardings SET estado='en_proceso', paso_actual='documentador', "
        "resultados = resultados - 'documentador' - 'respuesta' WHERE id = :id"), {"id": ob.id})
    session.commit()
    _envejecer(session, ob.id)
    antes = _eventos(session, ob.id).count(("paso_iniciado", "identidad"))

    reanudar_pendientes(fabrica, ANTIGUEDAD)
    session.expire_all()
    assert orq.obtener(ob.id).estado == Estado.completado
    assert _eventos(session, ob.id).count(("paso_iniciado", "identidad")) == antes  # no se repite


def test_aprobacion_humana_no_se_pierde_al_reanudar(orq, session, fabrica):
    ob = orq.iniciar(_datos(numero_id="1712345678"))  # escala en identidad
    # El analista aprueba, pero el servidor cae antes de continuar.
    ob, inicio = orq.registrar_resolucion(ob.id, Decision.aprobar, "ok", "analista1")
    assert ob.paso_actual == "riesgo"
    _envejecer(session, ob.id)

    reanudar_pendientes(fabrica, ANTIGUEDAD)
    session.expire_all()
    ob = orq.obtener(ob.id)
    assert ob.estado == Estado.completado  # no volvió a escalar en identidad
    assert _eventos(session, ob.id).count(("escalado", "identidad")) == 1


def test_escala_si_se_reanuda_demasiadas_veces(orq, session, fabrica):
    ob = orq.crear(_datos())
    session.execute(text("UPDATE onboardings SET estado='en_proceso', paso_actual='riesgo' WHERE id=:id"),
                    {"id": ob.id})
    for _ in range(3):
        session.add(OnboardingEvento(onboarding_id=ob.id, paso="riesgo", evento="reanudado"))
    session.commit()
    _envejecer(session, ob.id)

    reanudar_pendientes(fabrica, ANTIGUEDAD)  # 4.ª reanudación > máximo 3
    session.expire_all()
    ob = orq.obtener(ob.id)
    assert ob.estado == Estado.en_revision_humana
    assert ob.escalamiento["detonante"]["regla"] == "reanudaciones_agotadas"
