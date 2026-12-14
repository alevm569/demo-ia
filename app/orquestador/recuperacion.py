"""Ciclo de recuperación: retoma casos que quedaron a medias.

Los casos corren en segundo plano dentro del proceso del API. Si el servidor
se reinicia (deploy, caída), un caso puede quedar en 'recibido' o
'en_proceso'. Este ciclo corre al arrancar y luego cada cierto tiempo.

Solo toma casos sin cambios hace más de RECUPERACION_ANTIGUEDAD_MIN minutos
(5 por defecto), para no pisar a otra instancia que los esté procesando
durante un deploy.
"""
import logging
import threading
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import leer_entero
from app.orquestador.orquestador import Orquestador

logger = logging.getLogger("recuperacion")


def reanudar_pendientes(fabrica: Callable[[], Session], antiguedad: timedelta) -> int:
    with fabrica() as session:
        ids = Orquestador(session).reclamar_pendientes(antiguedad)
    for onboarding_id in ids:
        try:
            with fabrica() as session:
                Orquestador(session).reanudar(onboarding_id)
            logger.info("Caso reanudado", extra={"onboarding_id": str(onboarding_id)})
        except Exception:
            logger.exception("No se pudo reanudar", extra={"onboarding_id": str(onboarding_id)})
    return len(ids)


class CicloRecuperacion:
    def __init__(self, fabrica: Callable[[], Session]) -> None:
        self.fabrica = fabrica
        self.antiguedad = timedelta(minutes=leer_entero("RECUPERACION_ANTIGUEDAD_MIN", 5))
        self.intervalo = leer_entero("RECUPERACION_INTERVALO_SEG", 300)
        self._detener = threading.Event()
        self._hilo = threading.Thread(target=self._correr, name="recuperacion", daemon=True)

    def iniciar(self) -> None:
        self._hilo.start()

    def detener(self) -> None:
        self._detener.set()
        self._hilo.join(timeout=5)

    def _correr(self) -> None:
        while not self._detener.is_set():
            try:
                cantidad = reanudar_pendientes(self.fabrica, self.antiguedad)
                if cantidad:
                    logger.warning("Casos reanudados", extra={"cantidad": cantidad})
            except Exception:
                logger.exception("Fallo en el ciclo de recuperación")
            self._detener.wait(self.intervalo)
