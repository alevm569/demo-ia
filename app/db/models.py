"""Store del estado del onboarding (ver diagrama: 'store del estado')."""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Onboarding(Base):
    """Estado actual de cada solicitud."""

    __tablename__ = "onboardings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    datos: Mapped[dict] = mapped_column(JSONB)
    estado: Mapped[str] = mapped_column(String(30), index=True)
    paso_actual: Mapped[str | None] = mapped_column(String(30))
    # Salida y análisis de cada agente: {"identidad": {...}, "riesgo": {...}}
    resultados: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # Escalamiento abierto (motivo, detonante, desglose, precedentes, solución)
    escalamiento: Mapped[dict | None] = mapped_column(JSONB)
    respuesta_cliente: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    eventos: Mapped[list["OnboardingEvento"]] = relationship(
        back_populates="onboarding",
        order_by="OnboardingEvento.id",
        cascade="all, delete-orphan",
    )


class OnboardingEvento(Base):
    """Historial: una fila por cada paso o cambio de estado."""

    __tablename__ = "onboarding_eventos"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    onboarding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboardings.id", ondelete="CASCADE"), index=True
    )
    paso: Mapped[str | None] = mapped_column(String(30))
    evento: Mapped[str] = mapped_column(String(30))
    detalle: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    onboarding: Mapped[Onboarding] = relationship(back_populates="eventos")


class ResolucionHumana(Base):
    """Decisiones del análisis humano: base de conocimiento para casos similares.

    La 'firma' (paso, detonante, nivel_riesgo, tipo_cliente, tipo_cuenta)
    define qué casos se consideran similares.
    """

    __tablename__ = "resoluciones_humanas"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    onboarding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboardings.id", ondelete="CASCADE"), index=True
    )
    paso: Mapped[str] = mapped_column(String(30))
    detonante: Mapped[str] = mapped_column(String(100))
    nivel_riesgo: Mapped[str | None] = mapped_column(String(10))
    tipo_cliente: Mapped[str] = mapped_column(String(30))
    tipo_cuenta: Mapped[str] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(20))
    justificacion: Mapped[str] = mapped_column(Text)
    respuesta_cliente: Mapped[str | None] = mapped_column(Text)
    resuelto_por: Mapped[str] = mapped_column(String(100))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ix_resoluciones_firma",
            "paso", "detonante", "nivel_riesgo", "tipo_cliente", "tipo_cuenta",
        ),
    )


class PoliticaAutoResolucion(Base):
    """Firma que un supervisor habilitó para auto-resolverse.

    Solo se puede habilitar si la firma cumple las métricas de precedentes.
    El sistema la desactiva solo si las métricas dejan de cumplirse.
    """

    __tablename__ = "politicas_auto_resolucion"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    paso: Mapped[str] = mapped_column(String(30))
    detonante: Mapped[str] = mapped_column(String(100))
    nivel_riesgo: Mapped[str | None] = mapped_column(String(10))
    tipo_cliente: Mapped[str] = mapped_column(String(30))
    tipo_cuenta: Mapped[str] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(20))
    activa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    habilitada_por: Mapped[str] = mapped_column(String(100))
    habilitada_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    desactivada_por: Mapped[str | None] = mapped_column(String(100))
    desactivada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_desactivacion: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index(
            "ix_politicas_firma",
            "paso", "detonante", "nivel_riesgo", "tipo_cliente", "tipo_cuenta",
        ),
    )
