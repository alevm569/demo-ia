"""Agente de riesgo (simulado): evalúa todas las reglas y gana el nivel más alto.

Si varias reglas dan el mismo nivel, el detonante es la primera en el orden
de reglas.json (por eso 'lista_riesgos' va primero).
"""
from typing import Any

from app.orquestador.agentes.base import Entrada, Reglas, ResultadoAgente


def _lista_riesgos(regla: dict, entrada: Entrada) -> tuple[bool, str | None, dict]:
    valor = entrada["numero_id"]
    activa = valor in regla["cedulas"]
    return activa, regla["nivel"], {"valor": valor, "condicion": "cédula en lista de riesgos"}


def _confianza_baja(regla: dict, entrada: Entrada) -> tuple[bool, str | None, dict]:
    valor = entrada["identidad"]["confianza"]
    limite = regla["confianza_menor_a"]
    return valor < limite, regla["nivel"], {"valor": valor, "condicion": f"confianza < {limite}"}


def _tipo_cliente(regla: dict, entrada: Entrada) -> tuple[bool, str | None, dict]:
    valor = entrada["tipo_cliente"]
    nivel = regla["niveles"].get(valor)
    return nivel is not None, nivel, {"valor": valor, "condicion": "nivel por tipo de cliente"}


EVALUADORES = {
    "lista_riesgos": _lista_riesgos,
    "confianza_baja": _confianza_baja,
    "tipo_cliente": _tipo_cliente,
}


def ejecutar(entrada: Entrada, reglas: Reglas) -> ResultadoAgente:
    orden = reglas["orden_niveles"]

    analisis: list[dict[str, Any]] = []
    for regla in reglas["reglas"]:
        activa, nivel, info = EVALUADORES[regla["regla"]](regla, entrada)
        analisis.append(
            {"regla": regla["regla"], "activada": activa, "nivel": nivel if activa else None, **info}
        )

    activadas = [a for a in analisis if a["activada"]]
    if not activadas:
        return ResultadoAgente(salida={"nivel": orden[0]}, analisis=analisis)

    # max() devuelve el primero entre empates -> respeta el orden de las reglas.
    detonante = max(activadas, key=lambda a: orden.index(a["nivel"]))
    nivel = detonante["nivel"]
    soporte = [a for a in activadas if a is not detonante]
    escalar = nivel == reglas["nivel_escala"]

    return ResultadoAgente(
        salida={"nivel": nivel},
        analisis=analisis,
        escalar=escalar,
        motivo=(
            f"Riesgo {nivel} determinado por '{detonante['regla']}' "
            f"({detonante['condicion']}: {detonante['valor']})"
        ) if escalar else None,
        detonante=detonante,
        soporte=soporte,
    )
