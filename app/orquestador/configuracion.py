"""Carga de reglas.json y permisos.json (se leen una vez por proceso)."""
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

DIRECTORIO = Path(__file__).parent / "config"


def _leer(nombre: str) -> dict[str, Any]:
    return json.loads((DIRECTORIO / nombre).read_text(encoding="utf-8"))


@lru_cache
def cargar_reglas() -> dict[str, Any]:
    return _leer("reglas.json")


@lru_cache
def cargar_permisos() -> dict[str, Any]:
    return _leer("permisos.json")
