"""Dépôt du fichier H2MC : un dossier non inscriptible donne un message clair, pas une erreur 500."""

from pathlib import Path

import pytest

from app.services import base_clients_service as svc


def test_depot_impossible_message_clair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bloquant = tmp_path / "storage"
    bloquant.write_text("pas un dossier")  # storage est un fichier : impossible d'y créer imports/
    monkeypatch.setattr(svc.settings, "rapports_storage_path", str(bloquant / "rapports"))
    with pytest.raises(svc.BaseClientsErreur, match="ne peut pas enregistrer le fichier"):
        svc.lancer_import_fichier(b"PK\x03\x04", 2026, 11)
