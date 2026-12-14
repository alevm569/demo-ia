from dataclasses import asdict, dataclass, field
from typing import Any, Callable

Entrada = dict[str, Any]
Reglas = dict[str, Any]


@dataclass
class ResultadoAgente:
    salida: dict[str, Any]
    # Desglose: cada regla evaluada, su valor y si se cumplió/activó.
    analisis: list[dict[str, Any]] = field(default_factory=list)
    escalar: bool = False
    motivo: str | None = None
    # Regla que determinó la conclusión y reglas adicionales que la sustentan.
    detonante: dict[str, Any] | None = None
    soporte: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Un agente es una función: (entrada filtrada por permisos, sus reglas) -> resultado.
# Al cambiar a agentes reales (LLM) se mantiene esta misma firma.
Agente = Callable[[Entrada, Reglas], ResultadoAgente]
