"""Teste les annuaires LDAP configurés (principal LDAP_*, secours LDAP2_*), contrôleur par contrôleur.

Pour chaque annuaire : bind du compte de service sur chaque contrôleur, recherche de service.sip.
Lit aussi, sans mot de passe, la racine (RootDSE) des contrôleurs de secours pour connaître leur domaine
(defaultNamingContext = valeur de LDAP2_BASE_DN). Aucun mot de passe n'est affiché.

Usage :
    dcs exec api python scripts/test_ldap.py            (serveur)
    $env:SIR_PROFILE = "senelec"; python scripts/test_ldap.py   (bureau SENELEC)
"""

from __future__ import annotations

import os
import sys
from dataclasses import replace
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

os.environ.setdefault("SIR_PROFILE", "senelec")

from ldap3 import ALL, Connection, Server  # noqa: E402
from ldap3.core.exceptions import LDAPException  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services import ldap_service  # noqa: E402


def racine(hote: str, port: int) -> None:
    """RootDSE en anonyme : domaine du contrôleur, sans bind."""
    try:
        serveur = Server(hote, port=port, get_info=ALL, connect_timeout=settings.ldap_timeout_seconds)
        conn = Connection(serveur, auto_bind=True, receive_timeout=settings.ldap_timeout_seconds)
        info = serveur.info
        defaut = info.other.get("defaultNamingContext") if info else None
        dns = info.other.get("dnsHostName") if info else None
        print(f"    {hote}:{port} répond — domaine : {defaut[0] if defaut else '?'} — nom : {dns[0] if dns else '?'}")
        conn.unbind()
    except LDAPException as exc:
        print(f"    {hote}:{port} : pas de réponse ({exc.__class__.__name__} {exc})")


def main() -> int:
    liste = ldap_service.annuaires()
    if not liste:
        print("Aucun annuaire configuré (LDAP_ENABLED / LDAP2_ENABLED et LDAP_* dans .env.docker-senelec)")
    code = 1
    for annuaire in liste:
        chiffrement = "LDAPS" if annuaire.use_ssl else "StartTLS" if annuaire.start_tls else "en clair"
        print(f"\n== Annuaire {annuaire.nom} — port {annuaire.port}, {chiffrement}, base {annuaire.base_dn}")
        print(f"   compte de service : {annuaire.bind_dn}")
        for hote in annuaire.hotes:
            essai = replace(annuaire, hotes=(hote,))
            try:
                conn = ldap_service._service_connection(annuaire=essai)
                conn.unbind()
                print(f"   {hote} : bind compte de service OK")
            except (ldap_service.LdapBindError, LDAPException) as exc:
                print(f"   {hote} : ÉCHEC {exc}")
        try:
            compte = ldap_service._chercher(annuaire, "service.sip")
            if compte:
                print(f"   recherche service.sip : trouvé ({compte.dn})")
                code = 0
            else:
                print("   recherche service.sip : aucun résultat")
        except (ldap_service.LdapBindError, LDAPException) as exc:
            print(f"   recherche service.sip : ÉCHEC {exc}")

    print("\n== Contrôleurs de secours (LDAP2_HOSTS), lecture anonyme de la racine")
    print(f"   LDAP2_ENABLED = {settings.ldap2_enabled}")
    for hote in [h.strip() for h in settings.ldap2_hosts.split(",") if h.strip()]:
        racine(hote, settings.ldap2_port)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
