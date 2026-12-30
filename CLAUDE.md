# CLAUDE.md — SIRV2 · SIR (Système d'Information Réseau) · SENELEC

> Fichier lu automatiquement par Claude Code à chaque session.
> Référence complète : [docs/CLAUDE_COWORK.md](docs/CLAUDE_COWORK.md) | Backlog : [docs/BACKLOG.md](docs/BACKLOG.md) | Sprint en cours : [docs/TODO.md](docs/TODO.md) | Agents et portes de contrôle : [docs/WORKFLOW_AGENTS.md](docs/WORKFLOW_AGENTS.md)

---

## Contexte projet

Migration de **SIR** (Système d'Information Réseau SENELEC) : WebDev + HFSQL → **FastAPI + SQL Server + Redis + Angular**.

Domaines : interruptions réseau électrique (MT/BT distribution + HTB transport), indicateurs SAIFI/SAIDI/END, rapports CRSE, NAPT, notifications SMS/Email.

Référence indicateurs (formules, endpoints, RBAC) : [docs/indicateurs_sirv2.md](docs/indicateurs_sirv2.md).

Répertoires cibles : `sir-backend/` (FastAPI) et `sir-frontend/` (Angular 17+).

---

## Règles absolues — ne jamais enfreindre

### Sécurité
- `password_hash` bcrypt uniquement — jamais de mot de passe en clair, jamais dans les logs ni les réponses API
- Auth JWT sur tous les endpoints sauf `POST /api/v1/auth/login` et `POST /api/v1/auth/refresh`
- Vérification RBAC en **double** : décorateur `@require_permission` sur le router **ET** clause `WHERE service_id = :uid` dans la requête SQL

### Schéma base de données
- Alembic pour tout changement de schéma — zéro DDL manuel
- Jamais `SELECT *` — colonnes explicites toujours
- `DATETIME2` pour toutes les dates/heures — jamais deux colonnes séparées `date` + `heure`
- FK obligatoires — jamais de nom en VARCHAR à la place d'un ID

### Architecture
- Logique métier dans `services/` uniquement — jamais dans les routers
- Accès DB dans `repositories/` uniquement — les services n'appellent pas SQLAlchemy directement
- Calculs lourds (SAIFI/SAIDI 12 mois, génération rapports) via **Celery** — jamais synchrone dans un endpoint
- Schéma de réponse Pydantic explicite sur chaque endpoint — jamais `dict` générique

---

## RBAC — Périmètres

| Rôle | Peut créer/modifier | Périmètre de lecture | Peut valider |
|---|---|---|---|
| `BCC` | interruptions distribution | son `service_id` uniquement | non |
| `BRC` | — | sa `region_id` | non |
| `DISPATCHER` | interruptions transport | transport uniquement | non |
| `ADMIN_SCR` | distribution national | distribution uniquement (**pas transport**) | oui (distribution) |
| `ADMIN_DISPATCHING` | transport national | transport uniquement | oui (transport) |
| `ADMIN_SAQS` | — | tout, **lecture seule** | oui (tous) |
| `SUPERVISEUR` | — | son service | oui (son service) |

---

## Ne pas implémenter sans validation SENELEC

| Sujet | Raison du blocage |
|---|---|
| Formules de pondération END (CRSE) | Règles exactes non confirmées par l'équipe SENELEC |
| Format des rapports réglementaires | À fournir par l'équipe SAQS |
| Scripts ETL sur données réelles | Tester sur dump HFSQL avant toute exécution |

---

## Stack technique

### Backend (`sir-backend/`)
- Python 3.12 · FastAPI 0.115+ · SQLAlchemy 2.0 async · Pydantic v2 · Alembic 1.13+
- Auth : JWT HS256 (`python-jose`), bcrypt (`passlib`), blacklist JTI dans Redis
- Driver SQL Server : `aioodbc` + ODBC Driver 17/18 (async)
- Workers : Celery 5.x, broker `redis://localhost:6379/1`, results `redis://localhost:6379/2`
- Exports : `openpyxl` (Excel), `reportlab` (PDF)

### Frontend (`sir-frontend/`)
- Angular 17+ · TypeScript 5.x · Angular Material 17+ · RxJS 7 · composants standalone + signals (pas de NgRx)
- Lazy loading obligatoire sur toutes les routes `features/` (`loadComponent`)
- `RoleGuard` sur toutes les routes sensibles

### Infrastructure
- SQL Server 2019+ · Redis 7+ · Docker Compose

---

## Conventions de code

### Python
- `snake_case` partout : variables, fonctions, fichiers, colonnes DB
- Type hints obligatoires sur toutes les fonctions
- `async/await` partout — zéro opération synchrone bloquante
- Réponse enveloppée : `{"status": "success"|"error", "data": ..., "error": null}`

### Endpoints REST
- URLs noms pluriels, versionnées : `GET /api/v1/interruptions/distribution`
- Routes statiques déclarées **avant** les routes dynamiques (`/by-date/` avant `/{id}`)
- Listes paginées : `?page=1&size=20` → réponse avec `total`, `page`, `size`, `items`

### TypeScript
- `camelCase` variables/fonctions · `PascalCase` classes/interfaces
- Interfaces pour tous les modèles — zéro `any`
- Services Angular pour tous les appels HTTP — jamais `HttpClient` dans les composants
- Lire le schéma Pydantic backend avant de coder un service frontend

---

## Redis — Clés et TTL

| Clé | Usage | TTL |
|---|---|---|
| `indicateurs:{type}:{region_id}:{annee}:{mois}` | Cache END/SAIFI/SAIDI | 1h |
| `jwt:blacklist:{jti}` | Tokens révoqués | durée restante du token |
| `referentiel:{ressource}` | Causes, sièges, signalisations | 24h |
| `ratelimit:{user_id}` | Rate limiting | 1 min glissante |

Pattern : lire Redis → miss → calculer DB → écrire Redis → retourner.

---

## Authentification JWT

- Access token : TTL 30 min · Refresh token : TTL 7 jours (cookie HttpOnly)
- Logout : JTI ajouté à la blacklist Redis avec TTL = durée restante
- Première connexion : `premiere_connexion = True` → forcer changement de mot de passe

---

## Décisions structurantes

| Date | Décision | Statut |
|---|---|---|
| Juin 2026 | Stack FastAPI + SQL Server 2019+ + Redis 7 + Angular 17+ | Validé |
| Juin 2026 | Table `interruptions` unifiée, discriminant `type_direction` | Validé |
| Juin 2026 | Référentiels unifiés — une seule table `causes` avec `type_reseau` | Validé |
| Juin 2026 | Scope RBAC dans `user_roles.scope_service_id` | Validé |
| Juin 2026 | Mode de migration Big Bang vs Progressif | **En attente** |
| 27/10/2026 | Renvoi en correction et dévalidation : Admin SCR (distribution) / Admin Dispatching (transport), motif obligatoire | Validé |
| 27/10/2026 | Une même personne peut saisir et valider une interruption | Validé |
| 27/10/2026 | Archivage (gel) des interruptions validées du mois après le rapport mensuel CRSE | Validé |
| 27/10/2026 | Alertes : en cours > 24 h, clôturée non validée > 24 h | Validé |
| 27/10/2026 | Aucune étape terrain obligatoire avant clôture (le BCC contrôle à distance) | Validé |
| 27/10/2026 | Rapports envoyés par e-mail aux destinataires de Notifications : hebdomadaire le lundi 8 h, mensuel le 1er à 8 h (heure de Dakar) | Remplacé le 29/10 (hebdo) |
| 29/10/2026 | Rapport hebdomadaire d'exploitation DD (modèle « Rapport Hebdo DD » + « TB suivi qualité HTA ») : semaine samedi → vendredi, envoi samedi 8 h, national, Word + Excel + PDF, textes générés automatiquement, partie BT retirée (données hors SIR) — voir `docs/rapport_hebdo_dd.md` | Validé |
| 29/10/2026 | SMS : web service SOAP SENELEC `OSPWebService` (10.101.2.86:8080), méthode `sendOneSignedSMS` (signature `SMS_GATEWAY_SIGNATURE`) — un appel par destinataire ; WSDL lu au premier envoi (`app/services/sms_gateway.py`), test : `python -m scripts.test_sms` | Validé |
| 30/10/2026 | Répertoire SMS SIR v1 (GroupeEnvoi, Destinataire, Repertoire) repris dans `groupes_envoi` / `destinataires` / `destinataire_groupes` (une personne, plusieurs groupes ; un SMS par numéro) via `scripts/migration/import_repertoire_sms.py` ; destinataires repris **sans service** : envois manuels uniquement, pas de SMS automatiques — voir `docs/sms_repertoire.md` | Validé |
| 30/10/2026 | Base clients SAIFI/SAIDI : contrats par UR lus chaque jour à 7 h (**remplacé le 19/11 : le 1er du mois à 0 h**) dans `BI_ODS.dbo.CONTRATS_PAR_AGENCE_UR` (SRV-ASREPORTS, SSIS ; `BI_ODS_ODBC`), fichier H2MC en secours ; clients d'un poste = Σ contrats de ses UR (UR partagée = 1/n) ; lien poste ↔ UR proposé par les chefs d'unité BCC / BRC, validé par le BRC (ou Admin SCR / SAQS) — page Indicateurs → Base clients → Atelier clients | Validé |
| 02/11/2026 | Région d'exploitation portée par l'interruption (`interruptions.region_id`) : Dakar (BCC) ou Régions (BRC), celle de son service (SDDV, SDPG, SDRBD → Dakar, services régionaux → Régions), le poste source seulement à défaut de service (sa région n'est pas fiable dans SIRV2) ; certains départs SDRBD touchent les Régions (exception à préciser départ par départ) ; la colonne `regions` de SIR v1 n'est pas fiable et n'est pas reprise ; un BCC ne saisit que Dakar, un BRC que Régions ; périmètre BCC / BRC, indicateurs, pilotage et rapports filtrent sur cette région (`app/repositories/perimetre.py`), la base clients par région sur les services représentatifs DD (Dakar) et BRC (Régions) | Validé |
| 06/11/2026 | Rapport mensuel distribution = modèle « Analyse succincte statistiques exploitation distribution » (PR3-INS-108-a) + indicateurs DD : HTA seulement, Dakar / Régions, Word + Excel + PDF, cibles par service à fournir — voir `docs/rapport_mensuel_dd.md` ; écran : transport masqué, rapports Journalier / Hebdomadaire simple / Mensuel transport retirés, accueil jour / mois / année | Validé |
| 17/11/2026 | Matrice rôles × modules (Administration → Rôles et droits) : droits `admin_roles:read/update` (Admin SCR modifie ; un admin ne modifie ni SUPERADMIN ni ses propres rôles et n'attribue pas `admin_roles`) ; rôles créés = accès par permission (`data.permission` des routes), rôles SIRV2 non renommables ni désactivables ; objectifs annuels saisis dans Administration → Objectifs ; utilisateurs ajoutés depuis l'annuaire AD (mot de passe Windows) ; charte graphique alignée sur « Suivi incidents SIR » (marine #262051, violet #5B2A9E, magenta #E6007E, Poppins/Inter) | Validé |
| 28/10/2026 | SAIFI/SAIDI = formule Power BI SENELEC (clients estimés des postes, SAIDI en heures, base NombreClientMois du mois de la dernière apparition, sans exclusion) — voir `docs/indicateurs_sirv2.md` | Remplacé le 19/11 (règle des 5 min) |
| 19/11/2026 | Base clients BI_ODS : photo automatique le 1er de chaque mois à 0 h (heure de Dakar) pour le mois qui vient de se terminer, synchronisation manuelle possible à tout moment (mois précédent ou en cours, Indicateurs → Base clients) ; un mois sans photo (mois en cours) prend la base du dernier mois connu | Validé |
| 19/11/2026 | Saisie distribution : service proposé par le feeder et modifiable après confirmation (départ partagé, ex. YEN ; la région suit le service), tension reprise du feeder, réseau modifiable tant que l'interruption est en cours, postes d'autres feeders cochables ; fiche et modification : postes impactés, réseau, classification, clôture, workflow en bas ; liste et export Excel : colonnes et ordre de la liste SIR v1 (kW, kWh, saisisseur, interpellation / arrivée PDM, « à modifier ») | Validé |
| 20/11/2026 | Schémas unifilaires AutoCAD (PDF) affichés dans SIRV2, postes cliquables ; choix de deux postes → postes entre les deux (chemin et antennes cochés, dérivations proposées) ajoutés aux postes impactés ; import par script sur le poste ETL (`scripts/migration/import_schema_unifilaire.py`, PyMuPDF), association manuelle par l'Admin SCR — voir `docs/schemas_unifilaires.md` | Validé |
| 19/11/2026 | SAIFI/SAIDI : interruptions de 5 minutes ou moins exclues (outil SAIFI-SAIDI, IEEE 1366) ; base clients BI_ODS répartie Dakar / Régions par le code délégation des contrats (DC…, DGC → Dakar ; DR… → Régions) | Validé |
| 23/11/2026 | Rapprochement Schéma / SIG / SIR (suggestion du chef de service) : par poste du schéma, nœud SIG et poste SIR ou décision « Inactif » / « À créer » ; « À créer » = recherche assistée (poste source, feeder, poste) puis validation ou rejet par l'Admin SCR (poste créé dans SIR et relié) ; rapprochement par Admin SCR, BCC, BRC — voir `docs/schemas_unifilaires.md` ; saisie distribution : champs Région et Type d'interruption retirés (région déduite du service, programmée déduite de la nature « coupure / travaux ») ; catégories SIG regroupées sans casse (MIXTE / mixte) | Validé |
| 25/11/2026 | SIG Dakar HTA mis à jour depuis l'export ArcGIS validé (« DAKAR HTA.mxd.kmz » : 2 998 postes, 3 323 tronçons) : `noeuds_sig` / `troncons_sig` avec `source` (sir_v1 / arcgis) et `global_id`, nœud SIR v1 du même poste (même nom, < 2 km) mis hors service (`est_actif = 0`), tronçons ArcGIS = dernier chargement de leur départ ; import `scripts/migration/import_sig_arcgis.py` (simulation, puis `--execute`) | Validé |
| 26/11/2026 | Correction des feeders des postes SIR : la base ITD (IndicateursTransportDistribution, `Postes_HTA.IDFeeder` → `Feeders`) fait foi, confirmée par le texte SIR v1 et les interruptions ; quand les trois manquent, recensement terrain (`Recensement_Postes.FeederDMS`, à défaut liste des exploitants) ; le SIG n'entre pas dans la décision — `scripts/migration/corriger_feeders_postes.py` ; SIG Dakar = KMZ ArcGIS + Excel « POSTES DAKAR » (unité d'exploitation) | Validé |
| 03/12/2026 | Saisie rapide d'interruption distribution en une seule fenêtre (`/interruptions/distribution/nouveau`) : départ et feeder, postes impactés (« jusqu'au poste impacté », + tronçon pour les postes en T, schéma unifilaire, liste cochable), nature, date et heure du moment ; au moins un poste impacté ; cause, siège, signalisation facultatifs à l'ouverture, exigés à la clôture ; bouton « Brouillon » = brouillon serveur (`brouillons_interruption`) visible par le périmètre dans l'onglet « Brouillons » de la liste, supprimé 48 h après sa création (15/12/2026 ; purge chaque heure) ; case « Suivi incident » (`interruptions.suivi_incident`) cochable par le saisisseur ou le validateur jusqu'à la validation : filtre de liste et alerte SMS / e-mail aux destinataires du service ; workflow opérationnel affiché pour les défauts permanents seulement ; dates proposées à l'instant présent (apparition, étapes, remise) | Validé |
| 30/12/2026 | Menu : « Référentiels » entrée propre du menu latéral (`/referentiels`, ancienne adresse redirigée), « Utilisateurs » onglet de l'Administration seulement, « Administration » ouvre le premier onglet autorisé ; saisie Régions : postes impactés facultatifs (saisie et clôture, interruption de région REGIONS), service = celui du feeder, sinon le plus fréquent de ses postes, sinon choisi par l'opérateur (liste des services étendue aux services des postes et des interruptions) ; schéma unifilaire à la saisie : ouvert sur le premier poste du feeder (le plus proche de son libellé de départ, sinon de son poste source dessiné), proposé comme début de section — repères lus à l'import (graphe v2 : réimporter les schémas) | Validé |

---

## Gestion des erreurs rencontrées

Quand Claude rencontre une erreur en travaillant sur ce projet :

1. **Corriger** l'erreur immédiatement dans le code
2. **Documenter** dans la section ci-dessous : ce qui s'est passé, pourquoi, et la règle à retenir
3. **Proposer** si nécessaire une mise à jour du `CLAUDE.md` global (`~/.claude/CLAUDE.md`) si l'erreur est générique et peut survenir sur d'autres projets

### Erreurs documentées

<!-- Format : ### [Date] — [Titre court]
**Contexte** : où / dans quel fichier
**Erreur** : ce qui s'est passé
**Correction** : ce qui a été changé
**Règle** : la règle à appliquer à l'avenir
-->

### 26/10/2026 — Audit : erreurs corrigées (branche fix/audit-securite)
**Contexte** : audit complet du dépôt.
**Erreurs** : SECRET_KEY d'exemple dans les .env ; `update()` du repository référentiel masquant `sqlalchemy.update` ; import FIS sans périmètre ni workflow ; SSE diffusant tous les événements à tous ; LDAP synchrone et en clair ; aucune limite de tentatives au login.
**Règles** : voir la section « Règles apprises » de `.claude/agents/sir-backend.md` et `sir-frontend.md`.

### 26/10/2026 — Worker Celery, image Docker frontend, signaux Angular
**Contexte** : `app/workers/tasks/*`, `sir-frontend/Dockerfile`, `dashboard.component.ts`.
**Erreurs** : les tâches Celery (un `asyncio.run()` par tâche) partageaient le pool de connexions de l'API ; l'image Docker copiait `/dist` alors que le builder Angular `application` écrit dans `/dist/browser` (site introuvable) ; un `effect()` écrivait un signal sans `allowSignalWrites` (NG0600, toast temps réel jamais affiché) ; nginx limitait les envois à 1 Mo (import FIS refusé).
**Règles** : tâche Celery → `app.workers.db.WorkerSessionLocal` (NullPool), jamais `app.core.database` ; tout `effect()` qui écrit un signal déclare `{ allowSignalWrites: true }` ; tester l'image de production (build + nginx) et pas seulement `ng serve`.

### 27/10/2026 — Booléens SQL Server (`IS 1`) et messages d'erreur HTTP
**Contexte** : Assistant (`/api/v1/assistant/risk`) en erreur 500 sur SQL Server ; tests verts car SQLite accepte `IS 1`.
**Erreur** : `colonne.is_(True)` est compilé en `colonne IS 1` par le dialecte mssql → « Syntaxe incorrecte vers '1' ». Côté écran, le message brut « Http failure response for … » s'affichait.
**Règles** : écrire `colonne == true()` (import `from sqlalchemy import true`), jamais `.is_(True)` / `.is_(False)` — un test (`tests/unit/test_sql_server_booleens.py`) le vérifie ; l'intercepteur `error.interceptor.ts` remplace `err.message` par un message français (texte métier de l'API ou message selon le code HTTP).

### 27/10/2026 — Statut « archive » exclu des indicateurs
**Contexte** : mise en service du statut Archivée (gel après le rapport CRSE).
**Erreur** : le pilotage filtrait `statut != 'archive'` et SAIFI/SAIDI ne prenaient que `statut == 'valide'` : archiver un mois l'aurait fait disparaître des indicateurs.
**Règle** : une interruption archivée reste validée ; filtrer avec `STATUTS_CLOTURES` / `STATUTS_VALIDES` (`app/models/interruptions.py`), jamais avec une liste de statuts écrite à la main.

### 28/10/2026 — « Connection is busy » et coupure TCP 10054 (SQL Server)
**Contexte** : `scripts/recalcul_saifi_saidi.py` arrêté au premier mois contenant des interruptions ; login en 500 après le redémarrage du conteneur `db`.
**Erreurs** : sans MARS, pyodbc refuse une requête tant que la précédente garde des résultats ouverts (`HY000 Connection is busy`) ; le script réutilisait une seule session, donc une erreur arrêtait tout. Le 10054 venait d'une connexion du pool coupée par le redémarrage de SQL Server.
**Règles** : les moteurs passent par `app.core.db_url.url_sql_server()` (ajoute `MARS_Connection=yes`, test `tests/unit/test_db_url.py`) ; un script de recalcul en masse ouvre une session par unité de travail et continue après une erreur ; après un redémarrage de `db`, redémarrer `api` et `worker`.

### 28/10/2026 — SAIFI/SAIDI à 0 au tableau de bord
**Contexte** : après l'import NombreClientMois et le recalcul, SAIFI/SAIDI restaient à 0 (cartes et évolution 12 mois).
**Erreur** : le tableau de bord agrégeait la table `saifi_saidi` calculée service par service. La base clients HFSQL est portée par un service représentatif de la région, les interruptions par chaque service : numérateur et dénominateur ne se rencontraient jamais (0).
**Règle** : SAIFI/SAIDI d'un périmètre = `saifi_saidi_service.calculer_perimetre` (sommes sur tous les services du périmètre), jamais une moyenne de valeurs par service.

### 28/10/2026 — Dépassement INT SQL Server (8115) sur les sommes de clients
**Contexte** : tableau de bord et pilotage sans données après le passage au calcul SAIFI/SAIDI par périmètre.
**Erreur** : `SUM(nombre_clients)` et `clients × durée` sur une année nationale dépassent 2 147 483 647 → « dépassement arithmétique … type int ». En plus, chaque mois de l'historique regroupait toute la table `poste_interruptions`.
**Règles** : caster en `BigInteger` avant `SUM` et en `Float` avant un produit (`pilotage_repository._clients_poste`, `_sommes_clients`) ; joindre directement les postes des interruptions filtrées plutôt qu'une sous-requête groupée sur toute la table ; historique = une requête groupée par mois (`saifi_saidi_service.serie_perimetre`).

### 28/10/2026 — Durées migrées fausses (SAIDI 5 942 h au lieu de ~0,4)
**Contexte** : comparaison mai 2026 SIRV2 / HFSQL (`scripts/migration/diag_saifi_saidi.py`) : clients identiques, 1 571 durées sur 2 659 aberrantes (8 333 h au lieu de 0,08 h).
**Erreur** : la migration lisait `DureeInterruption` (durée WinDev, autre unité) comme des minutes.
**Règles** : la durée migrée vient de `dureeHeure` (heures, colonne de Power BI), sinon des dates (`transforms.dates.duree_minutes_interruption`) ; correction des données : `scripts/migration/backfill_duree_interruptions.py` ; toujours rapprocher un indicateur de Power BI interruption par interruption avant de conclure sur la formule.

### 30/10/2026 — Login 500 puis 401 : API recréée sur la base locale au lieu de srv-bddomtech
**Contexte** : après l'ajout des variables SMS, `docker compose up -d api worker` (sans les fichiers SENELEC) a recréé l'API avec `.env` → base locale `db/SIR` (schéma ancien, 6 comptes de test) au lieu de `srv-bddomtech/SIRV2`.
**Erreurs** : colonne `direction_source_id` introuvable (500), puis compte inconnu (401), puis blocage anti-brute-force (429). En plus, un espace en fin d'identifiant faisait échouer la connexion.
**Règles** : sur le poste SENELEC, toute commande `docker compose` sur api/worker passe par `--env-file .env.docker-senelec -f docker-compose.yml -f docker-compose.override.yml -f docker-compose.senelec.yml` (ou `make up-senelec`) ; une nouvelle variable d'environnement s'ajoute dans `.env.senelec` **et** dans `scripts/build-docker-senelec-env.ps1` ; `restart` ne relit pas les fichiers d'environnement (`up -d` les relit) ; avant toute consigne Docker, vérifier la base visée (`make_url(settings.database_url)`) ; l'identifiant de connexion est nettoyé des espaces (`LoginRequest`).

### 30/10/2026 — Base clients : 500 sur SQL Server (sous-requête dans un agrégat)
**Contexte** : page Indicateurs → Base clients (`GET /clients/contrats`) en « Erreur interne du serveur » ; tests verts sous SQLite.
**Erreur** : `SUM(CASE WHEN unite_releve IN (SELECT …) …)` — SQL Server refuse une sous-requête dans une fonction d'agrégat (erreur 130), SQLite l'accepte.
**Règles** : dans un `SUM` / `COUNT`, jamais de `IN (SELECT …)` ni de sous-requête : faire une `LEFT JOIN` sur la sous-requête et tester la colonne jointe ; une requête agrégée nouvelle reçoit un test compilé avec `sqlalchemy.dialects.mssql` (`tests/unit/test_base_clients_sql_server.py`).

### 02/11/2026 — Rattrapage juin → novembre : extraction transport et code 0xC0000005
**Contexte** : `scripts/migration/delta_periode.py --execute` (reprise SIR v1 depuis le 01/06/2026).
**Erreurs** : la liste ETL d'`InterruptionsTransport` demandait `idservice` / `idfeeder`, absentes de la table HFSQL (« Rubrique inconnue ») ; `EnergieND` est vide dans SIR v1 ; les scripts finissaient leur travail puis Python sortait en 3221225477 (0xC0000005, pilote ODBC HFSQL au déchargement), ce qui arrêtait l'enchaînement.
**Règles** : `hfsql_schema.get_table_columns` retire du SELECT les colonnes absentes de la table réelle ; un script de migration se termine par `scripts.migration._bootstrap.terminer(main())` (sortie directe, sans finalisation) ; le transport est repris seulement avec `--avec-transport` (en attente au 02/11/2026).

### 02/11/2026 — Base clients BI_ODS : 59 115 clients en novembre au lieu de 2,6 millions
**Contexte** : première synchronisation BI_ODS (novembre 2026), visible dans le tableau d'état de `delta_periode.py`.
**Erreur** : les contrats d'une agence étaient rattachés au premier service de l'agence ; la plupart des agences n'ont pas de service propre dans SIRV2 (SIR v1 rattache ses lignes régionales à un service représentatif par région) : leurs contrats étaient perdus.
**Règle** : `clients_repository.services_par_agence` = service de l'agence, sinon service représentatif de la région (le plus chargé dans `nombre_client_mois`, à défaut le premier de la région) ; contrôler le total national de `nombre_client_mois` après chaque changement de source (~2,6 millions en 2026).

### 02/11/2026 — END migrées 1 000 fois trop grandes (ENDD SIR v1 en kWh)
**Contexte** : `scripts/migration/diag_interruptions_end.py` (juin → octobre 2026) : nombres et END identiques entre SIR v1 et SIRV2, mais ENDD / (puissance MW × durée h) = 1 000 sur 20 127 interruptions.
**Erreur** : ENDD de SIR v1 est en kWh ; la reprise le recopiait dans `end_mwh` / `energie_non_fournie_mwh` (MWh), alors qu'elle convertissait bien la puissance (kW → MW). Les écrans et rapports multiplient `end_mwh` par 1 000 pour afficher des kWh : END migrées 1 000 fois trop grandes.
**Règles** : à la reprise, ENDD ÷ 1000 (`loaders/interruptions._kwh_vers_mwh`) ; correction des données : `scripts/migration/backfill_end_unite.py` (recalcul depuis SIR v1, relançable) ; toute grandeur reprise est contrôlée par sa cohérence physique (END ≈ P × t) et pas seulement par égalité des totaux.

### 02/11/2026 — Toutes les interruptions rangées dans « Dakar »
**Contexte** : `scripts/migration/probe_regions.py` : SIR v1 compte 11 373 interruptions Dakar et 22 602 Régions en 2026 ; SIRV2 les rangeait toutes dans Dakar.
**Erreur** : SIRV2 déduisait la région du service (`services.region_id`, tous à Dakar), alors que dans SIR v1 la région est un attribut de l'interruption et que chaque service travaille dans les deux régions. Vues régionales fausses, BRC sans aucune interruption.
**Règles** : la région d'une interruption est `interruptions.region_id`, fixée par son départ (`interruption_distribution_repository.region_du_depart` : service, sinon poste source — la région des postes sources de SIRV2 rangeait DRS, SDRCO1… à Dakar ; services rattachés à leur région par la migration c9d0e1f2a3b4) ; un calcul régional passe par `indicateurs_service._load_service_ids` qui pose la région (`perimetre.definir_region`) et les requêtes filtrent avec `interruptions_du_perimetre` / `clients_du_perimetre` ; reprise : `backfill_interruption_region.py` et loader (même règle). La colonne `regions` de SIR v1 n'est pas fiable (6 471 interruptions SDDV de 2026 en « Régions »).

### 04/11/2026 — SMS « envoyé » sans être parti, échec sur coupure passagère
**Contexte** : SMS affichés « envoyé » dans SIRV2 mais jamais reçus ; un SMS de test en échec « WSDL introuvable » alors que la passerelle répondait une minute après.
**Erreurs** : sans `SMS_GATEWAY_URL` / `SMS_GATEWAY_WSDL` dans le conteneur, `sms_service` simulait l'envoi et marquait le SMS « envoye » ; une seule tentative, donc une coupure réseau d'un instant faisait échouer le SMS.
**Règles** : passerelle absente → statut « echec » avec motif, jamais « envoye » ; « envoye » = accepté par Orange (code 200 + `message_id`) ; nouvel essai seulement quand rien n'est parti (WSDL illisible, `ConnectError` / `ConnectTimeout`), jamais après un POST parti (doublon) ; contrôle : `python -m scripts.diag_sms <numéro>` et `python -m scripts.test_sms <numéro>` **dans le worker** (c'est lui qui envoie).

