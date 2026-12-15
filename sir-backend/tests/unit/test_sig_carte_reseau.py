"""Carte du réseau SIG : tracés des tronçons, fiche complète, requêtes compilées pour SQL Server."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import mssql

from app.repositories import sig_admin_repository as repo
from app.services import sig_admin_service as svc


def test_lignes_trace() -> None:
    trace = json.dumps([[[14.71, -17.31], [14.72, -17.32]], [[14.7, -17.3]]])
    assert svc._lignes(trace) == [[[14.71, -17.31], [14.72, -17.32]]]  # une ligne d'un seul point est ignorée
    assert svc._lignes(None) == [] and svc._lignes("pas du json") == []


@pytest.mark.asyncio
async def test_carte_reseau_compte_les_troncons_sans_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    async def postes(_db, **_k):
        return [SimpleNamespace(id=1, nom="P1", nom_feeder="YEN", station="HANN", categorie="Cabine",
                                source="arcgis", coord_x=240000.0, coord_y=1630000.0)]

    async def troncons(_db, **_k):
        trace = json.dumps([[[14.71, -17.31], [14.72, -17.32]]])
        base = dict(nom_feeder="YEN", nom_troncon=None, nom_noeud_amont="A", nom_noeud_aval="B",
                    type_conducteur="Souterrain", section="240", tension_kv=30, longueur_m=812.5)
        return [SimpleNamespace(id=10, geometrie=trace, **base), SimpleNamespace(id=11, geometrie=None, **base)]

    monkeypatch.setattr(repo, "postes_carte_reseau", postes)
    monkeypatch.setattr(repo, "troncons_carte_reseau", troncons)
    carte = await svc._carte_reseau(None, None, None)  # type: ignore[arg-type]
    assert len(carte.postes) == 1 and 14 < carte.postes[0].latitude < 15
    assert [t.id for t in carte.troncons] == [10] and carte.troncons_sans_trace == 1
    assert carte.troncons[0].longueur_m == 812.5


def test_requetes_carte_sql_server() -> None:
    """Pas de `IS 1` (booléens) dans les requêtes de la carte."""
    from sqlalchemy import select

    from app.models.sig import NoeudSig, TronconSig

    for requete in (
        select(TronconSig.id).where(repo._dernier_chargement(), TronconSig.source == "arcgis"),
        select(NoeudSig.id).where(repo._ACTIF, NoeudSig.source == "arcgis"),
    ):
        sql = str(requete.compile(dialect=mssql.dialect()))
        assert " IS 1" not in sql and "= 1" in sql
