"""Agente de respuesta (simulado): arma el mensaje al cliente con plantillas."""
from app.orquestador.agentes.base import Entrada, Reglas, ResultadoAgente


class _ValoresSeguros(dict):
    """Si la plantilla pide un campo que no llegó, lo deja vacío en vez de fallar."""

    def __missing__(self, clave: str) -> str:
        return ""


def ejecutar(entrada: Entrada, reglas: Reglas) -> ResultadoAgente:
    tipo = entrada.get("resultado", "completado")
    plantilla = reglas["plantillas"][tipo]
    documentador = entrada.get("documentador", {})
    if detalle := documentador.get("detalle_documentos"):
        nombres = [d["titulo"] for d in detalle]
    else:
        nombres = [d.replace("_", " ") for d in documentador.get("documentos", [])]

    valores = _ValoresSeguros(
        {k: v for k, v in entrada.items() if not isinstance(v, (dict, list))},
        documentos=", ".join(nombres),
    )
    return ResultadoAgente(
        salida={"plantilla": tipo, "mensaje": plantilla.format_map(valores)},
        analisis=[{"regla": "plantilla", "valor": tipo}],
    )
