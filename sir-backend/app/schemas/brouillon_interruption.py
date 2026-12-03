"""Schémas — brouillons de saisie d'interruption (saisie rapide)."""

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

# Un formulaire de saisie, postes compris, tient largement dans 200 Ko
TAILLE_MAX_DONNEES = 200_000


class BrouillonInterruptionRequest(BaseModel):
    """Valeurs du formulaire, reprises telles quelles à l'ouverture du brouillon."""

    feeder_id: int | None = Field(default=None, ge=1)
    date_apparition: datetime | None = None
    nombre_postes: int = Field(default=0, ge=0, le=500)
    donnees: dict[str, Any]

    @field_validator("donnees")
    @classmethod
    def taille_raisonnable(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value, ensure_ascii=False, default=str)) > TAILLE_MAX_DONNEES:
            raise ValueError("Brouillon trop volumineux")
        return value


class BrouillonInterruptionResponse(BaseModel):
    id: int
    feeder_id: int | None
    feeder_libelle: str | None = None
    service_libelle: str | None = None
    date_apparition: datetime | None
    nombre_postes: int
    donnees: dict[str, Any]
    created_by_id: int
    saisi_par: str | None = None
    created_at: datetime
    updated_at: datetime
