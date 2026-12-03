"""Brouillons de saisie d'interruption (bouton « Brouillon » de la saisie rapide).

Une saisie mise de côté n'est pas une interruption : elle ne compte ni dans la liste des interruptions
ni dans les indicateurs. Elle reste visible dans l'onglet « Brouillons » pendant la journée en cours,
puis elle est purgée (tâche Celery quotidienne).
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, NVARCHAR, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.defaults import MSSQL_NOW


class BrouillonInterruption(Base):
    __tablename__ = "brouillons_interruption"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type_direction: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False, default="distribution")
    region_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("regions.id"), nullable=True, index=True)
    service_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    feeder_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("feeders.id"), nullable=True)
    date_apparition: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    nombre_postes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Valeurs du formulaire (JSON) : reprises telles quelles à l'ouverture du brouillon
    donnees: Mapped[str] = mapped_column(Text().with_variant(NVARCHAR(None), "mssql"), nullable=False)
    created_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("utilisateurs.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, server_default=MSSQL_NOW, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, server_default=MSSQL_NOW, onupdate=func.now()
    )

    feeder: Mapped["Feeder | None"] = relationship("Feeder", lazy="select")  # noqa: F821
    service: Mapped["Service | None"] = relationship("Service", lazy="select")  # noqa: F821
    created_by: Mapped["Utilisateur"] = relationship("Utilisateur", lazy="select")  # noqa: F821
