"""Schémas Pydantic — topologie SIG."""

from datetime import datetime

from pydantic import BaseModel, Field


class NoeudSigResponse(BaseModel):
    id: int
    legacy_fid: int
    nom: str | None
    nom_feeder: str | None
    feeder_id: int | None
    station: str | None
    coord_x: float | None
    coord_y: float | None
    categorie: str | None

    model_config = {"from_attributes": True}


class TronconSigResponse(BaseModel):
    id: int
    legacy_id: int
    legacy_fid: int | None
    nom_feeder: str | None
    feeder_id: int | None
    nom_troncon: str | None
    nom_noeud_amont: str | None
    code_noeud_amont: str | None
    nom_noeud_aval: str | None
    code_noeud_aval: str | None
    tension_kv: float | None
    longueur_m: float | None
    date_chargement: datetime | None

    model_config = {"from_attributes": True}


class TronconSigChaineResponse(BaseModel):
    troncon: TronconSigResponse
    chaine_aval: list[TronconSigResponse] = Field(default_factory=list)


# ── Administration → SIG (consultation) ─────────────────────────────────────────


class CategorieSigResponse(BaseModel):
    categorie: str
    nombre: int


class SyntheseSigResponse(BaseModel):
    noeuds: int
    noeuds_localises: int
    noeuds_rattaches: int
    troncons: int
    longueur_km: float
    feeders_sig: int
    feeders_rattaches: int
    stations: int
    dernier_chargement: datetime | None = None
    categories: list[CategorieSigResponse] = Field(default_factory=list)


class StationSigResponse(BaseModel):
    """Station (poste source) du SIG, déduite des nœuds et complétée par PosteSource_SIG."""

    station: str
    nom: str | None = None
    delegation: str | None = None
    region: str | None = None
    noeuds: int
    feeders: int
    feeders_noms: list[str] = Field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None
    poste_source_sirv2: str | None = None


class FeederSigResponse(BaseModel):
    """Départ du SIG (dernier chargement) et son rattachement au référentiel SIRV2."""

    nom_feeder: str
    troncons: int
    longueur_km: float
    tension_kv: float | None = None
    noeuds: int = 0
    noeuds_localises: int = 0
    feeder_id: int | None = None
    feeder_libelle: str | None = None
    poste_source_libelle: str | None = None
    date_chargement: datetime | None = None
    # Table SIG FEEDERS_SIG (si reprise)
    code_sig: str | None = None
    poste_source_sig: str | None = None
    delegation: str | None = None
    categorie_sig: str | None = None
    km_sig: float | None = None
    mise_en_service: str | None = None
    attributs: dict[str, object] | None = None


class TronconSigAdminResponse(BaseModel):
    id: int
    nom_troncon: str | None = None
    nom_feeder: str | None = None
    feeder_id: int | None = None
    nom_noeud_amont: str | None = None
    code_noeud_amont: str | None = None
    nom_noeud_aval: str | None = None
    code_noeud_aval: str | None = None
    tension_kv: float | None = None
    longueur_m: float | None = None
    date_chargement: datetime | None = None
    imat_feeder: str | None = None
    section: str | None = None
    poste_source: str | None = None
    type_conducteur: str | None = None
    delegation: str | None = None
    date_maj: datetime | None = None


class NoeudSigAdminResponse(BaseModel):
    id: int
    legacy_fid: int
    nom: str | None = None
    nom_feeder: str | None = None
    feeder_id: int | None = None
    station: str | None = None
    categorie: str | None = None
    coord_x: float | None = None
    coord_y: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    delegation: str | None = None
    region: str | None = None
    puissance: str | None = None
    famille_poste: str | None = None
    cellule: str | None = None


class Defauts100KmLigne(BaseModel):
    """Défauts (interruptions hors force majeure) rapportés à 100 km de réseau SIG."""

    libelle: str
    detail: str | None = None
    defauts: int
    permanents: int = 0
    longueur_km: float
    defauts_100km: float | None = None
    permanents_100km: float | None = None


class Defauts100KmNature(BaseModel):
    nature: str
    defauts: int
    defauts_100km: float | None = None


class Defauts100KmResponse(BaseModel):
    debut: datetime
    fin: datetime
    global_: Defauts100KmLigne = Field(alias="global")
    par_nature: list[Defauts100KmNature] = Field(default_factory=list)
    par_service: list[Defauts100KmLigne] = Field(default_factory=list)
    par_feeder: list[Defauts100KmLigne] = Field(default_factory=list)
    defauts_sans_longueur: int = 0

    model_config = {"populate_by_name": True}


class PosteCarteSig(BaseModel):
    """Poste SIG localisé sur la carte du réseau."""

    id: int
    nom: str | None = None
    nom_feeder: str | None = None
    station: str | None = None
    categorie: str | None = None
    source: str
    latitude: float
    longitude: float


class TronconCarteSig(BaseModel):
    """Tronçon SIG avec son tracé WGS84 : une liste de [lat, lon] par ligne."""

    id: int
    nom_feeder: str | None = None
    nom_troncon: str | None = None
    nom_noeud_amont: str | None = None
    nom_noeud_aval: str | None = None
    type_conducteur: str | None = None
    section: str | None = None
    tension_kv: float | None = None
    longueur_m: float | None = None
    lignes: list[list[list[float]]]


class CarteReseauSigResponse(BaseModel):
    """Réseau SIG d'un départ, d'une station ou de tout l'export ArcGIS (Dakar)."""

    postes: list[PosteCarteSig]
    troncons: list[TronconCarteSig]
    troncons_sans_trace: int = 0


class FicheSigResponse(BaseModel):
    """Fiche complète d'un poste ou d'un tronçon : tous les attributs de l'export ArcGIS."""

    genre: str
    id: int
    nom: str | None = None
    source: str | None = None
    attributs: dict[str, str]