### 10/11/2026 — Noms d'icônes affichés en texte (« visibility ») sur le serveur
**Contexte** : application déployée sur `srv-applisnlcprod` (servie par `ng serve`, sans compression).
**Erreur** : la police Material Symbols complète (4 Mo, tous les axes variables) était chargée en `font-display: block` ; tant qu'elle n'arrive pas, le navigateur affiche le nom de l'icône en texte.
**Règles** : icônes = police réduite aux icônes du code, `src/assets/fonts/sir-icones.woff2` (~20 Ko), déclarée dans `styles.scss` ; une icône ajoutée au code → `python scripts/generer-icones.py` (sir-frontend), contrôle `npm run verifier-icones` (lancé par la CI avant le build).

### 17/11/2026 — Icônes « assessment », « expand_more » toujours affichées en texte
**Contexte** : refonte graphique de l'administration (charte du tableau de bord « Suivi incidents SIR »).
**Erreur** : la liste des noms d'icônes venait de `material-symbols/index.d.ts`, qui ne contient pas les anciens noms (alias) encore reconnus par la police (`assessment`, `expand_more`…) : ces icônes n'entraient pas dans la police réduite et le contrôle ne les signalait pas (menu Rapports, bouton Exporter).
**Règles** : la liste des noms vient de la police elle-même, alias compris (`scripts/noms-icones.json`, écrit par `python scripts/generer-icones.py`) ; après tout ajout d'icône, régénérer puis `npm run verifier-icones` ; contrôler les écrans sur une capture du build, pas seulement la compilation.

