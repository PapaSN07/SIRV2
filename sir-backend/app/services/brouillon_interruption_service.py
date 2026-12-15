"""Service — brouillons de saisie d'interruption (bouton « Brouillon » de la saisie rapide).

Décision SENELEC du 03/12/2026 : un brouillon est rangé sur le serveur, visible dans l'onglet
« Brouillons » de la liste par le périmètre de son auteur (région BCC / BRC, service du superviseur)
pendant 48 heures après sa création (demande SENELEC du 15/12/2026, au lieu de la journée en cours),
puis purgé. Il n'est jamais compté comme interruption.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.brouillon_interruption import BrouillonInterruption
from app.models.utilisateurs import Utilisateur
from app.repositories import brouillon_interruption_repository as repo
from app.repositories import interruption_distribution_repository as interruption_repo
from app.repositories import reseau_distribution_repository as reseau_repo
from app.schemas.brouillon_interruption import BrouillonInterruptionRequest, BrouillonInterruptionResponse


def _erreur(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"status": "error", "data": None, "error": message})


DUREE_CONSERVATION = timedelta(hours=48)


def limite_conservation(maintenant: datetime | None = None) -> datetime:
    """Brouillons créés avant cet instant expirés (48 h, heure du serveur = heure de Dakar, UTC+0)."""
    return (maintenant or datetime.now()) - DUREE_CONSERVATION


def _to_response(b: BrouillonInterruption) -> BrouillonInterruptionResponse:
    charge = b.__dict__
    feeder = charge.get("feeder")
    service = charge.get("service")
    auteur = charge.get("created_by")
    try:
        donnees = json.loads(b.donnees)
    except (TypeError, ValueError):
        donnees = {}
    return BrouillonInterruptionResponse(
        id=b.id,
        feeder_id=b.feeder_id,
        feeder_libelle=feeder.libelle if feeder is not None else None,
        service_libelle=service.libelle if service is not None else None,
        date_apparition=b.date_apparition,
        nombre_postes=b.nombre_postes,
        donnees=donnees if isinstance(donnees, dict) else {},
        created_by_id=b.created_by_id,
        saisi_par=f"{auteur.prenom} {auteur.nom}".strip() if auteur is not None else None,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


def _scope(user: Utilisateur):
    # Mêmes règles de périmètre que la liste des interruptions (import local : évite le cycle)
    from app.services import interruption_distribution_service as interruptions

    interruptions._ensure_can_read(user)
    return interruptions._read_scope(user)


async def _accessible(db: AsyncSession, brouillon_id: int, user: Utilisateur) -> BrouillonInterruption:
    scope = _scope(user)
    brouillon = await repo.obtenir(db, brouillon_id)
    if brouillon is None or brouillon.created_at < limite_conservation():
        raise _erreur(status.HTTP_404_NOT_FOUND, "Brouillon introuvable (les brouillons sont supprimés après 48 heures)")
    if scope is None or brouillon.created_by_id == user.id:
        return brouillon
    if scope.service_id is not None and brouillon.service_id == scope.service_id:
        return brouillon
    if scope.service_id is None and scope.region_id is not None and brouillon.region_id == scope.region_id:
        return brouillon
    raise _erreur(status.HTTP_403_FORBIDDEN, "Brouillon hors de votre périmètre")


async def _rattachement(
    db: AsyncSession, user: Utilisateur, feeder_id: int | None
) -> tuple[int | None, int | None]:
    """(région, service) du brouillon : région du compte BCC / BRC, sinon celle du départ."""
    scope = _scope(user)
    service_id: int | None = None
    region_id: int | None = None
    if feeder_id is not None:
        feeder = await reseau_repo.get_feeder(db, feeder_id)
        if feeder is None:
            raise _erreur(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Feeder {feeder_id} introuvable")
        service_id = feeder.service_id
        region_id = await interruption_repo.region_du_depart(
            db, feeder.poste_source_id, feeder.service_id, feeder_id=feeder.id
        )
    if scope is not None:
        if scope.region_id is not None:
            region_id = scope.region_id
        if scope.service_id is not None:
            service_id = scope.service_id
    return region_id, service_id


async def lister(db: AsyncSession, user: Utilisateur) -> list[BrouillonInterruptionResponse]:
    scope = _scope(user)
    brouillons = await repo.lister_recents(db, depuis=limite_conservation(), scope=scope, utilisateur_id=user.id)
    return [_to_response(b) for b in brouillons]


async def obtenir(db: AsyncSession, brouillon_id: int, user: Utilisateur) -> BrouillonInterruptionResponse:
    return _to_response(await _accessible(db, brouillon_id, user))


async def creer(
    db: AsyncSession, body: BrouillonInterruptionRequest, user: Utilisateur
) -> BrouillonInterruptionResponse:
    region_id, service_id = await _rattachement(db, user, body.feeder_id)
    # Horodatage côté application : même horloge que limite_conservation() (liste et purge)
    maintenant = datetime.now()
    brouillon = await repo.ajouter(
        db,
        BrouillonInterruption(
            type_direction="distribution",
            region_id=region_id,
            service_id=service_id,
            feeder_id=body.feeder_id,
            date_apparition=body.date_apparition,
            nombre_postes=body.nombre_postes,
            donnees=json.dumps(body.donnees, ensure_ascii=False, default=str),
            created_by_id=user.id,
            created_at=maintenant,
            updated_at=maintenant,
        ),
    )
    brouillon_id = brouillon.id
    await db.commit()
    return await obtenir(db, brouillon_id, user)


async def modifier(
    db: AsyncSession, brouillon_id: int, body: BrouillonInterruptionRequest, user: Utilisateur
) -> BrouillonInterruptionResponse:
    brouillon = await _accessible(db, brouillon_id, user)
    region_id, service_id = await _rattachement(db, user, body.feeder_id)
    brouillon.region_id = region_id
    brouillon.service_id = service_id
    brouillon.feeder_id = body.feeder_id
    brouillon.date_apparition = body.date_apparition
    brouillon.nombre_postes = body.nombre_postes
    brouillon.donnees = json.dumps(body.donnees, ensure_ascii=False, default=str)
    brouillon.updated_at = datetime.now()
    await db.commit()
    return await obtenir(db, brouillon_id, user)


async def supprimer(db: AsyncSession, brouillon_id: int, user: Utilisateur) -> None:
    brouillon = await _accessible(db, brouillon_id, user)
    await repo.supprimer(db, brouillon)
    await db.commit()


async def supprimer_apres_soumission(db: AsyncSession, brouillon_id: int, user: Utilisateur) -> None:
    """Brouillon devenu interruption : supprimé dans la transaction de la création (sans commit).

    Un brouillon déjà supprimé (soumis par un collègue, purgé) n'empêche pas la création.
    """
    try:
        brouillon = await _accessible(db, brouillon_id, user)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            return
        raise
    await repo.supprimer(db, brouillon)


async def purger(db: AsyncSession, maintenant: datetime | None = None) -> int:
    """Supprime les brouillons créés il y a plus de 48 heures."""
    nombre = await repo.purger_avant(db, limite_conservation(maintenant))
    await db.commit()
    return nombre
