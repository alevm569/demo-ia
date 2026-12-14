import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import normalizar_database_url
from app.core.rate_limit import reiniciar_limitadores
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.session import obtener_fabrica_sesiones
from app.main import app
from app.orquestador.agentes import construir_agentes

API_KEY = "clave-de-prueba"
API_KEY_ANALISTA = "clave-analista"
API_KEY_SUPERVISOR = "clave-supervisor"
# Base de datos SOLO para tests: se borra y recrea en cada corrida.
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
TABLAS = "onboardings, onboarding_eventos, resoluciones_humanas, politicas_auto_resolucion"


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    monkeypatch.setenv("API_KEY", API_KEY)
    monkeypatch.setenv("API_KEY_ANALISTA", API_KEY_ANALISTA)
    monkeypatch.setenv("API_KEY_SUPERVISOR", API_KEY_SUPERVISOR)
    # Los tests nunca llaman a Claude de verdad.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    construir_agentes.cache_clear()
    reiniciar_limitadores()
    yield
    reiniciar_limitadores()
    construir_agentes.cache_clear()


@pytest.fixture(scope="session")
def engine():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL no definido (usa: docker compose --profile test run --rm tests)")
    eng = create_engine(normalizar_database_url(TEST_DATABASE_URL))
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """Deja las tablas vacías al terminar cada test."""
    yield engine
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLAS} RESTART IDENTITY CASCADE"))


@pytest.fixture
def session(db):
    with Session(db, expire_on_commit=False) as s:
        yield s


@pytest.fixture
def client(db):
    app.dependency_overrides[obtener_fabrica_sesiones] = lambda: (
        lambda: Session(db, expire_on_commit=False)
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def fabrica(db):
    return lambda: Session(db, expire_on_commit=False)


@pytest.fixture
def headers():
    return {"X-API-Key": API_KEY}


@pytest.fixture
def headers_analista():
    return {"X-API-Key": API_KEY_ANALISTA}


@pytest.fixture
def headers_supervisor():
    return {"X-API-Key": API_KEY_SUPERVISOR}


@pytest.fixture
def solicitud_valida():
    return {
        "nombre": "Juan Pérez",
        "tipo_cliente": "personal",
        "tipo_cuenta": "ahorros",
        "numero_id": "1712345675",
        "mensaje": "Quiero abrir una cuenta",
    }
