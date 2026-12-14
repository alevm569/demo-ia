"""Limpieza reutilizable de textos de entrada.

Se usan como BeforeValidator: limpian antes de que Pydantic aplique
min_length/max_length, así las longitudes se miden sobre el texto limpio.
"""
import re
import unicodedata
from typing import Annotated, Any

from pydantic import BeforeValidator

_ESPACIOS = re.compile(r"\s+")
_ETIQUETAS_HTML = re.compile(r"<[^>]*>")
# Letras (con tildes y ñ), espacios, apóstrofe, guion y punto.
_NO_PERMITIDO_NOMBRE = re.compile(r"[^\w\s'.-]|[\d_]")
# Caracteres que podrían usarse para inyectar HTML/scripts.
_NO_PERMITIDO_MENSAJE = re.compile(r"[<>{}\\`]")


def _quitar_invisibles(texto: str) -> str:
    """Normaliza Unicode, quita etiquetas HTML y caracteres de control/invisibles."""
    texto = unicodedata.normalize("NFC", texto)
    texto = _ETIQUETAS_HTML.sub(" ", texto)
    return "".join(
        c for c in texto if c in "\n\t " or unicodedata.category(c)[0] != "C"
    )


def colapsar_espacios(texto: str) -> str:
    return _ESPACIOS.sub(" ", texto).strip()


def limpiar_nombre(valor: Any) -> Any:
    if not isinstance(valor, str):
        return valor  # Pydantic reporta el error de tipo
    texto = _quitar_invisibles(valor)
    texto = _NO_PERMITIDO_NOMBRE.sub(" ", texto)
    return colapsar_espacios(texto).strip("'.-").strip()


def limpiar_texto_libre(valor: Any) -> Any:
    if not isinstance(valor, str):
        return valor
    texto = _quitar_invisibles(valor)
    texto = _NO_PERMITIDO_MENSAJE.sub(" ", texto)
    return colapsar_espacios(texto)


NombreLimpio = Annotated[str, BeforeValidator(limpiar_nombre)]
TextoLibreLimpio = Annotated[str, BeforeValidator(limpiar_texto_libre)]
