"""Políticas de auto-resolución.

Ciclo de vida de una firma:
  1. Se acumulan resoluciones humanas (precedentes).
  2. Cuando cumple las métricas aparece como CANDIDATA.
  3. Un supervisor la HABILITA (nunca se habilita sola).
  4. El orquestador la aplica mientras las métricas se sigan cumpliendo;
     si dejan de cumplirse, se DESACTIVA sola y el caso va a un humano.

Exclusiones (reglas.json -> auto_resolucion): solo decisiones permitidas
(hoy solo 'aprobar') y nunca niveles de riesgo excluidos (hoy 'ALTO').
"""
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import PoliticaAutoResolucion, ResolucionHumana
from app.orquestador import precedentes
from app.orquestador.precedentes import CAMPOS_FIRMA


class PoliticaNoPermitida(Exception):
    pass


def _filtro(modelo, firma: dict[str, Any]) -> list:
    return [getattr(modelo, campo) == firma[campo] for campo in CAMPOS_FIRMA]


def firma_de(objeto) -> dict[str, Any]:
    return {campo: getattr(objeto, campo) for campo in CAMPOS_FIRMA}


def verificar(
    firma: dict[str, Any], metricas: dict[str, Any], config: dict[str, Any]
) -> tuple[bool, str | None]:
    """¿Esta firma puede auto-resolverse con estas métricas? (bool, motivo si no)."""
    if firma["nivel_riesgo"] in config["niveles_riesgo_excluidos"]:
        return False, f"El nivel de riesgo {firma['nivel_riesgo']} nunca se auto-resuelve"
    if not metricas["candidato_auto_resolucion"]:
        return False, (
            f"No cumple las métricas: {metricas['total']} caso(s), "
            f"consistencia {metricas['consistencia']}"
        )
    if metricas["decision_sugerida"] not in config["decisiones_permitidas"]:
        return False, f"La decisión '{metricas['decision_sugerida']}' no se puede auto-aplicar"
    return True, None


def buscar_activa(session: Session, firma: dict[str, Any]) -> PoliticaAutoResolucion | None:
    return session.scalars(
        select(PoliticaAutoResolucion)
        .where(*_filtro(PoliticaAutoResolucion, firma), PoliticaAutoResolucion.activa.is_(True))
        .limit(1)
    ).first()


def listar(session: Session) -> list[PoliticaAutoResolucion]:
    return list(session.scalars(select(PoliticaAutoResolucion).order_by(PoliticaAutoResolucion.id)))


def listar_candidatas(session: Session, reglas: dict[str, Any]) -> list[dict[str, Any]]:
    """Firmas con precedentes, sus métricas y si se pueden habilitar."""
    columnas = [getattr(ResolucionHumana, c) for c in CAMPOS_FIRMA]
    firmas = session.execute(select(*columnas).group_by(*columnas).having(func.count() > 0)).all()

    resultado = []
    for fila in firmas:
        firma = dict(zip(CAMPOS_FIRMA, fila))
        metricas = precedentes.calcular_metricas(session, firma, reglas["precedentes"])
        habilitable, motivo = verificar(firma, metricas, reglas["auto_resolucion"])
        activa = buscar_activa(session, firma)
        resultado.append({
            "firma": firma,
            "metricas": {k: metricas[k] for k in ("total", "por_decision", "decision_sugerida", "consistencia")},
            "habilitable": habilitable,
            "motivo": motivo,
            "politica_activa_id": activa.id if activa else None,
        })
    return resultado


def habilitar(
    session: Session, firma: dict[str, Any], habilitada_por: str, reglas: dict[str, Any]
) -> PoliticaAutoResolucion:
    metricas = precedentes.calcular_metricas(session, firma, reglas["precedentes"])
    permitido, motivo = verificar(firma, metricas, reglas["auto_resolucion"])
    if not permitido:
        raise PoliticaNoPermitida(motivo)
    if existente := buscar_activa(session, firma):
        return existente

    politica = PoliticaAutoResolucion(
        **firma, decision=metricas["decision_sugerida"], activa=True, habilitada_por=habilitada_por
    )
    session.add(politica)
    session.commit()
    return politica


def desactivar(
    session: Session, politica: PoliticaAutoResolucion, motivo: str, por: str
) -> PoliticaAutoResolucion:
    politica.activa = False
    politica.desactivada_por = por
    politica.desactivada_en = datetime.now(UTC)
    politica.motivo_desactivacion = motivo
    session.commit()
    return politica
