from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_database_url


@lru_cache
def get_engine() -> Engine:
    url = get_database_url()
    if not url:
        raise RuntimeError("DATABASE_URL no está configurada")
    return create_engine(url, pool_pre_ping=True)


def nueva_sesion() -> Session:
    return Session(get_engine(), expire_on_commit=False)


def obtener_fabrica_sesiones():
    """Dependencia de FastAPI: devuelve con qué crear sesiones.
    Los tests la reemplazan para apuntar a la base de pruebas."""
    return nueva_sesion
