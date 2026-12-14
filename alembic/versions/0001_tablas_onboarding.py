"""tablas de onboarding: estado, historial y resoluciones humanas

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "onboardings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("datos", postgresql.JSONB(), nullable=False),
        sa.Column("estado", sa.String(30), nullable=False),
        sa.Column("paso_actual", sa.String(30), nullable=True),
        sa.Column("resultados", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("escalamiento", postgresql.JSONB(), nullable=True),
        sa.Column("respuesta_cliente", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_onboardings_estado", "onboardings", ["estado"])

    op.create_table(
        "onboarding_eventos",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("onboarding_id", sa.Uuid(), sa.ForeignKey("onboardings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paso", sa.String(30), nullable=True),
        sa.Column("evento", sa.String(30), nullable=False),
        sa.Column("detalle", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_onboarding_eventos_onboarding_id", "onboarding_eventos", ["onboarding_id"])

    op.create_table(
        "resoluciones_humanas",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("onboarding_id", sa.Uuid(), sa.ForeignKey("onboardings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paso", sa.String(30), nullable=False),
        sa.Column("detonante", sa.String(100), nullable=False),
        sa.Column("nivel_riesgo", sa.String(10), nullable=True),
        sa.Column("tipo_cliente", sa.String(30), nullable=False),
        sa.Column("tipo_cuenta", sa.String(30), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("justificacion", sa.Text(), nullable=False),
        sa.Column("respuesta_cliente", sa.Text(), nullable=True),
        sa.Column("resuelto_por", sa.String(100), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_resoluciones_humanas_onboarding_id", "resoluciones_humanas", ["onboarding_id"])
    op.create_index(
        "ix_resoluciones_firma",
        "resoluciones_humanas",
        ["paso", "detonante", "nivel_riesgo", "tipo_cliente", "tipo_cuenta"],
    )


def downgrade() -> None:
    op.drop_table("resoluciones_humanas")
    op.drop_table("onboarding_eventos")
    op.drop_table("onboardings")
