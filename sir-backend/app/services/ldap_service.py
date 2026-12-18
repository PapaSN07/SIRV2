"""Connexion LDAP / Active Directory (compte de service SENELEC).

Deux annuaires possibles (18/12/2026) : le principal (LDAP_*) et un annuaire de secours (LDAP2_*,
bascule dc01.senelec.sn). Chaque annuaire a plusieurs contrôleurs : on essaie chaque contrôleur
de l'annuaire principal, puis ceux du secours. Un contrôleur injoignable, sans certificat ou qui
refuse la connexion (ex. strongerAuthRequired) fait passer au suivant ; seul un mot de passe
utilisateur refusé (invalidCredentials) arrête la vérification.
"""

from __future__ import annotations

import logging
import ssl
from dataclasses import dataclass

from ldap3 import ALL, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from app.core.config import settings

logger = logging.getLogger(__name__)
CHIFFRES_LDAP = "DEFAULT:@SECLEVEL=1"
_plaintext_warned = False

# Attributs AD utiles pour un diagnostic (jamais de mot de passe).
_USER_ATTRIBUTES = (
    "distinguishedName",
    "sAMAccountName",
    "userPrincipalName",
    "displayName",
    "mail",
    "cn",
)


@dataclass(frozen=True, slots=True)
class LdapUser:
    dn: str
    sam_account_name: str | None
    user_principal_name: str | None
    display_name: str | None
    mail: str | None


@dataclass(frozen=True, slots=True)
class AnnuaireEntree:
    """Compte de l'annuaire proposé à l'ajout dans SIRV2 (jamais de mot de passe)."""

    login: str
    prenom: str | None
    nom: str | None
    nom_affiche: str | None
    email: str | None
    telephone: str | None
    matricule: str | None
    service: str | None
    fonction: str | None


_ANNUAIRE_ATTRIBUTES = (
    "sAMAccountName",
    "givenName",
    "sn",
    "displayName",
    "mail",
    "telephoneNumber",
    "mobile",
    "employeeID",
    "employeeNumber",
    "department",
    "title",
)


class LdapConfigurationError(RuntimeError):
    """LDAP activé mais paramètres incomplets."""


class LdapBindError(RuntimeError):
    """Échec de bind du compte de service (hôte injoignable ou identifiants)."""


@dataclass(frozen=True, slots=True)
class Annuaire:
    """Un annuaire AD et ses contrôleurs (jamais affiché avec son mot de passe)."""

    nom: str
    hotes: tuple[str, ...]
    port: int
    use_ssl: bool
    start_tls: bool
    ca_cert_file: str
    bind_dn: str
    bind_password: str
    base_dn: str
    filtre_utilisateur: str


def _liste_hotes(texte: str) -> tuple[str, ...]:
    return tuple(h.strip() for h in texte.split(",") if h.strip())


def annuaires() -> list[Annuaire]:
    """Annuaires configurés, dans l'ordre d'essai : principal puis secours."""
    liste: list[Annuaire] = []
    if settings.ldap_is_configured:
        liste.append(
            Annuaire(
                nom="principal",
                hotes=tuple(settings.ldap_hosts_list),
                port=settings.ldap_port,
                use_ssl=settings.ldap_use_ssl,
                start_tls=settings.ldap_start_tls,
                ca_cert_file=settings.ldap_ca_cert_file,
                bind_dn=_strip_quotes(settings.ldap_bind_dn),
                bind_password=settings.ldap_bind_password,
                base_dn=_strip_quotes(settings.ldap_base_dn),
                filtre_utilisateur=settings.ldap_user_search_filter,
            )
        )
    hotes2 = _liste_hotes(settings.ldap2_hosts)
    bind_dn2 = _strip_quotes(settings.ldap2_bind_dn or settings.ldap_bind_dn)
    mdp2 = settings.ldap2_bind_password or settings.ldap_bind_password
    if settings.ldap2_enabled and hotes2 and bind_dn2 and mdp2:
        liste.append(
            Annuaire(
                nom="secours",
                hotes=hotes2,
                port=settings.ldap2_port,
                use_ssl=settings.ldap2_use_ssl,
                start_tls=settings.ldap2_start_tls,
                ca_cert_file=settings.ldap2_ca_cert_file,
                bind_dn=bind_dn2,
                bind_password=mdp2,
                base_dn=_strip_quotes(settings.ldap2_base_dn or settings.ldap_base_dn),
                filtre_utilisateur=settings.ldap2_user_search_filter or settings.ldap_user_search_filter,
            )
        )
    return liste


