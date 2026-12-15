"""Accès base — brouillons de saisie d'interruption."""

from datetime import datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only, noload, selectinload

from app.models.brouillon_interruption import BrouillonInterruption
from app.models.utilisateurs import Utilisateur
from app.repositories.reseau_distribution_repository import ScopeFilter


# Auteur : nom et prénom seulement (pas de rôles ni de permissions chargés en cascade)
_AUTEUR = selectinload(BrouillonInterruption.created_by).options(
    load_only(Utilisateur.id, Utilisateur.prenom, Utilisateur.nom), noload(Utilisateur.user_roles), noload(Utilisateur.audit_logs)
)


async def lister_recents(
    db: AsyncSession,
    *,
    depuis: datetime,
    scope: ScopeFilter | None,
    utilisateur_id: int,
    type_direction: str = "distribution",
) -> list[BrouillonInterruption]:
    """Brouillons non expirés (48 h) visibles : ceux du périmètre (région / service) et ceux de l'utilisateur."""
    query = (
        select(BrouillonInterruption)
        .options(
            selectinload(BrouillonInterruption.feeder),
            selectinload(BrouillonInterruption.service),
            _AUTEUR,
        )
        .where(BrouillonInterruption.type_direction == type_direction)
        .where(BrouillonInterruption.created_at >= depuis)
    )
    if scope is not None:
        conditions = [BrouillonInterruption.created_by_id == utilisateur_id]
        if scope.service_id is not None:
            conditions.append(BrouillonInterruption.service_id == scope.service_id)
        elif scope.region_id is not None:
            conditions.append(BrouillonInterruption.region_id == scope.region_id)
        query = query.where(or_(*conditions))
    query = query.order_by(BrouillonInterruption.updated_at.desc())
    return list((await db.execute(query)).scalars().all())


async def obtenir(db: AsyncSession, brouillon_id: int) -> BrouillonInterruption | None:
    query = (
        select(BrouillonInterruption)
        .options(
            selectinload(BrouillonInterruption.feeder),
            selectinload(BrouillonInterruption.service),
            _AUTEUR,
        )
        .where(BrouillonInterruption.id == brouillon_id)
    )
    return (await db.execute(query)).scalar_one_or_none()


async def ajouter(db: AsyncSession, brouillon: BrouillonInterruption) -> BrouillonInterruption:
    db.add(brouillon)
    await db.flush()
    return brouillon


async def supprimer(db: AsyncSession, brouillon: BrouillonInterruption) -> None:
    await db.delete(brouillon)


async def purger_avant(db: AsyncSession, avant: datetime) -> int:
    """Supprime les brouillons créés avant ``avant`` (plus de 48 h) ; renvoie le nombre supprimé."""
    result = await db.execute(delete(BrouillonInterruption).where(BrouillonInterruption.created_at < avant))
    return int(result.rowcount or 0)
