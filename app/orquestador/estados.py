from enum import StrEnum

# Secuencia lineal del orquestador (el orden importa).
PASOS = ("identidad", "riesgo", "documentador", "respuesta")


class Estado(StrEnum):
    recibido = "recibido"
    en_proceso = "en_proceso"
    en_revision_humana = "en_revision_humana"
    completado = "completado"
    rechazado = "rechazado"


class Evento(StrEnum):
    recibido = "recibido"
    paso_iniciado = "paso_iniciado"
    paso_completado = "paso_completado"
    fallo = "fallo"
    escalado = "escalado"
    resuelto = "resuelto"
    auto_resuelto = "auto_resuelto"
    politica_desactivada = "politica_desactivada"
    reanudado = "reanudado"
    completado = "completado"
    rechazado = "rechazado"


class Decision(StrEnum):
    aprobar = "aprobar"
    rechazar = "rechazar"


class TipoEscalamiento(StrEnum):
    regla = "regla"      # un agente detectó algo (confianza baja, riesgo ALTO)
    fallo = "fallo"      # excepción inesperada en un agente
    permiso = "permiso"  # el agente no está habilitado
