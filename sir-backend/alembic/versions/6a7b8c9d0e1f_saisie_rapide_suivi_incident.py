"""Saisie rapide : interruptions « suivi incident » et brouillons de saisie du jour.

- interruptions.suivi_incident : interruption suivie comme incident (filtre, alerte SMS / e-mail) ;
- brouillons_interruption : saisie mise de côté (bouton « Brouillon »), visible dans la liste pour la
  journée en cours puis purgée ; jamais comptée dans les interruptions ni les indicateurs.

Revision ID: 6a7b8c9d0e1f
Revises: 5f6a7b8c9d0e
Create Date: 2026-12-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

revision: str = "6a7b8c9d0e1f"
down_revision: Union[str, None] = "5f6a7b8c9d0e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "interruptions",
        sa.Column("suivi_incident", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.create_index("ix_interruptions_suivi_incident", "interruptions", ["suivi_incident"])

    op.create_table(
        "brouillons_interruption",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("type_direction", sa.NVARCHAR(20), nullable=False, server_default=sa.text("'distribution'")),
        sa.Column("region_id", sa.Integer(), sa.ForeignKey("regions.id", ondelete="NO ACTION"), nullable=True),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="NO ACTION"), nullable=True),
        sa.Column("feeder_id", sa.Integer(), sa.ForeignKey("feeders.id", ondelete="NO ACTION"), nullable=True),
        sa.Column("date_apparition", mssql.DATETIME2(), nullable=True),
        sa.Column("nombre_postes", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("donnees", sa.NVARCHAR(None), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("utilisateurs.id", ondelete="NO ACTION"), nullable=False),
        sa.Column("created_at", mssql.DATETIME2(), nullable=False, server_default=sa.text("(getdate())")),
        sa.Column("updated_at", mssql.DATETIME2(), nullable=False, server_default=sa.text("(getdate())")),
    )
    op.create_index("ix_brouillons_interruption_created_at", "brouillons_interruption", ["created_at"])
    op.create_index("ix_brouillons_interruption_region_id", "brouillons_interruption", ["region_id"])
    op.create_index("ix_brouillons_interruption_service_id", "brouillons_interruption", ["service_id"])
    op.create_index("ix_brouillons_interruption_created_by_id", "brouillons_interruption", ["created_by_id"])


def downgrade() -> None:
    op.drop_index("ix_brouillons_interruption_created_by_id", table_name="brouillons_interruption")
    op.drop_index("ix_brouillons_interruption_service_id", table_name="brouillons_interruption")
    op.drop_index("ix_brouillons_interruption_region_id", table_name="brouillons_interruption")
    op.drop_index("ix_brouillons_interruption_created_at", table_name="brouillons_interruption")
    op.drop_table("brouillons_interruption")
    op.drop_index("ix_interruptions_suivi_incident", table_name="interruptions")
    op.drop_column("interruptions", "suivi_incident", mssql_drop_default=True)
