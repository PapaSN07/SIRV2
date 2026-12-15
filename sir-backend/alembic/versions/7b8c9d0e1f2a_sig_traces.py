"""SIG : tracé des tronçons et fiche complète (attributs ArcGIS) des nœuds et tronçons.

- troncons_sig.geometrie : tracé WGS84, JSON [[[lat, lon], …], …] (une liste par ligne) ;
- troncons_sig.attributs, noeuds_sig.attributs : JSON {attribut: valeur} de l'export (valeurs non vides).

Revision ID: 7b8c9d0e1f2a
Revises: 6a7b8c9d0e1f
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "7b8c9d0e1f2a"
down_revision: Union[str, None] = "6a7b8c9d0e1f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("troncons_sig", sa.Column("geometrie", sa.NVARCHAR(None), nullable=True))
    op.add_column("troncons_sig", sa.Column("attributs", sa.NVARCHAR(None), nullable=True))
    op.add_column("noeuds_sig", sa.Column("attributs", sa.NVARCHAR(None), nullable=True))


def downgrade() -> None:
    op.drop_column("noeuds_sig", "attributs")
    op.drop_column("troncons_sig", "attributs")
    op.drop_column("troncons_sig", "geometrie")
