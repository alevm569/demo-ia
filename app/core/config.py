"""Configuración leída de variables de entorno (en Render: Environment)."""
import os


def leer_entero(nombre: str, por_defecto: int) -> int:
    valor = os.getenv(nombre)
    return int(valor) if valor else por_defecto


def get_api_key(variable: str = "API_KEY") -> str | None:
    # Se lee en cada llamada para no depender del orden de carga del entorno.
    return os.getenv(variable) or None


def normalizar_database_url(url: str) -> str:
    """Render/Heroku entregan 'postgres://'; SQLAlchemy + psycopg 3 necesita
    'postgresql+psycopg://'."""
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            return "postgresql+psycopg://" + url[len(prefijo):]
    return url


def get_database_url() -> str | None:
    url = os.getenv("DATABASE_URL")
    return normalizar_database_url(url) if url else None
