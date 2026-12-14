import os
from functools import lru_cache

from app.orquestador.agentes import documentador, identidad, respuesta, riesgo
from app.orquestador.agentes.base import Agente, ResultadoAgente

# Agentes simulados (reglas JSON). Siempre disponibles.
AGENTES: dict[str, Agente] = {
    "identidad": identidad.ejecutar,
    "riesgo": riesgo.ejecutar,
    "documentador": documentador.ejecutar,
    "respuesta": respuesta.ejecutar,
}


@lru_cache
def construir_agentes() -> dict[str, Agente]:
    """Agentes a usar en este proceso: si hay ANTHROPIC_API_KEY, el documentador
    y el de respuesta usan Claude (con respaldo en reglas); si no, solo reglas."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return dict(AGENTES)
    from app.orquestador.agentes import claude_comun, documentador_claude, respuesta_claude

    cliente = claude_comun.crear_cliente()
    return {
        **AGENTES,
        "documentador": documentador_claude.crear_agente(cliente),
        "respuesta": respuesta_claude.crear_agente(cliente),
    }


__all__ = ["AGENTES", "Agente", "ResultadoAgente", "construir_agentes"]