def _annuaire_principal() -> Annuaire | None:
    liste = annuaires()
    return liste[0] if liste else None


def _strip_quotes(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1]
    return text


def _tls(annuaire: Annuaire | None = None) -> Tls | None:
    """Configuration TLS (certificat serveur vérifié) si LDAPS ou StartTLS est activé."""
    use_ssl = annuaire.use_ssl if annuaire else settings.ldap_use_ssl
    start_tls = annuaire.start_tls if annuaire else settings.ldap_start_tls
    if not (use_ssl or start_tls):
        return None
    ca = annuaire.ca_cert_file if annuaire else settings.ldap_ca_cert_file
    # L'autorité interne SENELEC (2014) est signée en SHA-1 : refusée au niveau de sécurité OpenSSL 2
    # (« CA signature digest algorithm too weak »). Niveau 1 pour l'annuaire seulement ; certificat
    # et nom du contrôleur restent vérifiés.
    return Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=ca or None, ciphers=CHIFFRES_LDAP)


def _warn_if_plaintext(annuaire: Annuaire | None = None) -> None:
    global _plaintext_warned
    chiffre = (annuaire.use_ssl or annuaire.start_tls) if annuaire else (settings.ldap_use_ssl or settings.ldap_start_tls)
    if not _plaintext_warned and not chiffre:
        logger.warning(
            "LDAP sans chiffrement : les mots de passe circulent en clair. "
            "Activer LDAP_START_TLS=true (port 389) ou LDAP_USE_SSL=true (port 636)."
        )
        _plaintext_warned = True


def _bind(conn: Connection, annuaire: Annuaire | None = None) -> bool:
    """Ouvre la connexion, passe en StartTLS si configuré, puis bind."""
    _warn_if_plaintext(annuaire)
    use_ssl = annuaire.use_ssl if annuaire else settings.ldap_use_ssl
    start_tls = annuaire.start_tls if annuaire else settings.ldap_start_tls
    if start_tls and not use_ssl:
        conn.open()
        if not conn.start_tls():
            return False
    return bool(conn.bind())


def _serveur(annuaire: Annuaire, hote: str) -> Server:
    return Server(
        hote,
        port=annuaire.port,
        use_ssl=annuaire.use_ssl,
        tls=_tls(annuaire),
        get_info=ALL,
        connect_timeout=settings.ldap_timeout_seconds,
    )


def _motif(conn: Connection) -> str:
    resultat = getattr(conn, "result", None) or {}
    return str(resultat.get("description") or resultat.get("message") or "bind refusé")


def _service_connection(*, read_only: bool = True, annuaire: Annuaire | None = None) -> Connection:
    """Connexion du compte de service sur le premier contrôleur qui l'accepte (annuaire donné ou principal)."""
    if annuaire is None:
        annuaire = _annuaire_principal()
    if annuaire is None:
        raise LdapConfigurationError(
            "LDAP non configuré (LDAP_ENABLED, LDAP_HOSTS, LDAP_BIND_DN, LDAP_BIND_PASSWORD)"
        )
    erreurs: list[str] = []
    for hote in annuaire.hotes:
        conn = Connection(
            _serveur(annuaire, hote),
            user=annuaire.bind_dn,
            password=annuaire.bind_password,
            auto_bind=False,
            auto_referrals=False,
            read_only=read_only,
            receive_timeout=settings.ldap_timeout_seconds,
        )
        try:
            if _bind(conn, annuaire):
                return conn
            erreurs.append(f"{hote} : {_motif(conn)}")
        except LDAPException as exc:
            erreurs.append(f"{hote} : {exc.__class__.__name__} {exc}")
        try:
            conn.unbind()
        except LDAPException:
            pass
        logger.warning("Annuaire %s : contrôleur %s écarté (%s)", annuaire.nom, hote, erreurs[-1])
    raise LdapBindError(f"annuaire {annuaire.nom} : " + " ; ".join(erreurs))


