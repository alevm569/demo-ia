"""Logs estructurados: una línea JSON por evento (cuadro LOGS del diagrama).

- Siempre a la salida estándar (Render los muestra y permite buscarlos).
- Además a un archivo .jsonl si se define LOG_FILE.
Los campos extra de cada log (onboarding_id, evento, paso...) se agregan
como claves del JSON: logger.info("...", extra={"evento": "escalado"}).
"""
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

_CAMPOS_ESTANDAR = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName", "color_message"}


class FormatoJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
        }
        datos.update({k: v for k, v in record.__dict__.items() if k not in _CAMPOS_ESTANDAR})
        if record.exc_info:
            datos["excepcion"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


def configurar_logging(stream=None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(stream or sys.stdout)]
    archivo = os.getenv("LOG_FILE")
    if archivo:
        Path(archivo).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(archivo, encoding="utf-8"))

    formato = FormatoJson()
    for handler in handlers:
        handler.setFormatter(formato)

    raiz = logging.getLogger()
    raiz.handlers = handlers
    raiz.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

    # Que uvicorn también salga en JSON por los mismos handlers.
    for nombre in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(nombre)
        logger.handlers = []
        logger.propagate = True
    # Evitar ruido de librerías HTTP.
    for nombre in ("httpx", "httpx2", "httpcore", "anthropic"):
        logging.getLogger(nombre).setLevel(logging.WARNING)
