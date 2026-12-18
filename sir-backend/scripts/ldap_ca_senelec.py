"""Récupère le certificat de l'autorité SENELEC publié dans l'annuaire, puis vérifie LDAPS.

Contexte (18/12/2026) : les contrôleurs refusent le bind LDAP en clair (strongerAuthRequired).
Le chiffrement exige de faire confiance à l'autorité interne qui signe leurs certificats
(« Senelec-SRV-SIEGECD2-CA »). L'annuaire publie les autorités dans
CN=Certification Authorities,CN=Public Key Services,CN=Services,CN=Configuration,<base>.

1. StartTLS sans vérification (une seule fois, pour lire ce certificat public) + bind du compte de service ;
2. écrit certs/senelec-ca.pem ;
3. pour chaque contrôleur : LDAPS 636 avec vérification complète (autorité + nom du serveur).

Aucun mot de passe n'est affiché. Usage (serveur) :
    dcs exec api python scripts/ldap_ca_senelec.py
"""

from __future__ import annotations

import socket
import ssl
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from ldap3 import BASE, LEVEL, Connection, Server, Tls  # noqa: E402

from app.core.config import settings  # noqa: E402

DELAI = 8
CERTS = _BACKEND / "certs"
FICHIER_CA = CERTS / "senelec-ca.pem"


def _sans_guillemets(texte: str) -> str:
    return texte.strip().strip('"').strip("'")


def lire_autorites() -> list[tuple[str, bytes]]:
    """Certificats des autorités publiés dans l'annuaire (premier contrôleur qui accepte StartTLS)."""
    base = _sans_guillemets(settings.ldap_base_dn)
    for hote in settings.ldap_hosts_list:
        serveur = Server(hote, port=389, tls=Tls(validate=ssl.CERT_NONE), connect_timeout=DELAI)
        conn = Connection(
            serveur,
            user=_sans_guillemets(settings.ldap_bind_dn),
            password=settings.ldap_bind_password,
            receive_timeout=DELAI,
            auto_referrals=False,
        )
        try:
            conn.open()
            if not conn.start_tls():
                print(f"  {hote} : StartTLS refusé, contrôleur suivant")
                continue
            if not conn.bind():
                print(f"  {hote} : bind du compte de service refusé ({conn.result.get('description')})")
                continue
            print(f"  {hote} : connexion chiffrée et compte de service OK")
            trouves: list[tuple[str, bytes]] = []
            for recherche, portee, filtre in (
                (f"CN=Certification Authorities,CN=Public Key Services,CN=Services,CN=Configuration,{base}", LEVEL,
                 "(objectClass=certificationAuthority)"),
                (f"CN=AIA,CN=Public Key Services,CN=Services,CN=Configuration,{base}", LEVEL,
                 "(objectClass=certificationAuthority)"),
                (f"CN=NTAuthCertificates,CN=Public Key Services,CN=Services,CN=Configuration,{base}", BASE,
                 "(objectClass=*)"),
            ):
                conn.search(recherche, filtre, search_scope=portee, attributes=["cn", "cACertificate"])
                for entree in conn.entries:
                    attrs = entree.entry_attributes_as_dict
                    nom = str((attrs.get("cn") or ["?"])[0])
                    for der in attrs.get("cACertificate") or []:
                        if isinstance(der, (bytes, bytearray)) and der not in [d for _, d in trouves]:
                            trouves.append((nom, bytes(der)))
            return trouves
        except Exception as exc:
            print(f"  {hote} : ÉCHEC {exc.__class__.__name__} {exc}")
        finally:
            try:
                conn.unbind()
            except Exception:
                pass
    return []


def decrire(der: bytes) -> str:
    try:
        from cryptography import x509

        c = x509.load_der_x509_certificate(der)
        return f"{c.subject.rfc4514_string()} (valide {c.not_valid_before_utc.date()} → {c.not_valid_after_utc.date()})"
    except Exception:
        return "(détail indisponible)"


def verifier(hote: str) -> None:
    contexte = ssl.create_default_context(cafile=str(FICHIER_CA))
    contexte.set_ciphers("DEFAULT:@SECLEVEL=1")  # autorité SENELEC signée en SHA-1 (comme ldap_service)
    try:
        with socket.create_connection((hote, 636), timeout=DELAI) as brut:
            with contexte.wrap_socket(brut, server_hostname=hote) as tls:
                noms = [v for k, v in tls.getpeercert().get("subjectAltName", ()) if k == "DNS"]
                print(f"  {hote} : LDAPS vérifié OK ({tls.version()}) — noms du certificat : {', '.join(noms) or '—'}")
    except ssl.SSLCertVerificationError as exc:
        print(f"  {hote} : certificat NON reconnu — {exc.verify_message}")
    except Exception as exc:
        print(f"  {hote} : pas de LDAPS ({exc.__class__.__name__} {exc})")


def main() -> int:
    if not settings.ldap_is_configured:
        print("LDAP non configuré (LDAP_* dans .env.docker-senelec)")
        return 2
    print("1. Autorités publiées dans l'annuaire")
    autorites = lire_autorites()
    if not autorites:
        print("Aucune autorité lue : rien n'est écrit.")
        return 1
    CERTS.mkdir(exist_ok=True)
    blocs = []
    for nom, der in autorites:
        print(f"  - {nom} : {decrire(der)}")
        blocs.append(f"# {nom}\n{ssl.DER_cert_to_PEM_cert(der)}")
    FICHIER_CA.write_text("".join(blocs), encoding="ascii")
    print(f"  → {len(autorites)} certificat(s) écrit(s) dans {FICHIER_CA.relative_to(_BACKEND)}")
    print("\n2. LDAPS avec vérification complète")
    for hote in settings.ldap_hosts_list:
        verifier(hote)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
