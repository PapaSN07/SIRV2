"""Saisie rapide (décision SENELEC du 03/12/2026) : brouillons gardés 48 h, suivi incident, clôture."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.dialects import mssql
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models.brouillon_interruption import BrouillonInterruption
from app.models.interruptions import Interruption
from app.repositories import interruption_distribution_repository as interruption_repo
from app.schemas.brouillon_interruption import BrouillonInterruptionRequest
from app.schemas.notifications import NotificationEventType
from app.services import brouillon_interruption_service as brouillons
from app.services import interruption_distribution_service as interruptions
from app.services import notification_template_service


def _user(uid: int, role: str, scope: int | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uid,
        user_roles=[SimpleNamespace(role=SimpleNamespace(nom=role), scope_service_id=scope)],
        is_superadmin=False,
    )


BCC_DAKAR = _user(1, "BCC", 10)
BCC_DAKAR_2 = _user(2, "BCC", 10)
BRC_REGIONS = _user(3, "BRC", 20)
ADMIN_SCR = _user(4, "ADMIN_SCR")


@pytest.fixture
async def db(monkeypatch: pytest.MonkeyPatch):
    async def region_du_depart(*_args, **_kwargs) -> int:
        return 10

    monkeypatch.setattr(interruption_repo, "region_du_depart", region_du_depart)
    monkeypatch.setattr(interruptions, "is_superadmin", lambda _u: False)
    engine = create_async_engine("sqlite+aiosqlite://", execution_options={"schema_translate_map": {"dbo": None}})
    async with engine.begin() as c:
        for ddl in (
            "CREATE TABLE services (id INTEGER PRIMARY KEY, agence_id INT, region_id INT, code TEXT, libelle TEXT, "
            "is_active BOOLEAN DEFAULT 1)",
            "CREATE TABLE feeders (id INTEGER PRIMARY KEY, poste_source_id INT, service_id INT, region_id INT, "
            "code TEXT, libelle TEXT, tension_kv NUMERIC, puissance_installee_mva NUMERIC, is_active BOOLEAN DEFAULT 1)",
            "CREATE TABLE utilisateurs (id INTEGER PRIMARY KEY, login TEXT, prenom TEXT, nom TEXT, password_hash TEXT, "
            "email TEXT, matricule TEXT, telephone TEXT, is_active BOOLEAN DEFAULT 1, premiere_connexion BOOLEAN DEFAULT 0, "
            "direction_source_id INT, created_at DATETIME, updated_at DATETIME)",
            "CREATE TABLE postes_sources (id INTEGER PRIMARY KEY, code TEXT, libelle TEXT, region_id INT, "
            "puissance_mva NUMERIC, is_active BOOLEAN DEFAULT 1)",
            "INSERT INTO postes_sources (id, code, libelle) VALUES (1, 'HANN', 'HANN')",
            "INSERT INTO services (id, region_id, code, libelle) VALUES (5, 10, 'SDDV', 'SDDV')",
            "INSERT INTO feeders (id, poste_source_id, service_id, code, libelle) VALUES (7, 1, 5, 'YEN', 'YEN')",
            "INSERT INTO utilisateurs (id, login, prenom, nom) VALUES (1, 'bcc1', 'Awa', 'Ndiaye'), "
            "(2, 'bcc2', 'Moussa', 'Fall'), (3, 'brc', 'Fatou', 'Sow'), (4, 'scr', 'Ali', 'Ba')",
        ):
            await c.exec_driver_sql(ddl)
        await c.exec_driver_sql(
            "CREATE TABLE brouillons_interruption (id INTEGER PRIMARY KEY, type_direction TEXT, region_id INT, "
            "service_id INT, feeder_id INT, date_apparition DATETIME, nombre_postes INT, donnees TEXT, "
            "created_by_id INT, created_at DATETIME, updated_at DATETIME)"
        )
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()


def _requete(postes: int = 2) -> BrouillonInterruptionRequest:
    return BrouillonInterruptionRequest(
        feeder_id=7,
        date_apparition=datetime(2026, 12, 3, 9, 41),
        nombre_postes=postes,
        donnees={"feeder_id": 7, "poste_ids": [100, 101], "nature_id": 1},
    )


@pytest.mark.asyncio
async def test_brouillon_partage_dans_la_region_et_purge(db: AsyncSession) -> None:
    cree = await brouillons.creer(db, _requete(), BCC_DAKAR)
    assert (cree.feeder_libelle, cree.service_libelle, cree.saisi_par) == ("YEN", "SDDV", "Awa Ndiaye")
    assert cree.donnees["poste_ids"] == [100, 101]

    # Un collègue du même BCC le voit et peut le reprendre ; le BRC (autre région) non
    assert [b.id for b in await brouillons.lister(db, BCC_DAKAR_2)] == [cree.id]
    assert await brouillons.lister(db, BRC_REGIONS) == []
    with pytest.raises(HTTPException) as exc:
        await brouillons.obtenir(db, cree.id, BRC_REGIONS)
    assert exc.value.status_code == 403
    assert [b.id for b in await brouillons.lister(db, ADMIN_SCR)] == [cree.id]

    modifie = await brouillons.modifier(db, cree.id, _requete(postes=3), BCC_DAKAR_2)
    assert modifie.nombre_postes == 3

    # Créé hier : encore visible (48 h), rien à purger
    await db.execute(
        text("UPDATE brouillons_interruption SET created_at = :d WHERE id = :i"),
        {"d": datetime.now() - timedelta(hours=47), "i": cree.id},
    )
    await db.commit()
    assert [b.id for b in await brouillons.lister(db, BCC_DAKAR)] == [cree.id]
    assert await brouillons.purger(db) == 0

    # Créé il y a plus de 48 h : hors liste, introuvable, purgé
    await db.execute(
        text("UPDATE brouillons_interruption SET created_at = :d WHERE id = :i"),
        {"d": datetime.now() - timedelta(hours=49), "i": cree.id},
    )
    await db.commit()
    assert await brouillons.lister(db, BCC_DAKAR) == []
    with pytest.raises(HTTPException) as exc:
        await brouillons.obtenir(db, cree.id, BCC_DAKAR)
    assert exc.value.status_code == 404
    assert await brouillons.purger(db) == 1


@pytest.mark.asyncio
async def test_brouillon_supprime_a_la_soumission(db: AsyncSession) -> None:
    cree = await brouillons.creer(db, _requete(), BCC_DAKAR)
    await brouillons.supprimer_apres_soumission(db, cree.id, BCC_DAKAR_2)
    await db.commit()
    assert (await db.execute(select(BrouillonInterruption))).first() is None
    # Déjà soumis par un collègue : la création n'échoue pas
    await brouillons.supprimer_apres_soumission(db, cree.id, BCC_DAKAR)


def test_limite_conservation_48h() -> None:
    assert brouillons.limite_conservation(datetime(2026, 12, 3, 9, 41, 12)) == datetime(2026, 12, 1, 9, 41, 12)


def test_brouillon_trop_volumineux_refuse() -> None:
    with pytest.raises(ValueError):
        BrouillonInterruptionRequest(donnees={"observations": "x" * 300_000})


def test_cloture_demande_la_classification() -> None:
    i = Interruption(nature_id=1, cause_id=None, siege_id=3, signalisation_id=None)
    assert interruptions._champs_manquants_cloture(i) == ["cause", "signalisation"]
    complet = Interruption(nature_id=1, cause_id=2, siege_id=3, signalisation_id=4)
    assert interruptions._champs_manquants_cloture(complet) == []


def test_sms_suivi_incident() -> None:
    sms = notification_template_service.render_sms(
        NotificationEventType.INTERRUPTION_SUIVI_INCIDENT, entity_type="interruption", entity_id=42
    )
    assert sms == "[interruption_suivi_incident] Interruption #42 en suivi incident"
    sujet, _ = notification_template_service.render_email(
        NotificationEventType.INTERRUPTION_SUIVI_INCIDENT, entity_type="interruption", entity_id=42
    )
    assert "suivi incident" in sujet


def test_filtre_suivi_incident_sql_server() -> None:
    """SQL Server refuse `IS 1` : le filtre compile en `= 1`."""
    query = interruption_repo._apply_list_filters(
        select(Interruption.id),
        region_id=None,
        service_id=None,
        feeder_id=None,
        nature_id=None,
        ouverture=None,
        statut=None,
        date_debut=None,
        date_fin=None,
        with_order=False,
        suivi_incident=True,
    )
    sql = str(query.compile(dialect=mssql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "suivi_incident = 1" in sql and " IS " not in sql