### 19/11/2026 — API bloquée (page blanche) par la requête « dernier chargement SIG »
**Contexte** : rubrique Administration → SIG et pilotage (longueur réseau) ; page blanche, `vite http proxy error /api/v1/auth/me ECONNRESET` ; ensuite lenteurs générales et rubrique SIG vide.
**Erreurs** : le filtre « dernier chargement » des tronçons SIG recalculait `MAX(date_chargement)` à chaque requête (d'abord ligne par ligne) sur ~480 000 tronçons ; quelques appels simultanés occupaient toutes les connexions du pool et l'API ne répondait plus, même à `/auth/me`. En plus, `echo` SQLAlchemy était actif sur le serveur (`ENVIRONMENT=development`) : chaque requête et ses paramètres étaient journalisés.
**Règles** : un état dérivé coûteux d'une grande table est calculé à l'import et stocké/indexé (`troncons_sig.est_dernier`, migration 2c3d4e5f6a7b, recalcul `sig_admin_repository.RECALCUL_DERNIER_CHARGEMENT` dans les scripts SIG) ; les écrans de consultation SIG passent par un cache Redis `sig:*` (6 h) ; journal SQL seulement avec `SQL_ECHO=true` (diagnostic ponctuel) ; page blanche → regarder d'abord si l'API répond (`dcs logs api`).

### 19/11/2026 — Base clients BI_ODS de novembre entièrement rangée à Dakar
**Contexte** : comparaison SAIFI/SAIDI SIRV2 / outil bureau SAIFI-SAIDI ; `nombre_client_mois` de novembre : 2 637 299 clients sur DD (Dakar), aucun sur BRC (Régions).
**Erreur** : `services_par_agence` choisissait le représentant d'après la région des délégations SIRV2, toutes rangées à Dakar. Les SAIFI/SAIDI de novembre étaient divisés par la base nationale côté Dakar et sans base côté Régions. En plus, SIRV2 comptait les interruptions de 5 minutes ou moins (SAIFI août Dakar 7,7 au lieu de 1,0 dans l'outil).
**Règles** : la région d'exploitation d'un contrat vient de son code délégation BI_ODS (`base_clients_service.region_exploitation_delegation`), la région de l'agence seulement à défaut ; contrôler après chaque synchronisation la répartition Dakar / Régions de `nombre_client_mois`, pas seulement le total national ; SAIFI/SAIDI = interruptions de plus de 5 minutes (`SAIFI_DUREE_MIN_MINUTES`).

