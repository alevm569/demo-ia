"""Agente documentador (reglas): documentos según riesgo (+ tipo de cuenta).

Además del id de cada documento, arma un detalle con título e instrucciones
tomados del catálogo de reglas.json.
"""
from typing import Any

from app.orquestador.agentes.base import Entrada, Reglas, ResultadoAgente


def documentos_requeridos(entrada: Entrada, reglas: Reglas) -> tuple[list[str], list[dict]]:
    nivel = entrada["riesgo"]["nivel"]
    tipo_cuenta = entrada["tipo_cuenta"]
    base = reglas["documentos_por_riesgo"][nivel]
    adicionales = reglas.get("adicionales_por_tipo_cuenta", {}).get(tipo_cuenta, [])
    documentos = list(dict.fromkeys([*base, *adicionales]))  # sin duplicados, en orden
    analisis = [
        {"regla": "documentos_por_riesgo", "valor": nivel, "documentos": base},
        {"regla": "adicionales_por_tipo_cuenta", "valor": tipo_cuenta, "documentos": adicionales},
    ]
    return documentos, analisis


def detalle_desde_catalogo(documentos: list[str], reglas: Reglas) -> list[dict[str, Any]]:
    catalogo = reglas.get("catalogo", {})
    return [
        {
            "id": doc,
            "titulo": catalogo.get(doc, {}).get("titulo", doc.replace("_", " ").capitalize()),
            "instrucciones": catalogo.get(doc, {}).get("instrucciones", ""),
        }
        for doc in documentos
    ]


def ejecutar(entrada: Entrada, reglas: Reglas) -> ResultadoAgente:
    documentos, analisis = documentos_requeridos(entrada, reglas)
    return ResultadoAgente(
        salida={"documentos": documentos, "detalle_documentos": detalle_desde_catalogo(documentos, reglas)},
        analisis=analisis,
    )
