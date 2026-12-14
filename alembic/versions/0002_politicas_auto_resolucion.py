"""políticas de auto-resolución habilitadas por un supervisor

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "politicas_auto_resolucion",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("paso", sa.String(30), nullable=False),
        sa.Column("detonante", sa.String(100), nullable=False),
        sa.Column("nivel_riesgo", sa.String(10), nullable=True),
        sa.Column("tipo_cliente", sa.String(30), nullable=False),
        sa.Column("tipo_cuenta", sa.String(30), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("activa", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("habilitada_por", sa.String(100), nullable=False),
        sa.Column("habilitada_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("desactivada_por", sa.String(100), nullable=True),
        sa.Column("desactivada_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("motivo_desactivacion", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_politicas_firma",
        "politicas_auto_resolucion",
        ["paso", "detonante", "nivel_riesgo", "tipo_cliente", "tipo_cuenta"],
    )


def downgrade() -> None:
    op.drop_table("politicas_auto_resolucion")
