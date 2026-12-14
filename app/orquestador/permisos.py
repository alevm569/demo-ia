"""Registrador de permisos por agente.

Cada agente solo recibe los campos que permisos.json le autoriza.
Los campos anidados usan punto: "identidad.confianza" es la salida
'confianza' del agente de identidad.
"""
from typing import Any


class PermisoDenegado(Exception):
    pass


def filtrar(permisos: dict[str, Any], agente: str, vista: dict[str, Any]) -> dict[str, Any]:
    config = permisos.get(agente)
    if not config or not config.get("habilitado", False):
        raise PermisoDenegado(f"El agente '{agente}' no está habilitado")

    entrada: dict[str, Any] = {}
    for ruta in config.get("campos", []):
        partes = ruta.split(".")
        valor: Any = vista
        for parte in partes:
            if not isinstance(valor, dict) or parte not in valor:
                break
            valor = valor[parte]
        else:
            destino = entrada
            for parte in partes[:-1]:
                destino = destino.setdefault(parte, {})
            destino[partes[-1]] = valor
    return entrada