### 19/11/2026 — SIG Synthèse / Défauts aux 100 km en 500 : COALESCE dans GROUP BY (8120)
**Contexte** : Administration → SIG ; tests verts sous SQLite.
**Erreur** : `select(func.coalesce(col, "x")).group_by(func.coalesce(col, "x"))` : chaque littéral devient un paramètre distinct, SQL Server ne reconnaît pas l'expression du SELECT dans le GROUP BY (« n'est pas valide dans la liste de sélection », 8120).
**Règle** : regrouper sur la colonne elle-même (`group_by(col)`) et garder le COALESCE dans le SELECT ; contrôle `tests/unit/test_group_by_sql_server.py`.

### 23/11/2026 — 73 % des postes SIR rangés sur deux feeders « par défaut »
**Contexte** : comparaison SIR / schéma unifilaire / SIG (`scripts/migration/export_comparaison_postes.py`) : 6 598 postes sur AIR SENEGAL 30 KV, 1 630 sur SAUVEGARDE, sur 11 300.
**Erreurs** : dans la table `Postes` de SIR v1, 6 626 postes portent le texte « AIR SENEGAL 30 KV » avec `idfeeder = 0` (valeur par défaut jamais corrigée) ; 1 630 ont `idfeeder = 30` (SAUVEGARDE) alors que leur texte nomme le vrai départ. La reprise privilégiait `idfeeder` et recopiait les valeurs par défaut. Conséquence : liste « postes du feeder » fausse à la saisie.
**Règles** : feeder d'un poste repris = texte d'abord, `idfeeder` ensuite, jamais un feeder par défaut (`FkResolver.resolve_feeder_id_poste`) ; une synchronisation SIR v1 ne remplace pas un feeder corrigé par « aucun » ; correction des données : `scripts/migration/corriger_feeders_postes.py` (texte SIR v1, interruptions, SIG ; sûr / probable / à arbitrer ; rapport avec ancien feeder, `--restaurer`) ; toute reprise est contrôlée sur la concentration anormale des valeurs, pas seulement sur les totaux.

