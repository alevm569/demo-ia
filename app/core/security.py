"""API keys por rol.

  cliente    (API_KEY)            crear solicitudes y ver su estado
  analista   (API_KEY_ANALISTA)   + ver el desglose, listar y resolver casos
  supervisor (API_KEY_SUPERVISOR) + gestionar políticas de auto-resolución

Cada rol puede hacer lo de los roles inferiores. Si un rol no tiene clave
configurada, nadie puede usar lo que exige ese rol (falla cerrado).
Las tres claves deben ser distintas.
"""
import secrets
from enum import IntEnum

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.core.config import get_api_key

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class Rol(IntEnum):
    cliente = 1
    analista = 2
    supervisor = 3


VARIABLES = {
    Rol.cliente: "API_KEY",
    Rol.analista: "API_KEY_ANALISTA",
    Rol.supervisor: "API_KEY_SUPERVISOR",
}


def _rol_de(api_key: str) -> Rol | None:
    # Se compara contra todas las claves (sin cortar antes) y gana el rol más alto.
    encontrado = None
    for rol, variable in VARIABLES.items():
        esperada = get_api_key(variable)
        if esperada and secrets.compare_digest(api_key, esperada):
            encontrado = rol
    return encontrado


def requiere_rol(minimo: Rol):
    def dependencia(api_key: str | None = Security(api_key_header)) -> Rol:
        if not any(get_api_key(VARIABLES[r]) for r in Rol if r >= minimo):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="API key no configurada en el servidor",
            )
        rol = _rol_de(api_key) if api_key else None
        if rol is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key inválida o ausente",
                headers={"WWW-Authenticate": "ApiKey"},
            )
        if rol < minimo:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Se requiere rol '{minimo.name}'",
            )
        return rol

    return dependencia


verificar_api_key = requiere_rol(Rol.cliente)