def bind_service_account() -> str:
    """Bind le compte de service (principal, sinon secours) et retourne le serveur réellement utilisé."""
    erreurs: list[str] = []
    for annuaire in annuaires() or [None]:
        try:
            conn = _service_connection(annuaire=annuaire)
        except LdapBindError as exc:
            erreurs.append(str(exc))
            continue
        try:
            server = getattr(conn.server, "host", None) or str(conn.server)
            return str(server)
        finally:
            conn.unbind()
    raise LdapBindError(" ; ".join(erreurs))


def _chercher(annuaire: Annuaire | None, login_clean: str) -> LdapUser | None:
    filtre = annuaire.filtre_utilisateur if annuaire else settings.ldap_user_search_filter
    base = annuaire.base_dn if annuaire else _strip_quotes(settings.ldap_base_dn)
    conn = _service_connection(annuaire=annuaire)
    try:
        found = conn.search(
            search_base=base,
            search_filter=filtre.format(login=escape_filter_chars(login_clean)),
            search_scope=SUBTREE,
            attributes=list(_USER_ATTRIBUTES),
            size_limit=1,
        )
        if not found or not conn.entries:
            return None
        entry = conn.entries[0]
        attrs = entry.entry_attributes_as_dict
        return LdapUser(
            dn=str(entry.entry_dn),
            sam_account_name=_first_str(attrs.get("sAMAccountName")),
            user_principal_name=_first_str(attrs.get("userPrincipalName")),
            display_name=_first_str(attrs.get("displayName")),
            mail=_first_str(attrs.get("mail")),
        )
    except LDAPException as exc:
        raise LdapBindError(str(exc)) from exc
    finally:
        conn.unbind()


def _chercher_partout(login_clean: str) -> tuple[Annuaire | None, LdapUser | None]:
    """Premier annuaire qui connaît le compte. Lève LdapBindError si aucun annuaire n'a répondu."""
    erreurs: list[str] = []
    un_annuaire_a_repondu = False
    for annuaire in annuaires() or [None]:
        try:
            compte = _chercher(annuaire, login_clean)
        except LdapBindError as exc:
            erreurs.append(str(exc))
            continue
        un_annuaire_a_repondu = True
        if compte is not None:
            return annuaire, compte
    if not un_annuaire_a_repondu:
        raise LdapBindError(" ; ".join(erreurs) or "annuaire injoignable")
    return None, None


def search_user_by_login(login: str) -> LdapUser | None:
    """Recherche un compte AD par sAMAccountName via le compte de service (principal, puis secours)."""
    login_clean = login.strip()
    if not login_clean:
        return None
    return _chercher_partout(login_clean)[1]


