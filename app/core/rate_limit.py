"""Límite de solicitudes por IP (ventana deslizante, en memoria).

Nota: vive en la memoria del proceso. Con una sola instancia en Render es
suficiente; si se escala a varias instancias habrá que moverlo a Redis.
"""
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status


class RateLimiter:
    def __init__(self, limite: int, ventana_segundos: float = 60.0) -> None:
        self.limite = limite
        self.ventana = ventana_segundos
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def __call__(self, request: Request) -> None:
        cliente = request.client.host if request.client else "desconocido"
        ahora = time.monotonic()
        with self._lock:
            hits = self._hits[cliente]
            while hits and ahora - hits[0] >= self.ventana:
                hits.popleft()
            if len(hits) >= self.limite:
                reintentar = int(self.ventana - (ahora - hits[0])) + 1
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Límite de {self.limite} solicitudes por minuto excedido",
                    headers={"Retry-After": str(reintentar)},
                )
            hits.append(ahora)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# Crear solicitudes: 15/min. Consultas y operaciones internas: 60/min.
limitador_onboarding = RateLimiter(limite=int(os.getenv("RATE_LIMIT_POR_MINUTO", "15")))
limitador_consultas = RateLimiter(limite=int(os.getenv("RATE_LIMIT_CONSULTAS_POR_MINUTO", "60")))


def reiniciar_limitadores() -> None:
    limitador_onboarding.reset()
    limitador_consultas.reset()