### 30/11/2026 — Contrôle de reprise faux : dates en texte lues jour / mois inversés
**Contexte** : reprise SIR v1 de novembre (`delta_periode.py`) ; un contrôle ponctuel comptait 35 interruptions en octobre au lieu de 3 538 (fausse alerte, arrêt inutile de la reprise).
**Erreurs** : le contrôle comparait `date_apparition >= '2026-10-01'` (chaîne) ; la session SQL Server en français lit cette chaîne en année-jour-mois (10 janvier). En plus, la lecture de la table `Interruptions` de srv-hfsql est restée sans réponse plus de deux heures le matin (même requête : 3 minutes l'après-midi).
**Règles** : dans toute requête, passer les dates en paramètres `datetime` / `date` Python, jamais une chaîne littérale ; avant de conclure à une perte de données, recouper avec une deuxième source (table de correspondance `id_maps`, journal) ; extraction HFSQL sans ligne « N lignes lues » au bout de 10 minutes = serveur HFSQL bloqué, relancer (la reprise est relançable, rien n'est écrit avant la fin de l'extraction).

### 10/12/2026 — Celery hors service : kombu 5.7 incompatible avec redis 5.2.1
**Contexte** : import du fichier H2MC (Indicateurs → Base clients) en « Erreur interne du serveur » ; worker en redémarrage permanent depuis la reconstruction des images du 08/12.
**Erreur** : `celery==5.4.0` était épinglé mais pas `kombu` ; la reconstruction a installé kombu 5.7, qui exige redis-py ≥ 6.1 (`kombu.exceptions.VersionMismatch`) : plus aucune tâche (SMS / e-mails automatiques, rapports, synchronisation BI_ODS, imports) ne partait et le worker ne démarrait plus.
**Règles** : toute dépendance transitive critique (kombu, amqp, vine) est épinglée dans `requirements.txt` ; après une reconstruction d'images, contrôler `dcs ps` (worker « Up », pas « Restarting ») ; une erreur d'envoi de tâche est convertie en message clair (`base_clients_service.lancer_import_fichier`).

### 15/12/2026 — Carte SIG : « Cannot read properties of undefined (reading '_leaflet_pos') »
**Contexte** : Administration → SIG → Localisation → « Tout Dakar (ArcGIS) » sur le serveur, après être déjà passé par la page SIG.
**Erreur** : la carte Leaflet était créée dès l'ouverture de la page, onglet masqué, et son `ResizeObserver` n'était jamais arrêté. En quittant la page, `ngOnDestroy` supprimait la carte mais l'observateur continuait d'appeler `invalidateSize()` sur une carte supprimée (`_mapPane` absent) ; une carte supprimée ou détachée de son conteneur faisait ensuite échouer `fitBounds` au dessin.
**Règles** : une carte Leaflet se crée quand son conteneur est affiché ; le `ResizeObserver` est conservé et `disconnect()` avec `map.remove()` ; avant de dessiner, vérifier que la carte est vivante (même conteneur, `isConnected`, `getPane('mapPane')`) et la recréer sinon (`sig-admin.component.ts` : `carteVivante`, `supprimerCarte`) ; tester un aller-retour de page, pas seulement le premier affichage.

---

*Dernière mise à jour : Juin 2026*