def rechercher_annuaire(texte: str, limite: int = 15) -> list[AnnuaireEntree]:
    """Comptes AD dont le login, le nom, le prénom, l'e-mail ou le matricule contient chaque mot saisi.

    Comptes désactivés exclus (bit 2 de userAccountControl). Lève LdapConfigurationError si l'annuaire
    n'est pas configuré, LdapBindError s'il est injoignable.
    """
    if not annuaires():
        raise LdapConfigurationError("Annuaire LDAP non configuré")
    mots = [m for m in texte.strip().split() if m][:4]
    if not mots:
        return []
    criteres = "".join(
        "(|(sAMAccountName=*{m}*)(displayName=*{m}*)(sn=*{m}*)(givenName=*{m}*)(mail=*{m}*)(employeeID={m}*))".format(
            m=escape_filter_chars(mot)
        )
        for mot in mots
    )
    filt = (
        "(&(objectCategory=person)(objectClass=user)"
        "(!(userAccountControl:1.2.840.113556.1.4.803:=2))" + criteres + ")"
    )
    erreurs: list[str] = []
    for annuaire in annuaires():
        try:
            conn = _service_connection(annuaire=annuaire)
        except LdapBindError as exc:
            erreurs.append(str(exc))
            continue
        try:
            try:
                conn.search(
                    search_base=annuaire.base_dn,
                    search_filter=filt,
                    search_scope=SUBTREE,
                    attributes=list(_ANNUAIRE_ATTRIBUTES),
                    size_limit=max(1, min(limite, 50)),
                )
            except LDAPException as exc:
                # Limite de taille atteinte : les premières entrées lues restent exploitables
                if "sizelimit" not in type(exc).__name__.lower():
                    erreurs.append(str(exc))
                    continue
            resultats = [e for e in (_entree_annuaire(entry) for entry in conn.entries) if e is not None]
            return sorted(resultats, key=lambda e: (e.nom or "", e.prenom or "", e.login))
        finally:
            conn.unbind()
    raise LdapBindError(" ; ".join(erreurs) or "annuaire injoignable")


def _entree_annuaire(entry: object) -> AnnuaireEntree | None:
    attrs = entry.entry_attributes_as_dict  # type: ignore[attr-defined]
    login = _first_str(attrs.get("sAMAccountName"))
    if not login:
        return None
    return AnnuaireEntree(
        login=login,
        prenom=_first_str(attrs.get("givenName")),
        nom=_first_str(attrs.get("sn")),
        nom_affiche=_first_str(attrs.get("displayName")),
        email=_first_str(attrs.get("mail")),
        telephone=_first_str(attrs.get("mobile")) or _first_str(attrs.get("telephoneNumber")),
        matricule=_first_str(attrs.get("employeeID")) or _first_str(attrs.get("employeeNumber")),
        service=_first_str(attrs.get("department")),
        fonction=_first_str(attrs.get("title")),
    )


def _bind_utilisateur(annuaire: Annuaire, dn: str, password: str) -> bool | None:
    """True / False (mot de passe refusé) au premier contrôleur qui tranche ; None si aucun ne répond."""
    for hote in annuaire.hotes:
        conn = Connection(
            _serveur(annuaire, hote),
            user=dn,
            password=password,
            auto_bind=False,
            auto_referrals=False,
            read_only=True,
            receive_timeout=settings.ldap_timeout_seconds,
        )
        try:
            if _bind(conn, annuaire):
                return True
            if _motif(conn) == "invalidCredentials":
                return False
            logger.warning("Annuaire %s : contrôleur %s écarté au bind utilisateur (%s)", annuaire.nom, hote, _motif(conn))
        except LDAPException as exc:
            logger.warning("Annuaire %s : contrôleur %s injoignable (%s)", annuaire.nom, hote, exc.__class__.__name__)
        finally:
            try:
                conn.unbind()
            except LDAPException:
                pass
    return None


def verify_user_password(login: str, password: str) -> bool | None:
    """Vérifie le mot de passe Active Directory de l'utilisateur.

    Pour chaque annuaire (principal, puis secours) : recherche du compte, puis bind avec son DN sur
    les contrôleurs de cet annuaire. Retourne True si un bind réussit, False si un contrôleur refuse
    le mot de passe (invalidCredentials), None si LDAP est inactif, le compte est absent des annuaires
    ou aucun contrôleur ne répond (repli mot de passe local).
    """
    login_clean = login.strip()
    if not annuaires() or not login_clean or not password:
        return None
    for annuaire in annuaires():
        try:
            user = _chercher(annuaire, login_clean)
        except (LdapBindError, LdapConfigurationError, LDAPException):
            continue
        if user is None:
            continue
        verdict = _bind_utilisateur(annuaire, user.dn, password)
        if verdict is not None:
            return verdict
    return None


def _first_str(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        if not value:
            return None
        return str(value[0])
    text = str(value).strip()
    return text or None
