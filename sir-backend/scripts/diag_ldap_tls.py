"""Diagnostic du chiffrement LDAP des contrôleurs de domaine (StartTLS 389 / LDAPS 636).

Les contrôleurs SENELEC refusent le bind LDAP en clair (strongerAuthRequired, 18/12/2026) :
ce script dit, pour chaque contrôleur de LDAP_HOSTS, si les ports répondent, si le chiffrement
TLS aboutit, et enregistre le certificat présenté dans certs/<contrôleur>.pem (certificat public).
Aucun mot de passe n'est envoyé ni affiché.

Usage (serveur) :
    dcs exec api python scripts/diag_ldap_tls.py
"""

from __future__ import annotations

import socket
import ssl
import sys
import time
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from ldap3 import Connection, Server, Tls  # noqa: E402

from app.core.config import settings  # noqa: E402

DELAI = 8
CERTS = _BACKEND / "certs"


def port_ouvert(hote: str, port: int) -> str:
    debut = time.monotonic()
    try:
        with socket.create_connection((hote, port), timeout=DELAI):
            return f"ouvert ({(time.monotonic() - debut) * 1000:.0f} ms)"
    except OSError as exc:
        return f"FERMÉ ou filtré ({exc.__class__.__name__}: {exc})"


def decrire_certificat(der: bytes | None, hote: str, mode: str) -> None:
    if not der:
        print("      aucun certificat reçu")
        return
    CERTS.mkdir(exist_ok=True)
    chemin = CERTS / f"{hote}.{mode}.pem"
    chemin.write_text(ssl.DER_cert_to_PEM_cert(der), encoding="ascii")
    try:
        from cryptography import x509

        cert = x509.load_der_x509_certificate(der)
        print("      sujet    :", cert.subject.rfc4514_string())
        print("      émetteur :", cert.issuer.rfc4514_string())
        print("      valide   :", cert.not_valid_before_utc.date(), "→", cert.not_valid_after_utc.date())
    except Exception as exc:  # cryptography absent ou certificat illisible
        print("      (détail du certificat indisponible :", exc, ")")
    print("      enregistré :", chemin.relative_to(_BACKEND))


def essai_starttls(hote: str) -> None:
    serveur = Server(hote, port=389, tls=Tls(validate=ssl.CERT_NONE), connect_timeout=DELAI)
    conn = Connection(serveur, receive_timeout=DELAI, auto_referrals=False)
    try:
        conn.open()
        ok = conn.start_tls()
        print("    StartTLS 389 :", "OK" if ok else f"refusé ({conn.result.get('description')} {conn.result.get('message')})")
        if ok:
            decrire_certificat(conn.socket.getpeercert(binary_form=True), hote, "starttls")
    except Exception as exc:
        print("    StartTLS 389 : ÉCHEC", exc.__class__.__name__, exc)
    finally:
        try:
            conn.unbind()
        except Exception:
            pass


def essai_ldaps(hote: str) -> None:
    contexte = ssl.create_default_context()
    contexte.check_hostname = False
    contexte.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((hote, 636), timeout=DELAI) as brut:
            with contexte.wrap_socket(brut, server_hostname=hote) as tls:
                print("    LDAPS 636    : OK", tls.version())
                decrire_certificat(tls.getpeercert(binary_form=True), hote, "ldaps")
    except Exception as exc:
        print("    LDAPS 636    : ÉCHEC", exc.__class__.__name__, exc)


def main() -> int:
    print("Contrôleurs :", ", ".join(settings.ldap_hosts_list))
    for hote in settings.ldap_hosts_list:
        print(f"\n== {hote}")
        print("    port 389     :", port_ouvert(hote, 389))
        print("    port 636     :", port_ouvert(hote, 636))
        essai_starttls(hote)
        essai_ldaps(hote)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
