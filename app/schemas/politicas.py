from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.onboarding import TipoCliente, TipoCuenta
from app.validators.texto import TextoLibreLimpio

Paso = Literal["identidad", "riesgo", "documentador", "respuesta"]
NivelRiesgo = Literal["BAJO", "MEDIO", "ALTO"]


class Firma(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paso: Paso
    detonante: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z_:]+$")
    nivel_riesgo: NivelRiesgo | None = None
    tipo_cliente: TipoCliente
    tipo_cuenta: TipoCuenta


class HabilitarPoliticaRequest(Firma):
    habilitada_por: TextoLibreLimpio = Field(min_length=2, max_length=100)


class DesactivarPoliticaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: TextoLibreLimpio = Field(min_length=3, max_length=500)
    desactivada_por: TextoLibreLimpio = Field(min_length=2, max_length=100)


class PoliticaResponse(BaseModel):
    id: int
    firma: dict[str, Any]
    decision: str
    activa: bool
    habilitada_por: str
    habilitada_en: datetime
    desactivada_por: str | None
    desactivada_en: datetime | None
    motivo_desactivacion: str | None


class CandidataResponse(BaseModel):
    firma: dict[str, Any]
    metricas: dict[str, Any]
    habilitable: bool
    motivo: str | None
    politica_activa_id: int | None
