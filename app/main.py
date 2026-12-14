import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_database_url
from app.core.logging_json import configurar_logging
from app.db.session import get_engine, nueva_sesion
from app.orquestador.recuperacion import CicloRecuperacion
from app.routers import ask, onboarding, politicas

configurar_logging()
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    ciclo = None
    activa = os.getenv("RECUPERACION_ACTIVA", "true").lower() == "true"
    if activa and get_database_url():
        ciclo = CicloRecuperacion(nueva_sesion)
        ciclo.iniciar()
    else:
        logger.warning("Ciclo de recuperación desactivado (sin DATABASE_URL o RECUPERACION_ACTIVA=false)")
    yield
    if ciclo:
        ciclo.detener()


app = FastAPI(title="Onboarding API", lifespan=lifespan)

app.include_router(onboarding.router)
app.include_router(politicas.router)
app.include_router(ask.router)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/health/db", tags=["health"])
def health_db():
    """Comprueba la conexión a Postgres (no expone datos)."""
    if not get_database_url():
        return JSONResponse({"db": "no configurada"}, status_code=503)
    try:
        with get_engine().connect() as conexion:
            conexion.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Postgres no responde")
        return JSONResponse({"db": "error"}, status_code=503)
    return {"db": "ok"}
