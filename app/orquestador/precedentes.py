"""Precedentes del análisis humano.

Busca resoluciones con la misma firma y calcula métricas para saber si ese
tipo de caso ya podría auto-resolverse. Por ahora SOLO sugiere: el flujo
siempre pasa por un humano.
"""
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import ResolucionHumana

CAMPOS_FIRMA = ("paso", "detonante", "nivel_riesgo", "tipo_cliente", "tipo_cuenta")


def _filtro_firma(firma: dict[str, Any]) -> list:
    # `columna == None` genera `IS NULL` en SQL.
    return [getattr(ResolucionHumana, campo) == firma[campo] for campo in CAMPOS_FIRMA]


def calcular_metricas(session: Session, firma: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    conteos = dict(
        session.execute(
            select(ResolucionHumana.decision, func.count())
            .where(*_filtro_firma(firma))
            .group_by(ResolucionHumana.decision)
        ).all()
    )
    total = sum(conteos.values())
    umbral = {"min_casos": config["min_casos"], "min_consistencia": config["min_consistencia"]}

    if total == 0:
        return {
            "total": 0, "por_decision": {}, "decision_sugerida": None,
            "consistencia": None, "candidato_auto_resolucion": False,
            "umbral": umbral, "ejemplos": [],
        }

    decision, cantidad = max(conteos.items(), key=lambda par: par[1])
    consistencia = round(cantidad / total, 4)
    ejemplos = session.scalars(
        select(ResolucionHumana)
        .where(*_filtro_firma(firma), ResolucionHumana.decision == decision)
        .order_by(ResolucionHumana.id.desc())
        .limit(config["max_ejemplos"])
    ).all()

    return {
        "total": total,
        "por_decision": conteos,
        "decision_sugerida": decision,
        "consistencia": consistencia,
        "candidato_auto_resolucion": (
            total >= umbral["min_casos"] and consistencia >= umbral["min_consistencia"]
        ),
        "umbral": umbral,
        "ejemplos": [
            {
                "onboarding_id": str(e.onboarding_id),
                "justificacion": e.justificacion,
                "respuesta_cliente": e.respuesta_cliente,
                "creado_en": e.creado_en.isoformat() if e.creado_en else None,
            }
            for e in ejemplos
        ],
    }
