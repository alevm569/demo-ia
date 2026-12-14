"""Validación de documentos de identidad.

Para agregar un documento nuevo (ej. RUC):
  1. Añadir el valor a `TipoDocumento`.
  2. Escribir su función `validar_<doc>(numero) -> str`.
  3. Registrarla en `VALIDADORES`.
Los modelos no necesitan cambios.
"""
import re
from collections.abc import Callable
from enum import Enum

_SEPARADORES = re.compile(r"[\s.\-]")


class TipoDocumento(str, Enum):
    cedula = "cedula"
    # ruc = "ruc"  # futuro


def limpiar_numero(valor: str) -> str:
    """Quita espacios, puntos y guiones: '171234567-8' -> '1712345678'."""
    return _SEPARADORES.sub("", valor)


def _validar_digitos(numero: str, longitud: int, nombre: str) -> str:
    if not numero.isdigit():
        raise ValueError(f"La {nombre} debe contener solo dígitos")
    if len(numero) != longitud:
        raise ValueError(f"La {nombre} debe tener {longitud} dígitos")
    return numero


def validar_cedula(numero: str) -> str:
    return _validar_digitos(numero, 10, "cédula")


VALIDADORES: dict[TipoDocumento, Callable[[str], str]] = {
    TipoDocumento.cedula: validar_cedula,
}


def validar_documento(tipo: TipoDocumento, numero: str) -> str:
    return VALIDADORES[tipo](limpiar_numero(numero))
