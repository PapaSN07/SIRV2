"""Saisie Régions (30/12/2026) : service d'un feeder sans service, services proposés."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import mssql

from app.repositories import reseau_distribution_repository as reseau_repo
from app.services import interruption_distribution_service as svc


def _feeder(service_id: int | None) -> MagicMock:
    feeder = MagicMock()
    feeder.id = 7
    feeder.is_active = True
    feeder.poste_source_id = 3
    feeder.service_id = service_id
    return feeder


async def test_feeder_sans_service_prend_le_service_de_ses_postes() -> None:
    with (
        patch.object(svc.reseau_repo, "get_feeder", new_callable=AsyncMock, return_value=_feeder(None)),
        patch.object(svc.reseau_repo, "service_majoritaire_postes", new_callable=AsyncMock, return_value=42),
        patch.object(svc.reseau_repo, "get_service", new_callable=AsyncMock, return_value=MagicMock(is_active=True)),
        patch.object(svc, "_ensure_service_in_write_scope", new_callable=AsyncMock),
        patch.object(svc, "_region_de_saisie", new_callable=AsyncMock, return_value=2),
    ):
        reseau = await svc._resoudre_reseau(
            AsyncMock(), MagicMock(), poste_source_id=3, feeder_id=7, sous_feeder_id=None, service_id=None,
            region_demandee=None,
        )
    assert reseau.service_id == 42


async def test_feeder_et_postes_sans_service_demande_le_service() -> None:
    with (
        patch.object(svc.reseau_repo, "get_feeder", new_callable=AsyncMock, return_value=_feeder(None)),
        patch.object(svc.reseau_repo, "service_majoritaire_postes", new_callable=AsyncMock, return_value=None),
        pytest.raises(HTTPException) as exc,
    ):
        await svc._resoudre_reseau(
            AsyncMock(), MagicMock(), poste_source_id=3, feeder_id=7, sous_feeder_id=None, service_id=None,
            region_demandee=None,
        )
    assert exc.value.status_code == 422


async def test_service_choisi_garde_la_main() -> None:
    majoritaire = AsyncMock(return_value=42)
    with (
        patch.object(svc.reseau_repo, "get_feeder", new_callable=AsyncMock, return_value=_feeder(None)),
        patch.object(svc.reseau_repo, "service_majoritaire_postes", majoritaire),
        patch.object(svc.reseau_repo, "get_service", new_callable=AsyncMock, return_value=MagicMock(is_active=True)),
        patch.object(svc, "_ensure_service_in_write_scope", new_callable=AsyncMock),
        patch.object(svc, "_region_de_saisie", new_callable=AsyncMock, return_value=2),
    ):
        reseau = await svc._resoudre_reseau(
            AsyncMock(), MagicMock(), poste_source_id=3, feeder_id=7, sous_feeder_id=None, service_id=9,
            region_demandee=None,
        )
    assert reseau.service_id == 9
    majoritaire.assert_not_awaited()


async def test_requetes_compilees_sql_server() -> None:
    """GROUP BY sur la colonne elle-même ; sous-requêtes IN hors agrégat (règles SQL Server)."""
    db = AsyncMock()
    await reseau_repo.service_majoritaire_postes(db, 7)
    sql = str(db.scalar.await_args.args[0].compile(dialect=mssql.dialect()))
    assert "GROUP BY dbo.postes.service_id" in sql
