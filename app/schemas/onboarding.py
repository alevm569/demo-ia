import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.orquestador.estados import Decision
from app.validators.identificacion import TipoDocumento, validar_documento
from app.validators.texto import NombreLimpio, TextoLibreLimpio


class TipoCliente(str, Enum):
    personal = "personal"
    empresa = "empresa"


class TipoCuenta(str, Enum):
    ahorros = "ahorros"
    corriente = "corriente"


class OnboardingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: NombreLimpio = Field(min_length=2, max_length=100, examples=["Juan Pérez"])
    tipo_cliente: TipoCliente
    tipo_cuenta: TipoCuenta
    tipo_documento: TipoDocumento = TipoDocumento.cedula
    numero_id: str = Field(max_length=20, examples=["1712345678"])
    mensaje: TextoLibreLimpio = Field(
        default="", max_length=500, examples=["Quiero abrir una cuenta de ahorros"]
    )

    @field_validator("numero_id")
    @classmethod
    def _validar_numero_id(cls, valor: str, info: ValidationInfo) -> str:
        # tipo_documento se declara antes, por eso ya está en info.data.
        tipo = info.data.get("tipo_documento")
        if tipo is None:
            return valor  # tipo_documento inválido: ya se reporta su error
        return validar_documento(tipo, valor)


# --- Respuestas del API conectado al orquestador ---------------------------

class OnboardingAceptado(BaseModel):
    onboarding_id: uuid.UUID
    estado: str
    detalle: str


class EventoHistorial(BaseModel):
    evento: str
    paso: str | None
    creado_en: datetime


class OnboardingDetalle(BaseModel):
    onboarding_id: uuid.UUID
    estado: str
    paso_actual: str | None
    respuesta_cliente: str | None
    datos: dict[str, Any]
    resultados: dict[str, Any]
    escalamiento: dict[str, Any] | None
    historial: list[EventoHistorial]
    creado_en: datetime
    actualizado_en: datetime


class ResolucionRequest(BaseModel):
    """Análisis humano de un caso escalado."""

    model_config = ConfigDict(extra="forbid")

    decision: Decision
    justificacion: TextoLibreLimpio = Field(min_length=3, max_length=1000)
    resuelto_por: TextoLibreLimpio = Field(min_length=2, max_length=100, examples=["analista1"])
    respuesta_cliente: TextoLibreLimpio | None = Field(default=None, max_length=1000)


class OnboardingResumen(BaseModel):
    """Lo que ve el cliente: estado y mensaje, nunca el análisis interno."""

    onboarding_id: uuid.UUID
    estado: str
    respuesta_cliente: str | None
    creado_en: datetime
    actualizado_en: datetime


class CasoPendiente(BaseModel):
    onboarding_id: uuid.UUID
    paso: str | None
    motivo: str | None
    solucion_propuesta: str | None
    actualizado_en: datetime
