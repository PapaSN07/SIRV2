"""Schéma unifilaire : départ d'un feeder (libellé de départ, sinon poste source) — 30/12/2026."""

from app.services.schema_unifilaire_graphe import Graphe, normaliser_nom, point_de_depart


def _graphe(**extra: object) -> Graphe:
    return Graphe.depuis_json({"coords": [[0, 0]], "aretes": [], "postes": [0], **extra})


def test_normaliser_nom() -> None:
    assert normaliser_nom("MEDINA 30 kV") == "MEDINA"
    assert normaliser_nom("Médina") == "MEDINA"
    assert normaliser_nom("GRAND DAKAR - 30 KV") == "GRAND DAKAR"
    assert normaliser_nom("Poste source 90/30 kV BEL AIR") == "POSTE SOURCE BEL AIR"


def test_libelle_de_depart_prioritaire() -> None:
    g = _graphe(
        sources=[["BEL AIR", 3429, 3060]],
        departs=[["MEDINA 30 kV", 3250, 3020, 3350, 3040], ["CFAO", 3440, 2900, 3460, 3000]],
    )
    assert point_de_depart(g, "MEDINA", "BEL AIR") == (3300, 3030)
    assert point_de_depart(g, "CFAO 30KV", "BEL AIR") == (3450, 2950)


def test_poste_source_a_defaut() -> None:
    g = _graphe(sources=[["BEL AIR", 3429, 3060], ["HANN", 3386, 1743]], departs=[["CFAO", 0, 0, 1, 1]])
    assert point_de_depart(g, "SOBOA", "C3 HANN") == (3386, 1743)


def test_ancien_import_sans_reperes() -> None:
    assert point_de_depart(_graphe(), "MEDINA", "BEL AIR") is None
