import json
import logging

from app.core.logging_json import FormatoJson, configurar_logging


def test_formato_json_con_campos_extra():
    registro = logging.makeLogRecord({"name": "orquestador", "levelname": "INFO", "msg": "Evento",
                                      "onboarding_id": "abc", "paso": "riesgo"})
    datos = json.loads(FormatoJson().format(registro))
    assert datos["mensaje"] == "Evento"
    assert datos["onboarding_id"] == "abc" and datos["paso"] == "riesgo"
    assert "ts" in datos and datos["nivel"] == "INFO"


def test_escribe_archivo_jsonl(tmp_path, monkeypatch):
    archivo = tmp_path / "logs" / "app.jsonl"
    monkeypatch.setenv("LOG_FILE", str(archivo))
    raiz = logging.getLogger()
    previos = raiz.handlers[:]
    try:
        configurar_logging()
        logging.getLogger("prueba").info("hola", extra={"evento": "x"})
        for h in raiz.handlers:
            h.flush()
        linea = json.loads(archivo.read_text(encoding="utf-8").strip().splitlines()[-1])
        assert linea["mensaje"] == "hola" and linea["evento"] == "x"
    finally:
        for h in raiz.handlers:
            h.close()
        raiz.handlers = previos


def test_health_db_sin_configurar(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.delenv("DATABASE_URL", raising=False)
    r = TestClient(app).get("/health/db")
    assert r.status_code == 503 and r.json() == {"db": "no configurada"}
