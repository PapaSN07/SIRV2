"""Tests unitaires — configuration LDAP (sans connexion AD réelle)."""

from unittest.mock import MagicMock, patch

from app.core.config import settings
from app.services import ldap_service


def test_ldap_disabled_by_default_in_tests() -> None:
    assert settings.ldap_enabled is False
    assert settings.ldap_is_configured is False


def test_ldap_hosts_list_splits_and_strips() -> None:
    with patch.object(
        settings,
        "ldap_hosts",
        " srv-siegedc0.electricite.sn , srv-datacentdc1.electricite.sn ",
    ):
        assert settings.ldap_hosts_list == [
            "srv-siegedc0.electricite.sn",
            "srv-datacentdc1.electricite.sn",
        ]


def test_verify_user_password_disabled_returns_none() -> None:
    assert ldap_service.verify_user_password("mamadou.sene2", "secret") is None


def test_verify_user_password_binds_with_user_dn() -> None:
    found = ldap_service.LdapUser(
        dn="CN=Mamadou SENE,CN=Users,DC=electricite,DC=sn",
        sam_account_name="mamadou.sene2",
        user_principal_name="mamadou.sene2@senelec.sn",
        display_name="Mamadou SENE",
        mail="mamadou.sene2@senelec.sn",
    )
    conn = MagicMock()
    conn.bind.return_value = True
    with (
        patch.object(settings, "ldap_enabled", True),
        patch.object(settings, "ldap_bind_dn", "CN=service SIP,CN=Users,DC=electricite,DC=sn"),
        patch.object(settings, "ldap_bind_password", "secret"),
        patch.object(settings, "ldap_hosts", "srv-siegedc0.electricite.sn"),
        patch("app.services.ldap_service._chercher", return_value=found),
        patch("app.services.ldap_service.Connection", return_value=conn) as connection,
    ):
        assert ldap_service.verify_user_password("mamadou.sene2", "MotDePasseAD") is True
    assert connection.call_args.kwargs["user"] == found.dn
    assert connection.call_args.kwargs["password"] == "MotDePasseAD"
    conn.unbind.assert_called_once()


def test_verify_user_password_unknown_account_returns_none() -> None:
    with (
        patch.object(settings, "ldap_enabled", True),
        patch.object(settings, "ldap_bind_dn", "CN=service SIP,CN=Users,DC=electricite,DC=sn"),
        patch.object(settings, "ldap_bind_password", "secret"),
        patch.object(settings, "ldap_hosts", "srv-siegedc0.electricite.sn"),
        patch("app.services.ldap_service._chercher", return_value=None),
    ):
        assert ldap_service.verify_user_password("inconnu", "secret") is None


def test_bind_service_account_unbinds_after_success() -> None:
    conn = MagicMock()
    conn.bind.return_value = True
    conn.server.host = "srv-siegedc0.electricite.sn"
    with (
        patch.object(settings, "ldap_enabled", True),
        patch.object(settings, "ldap_bind_dn", "CN=service SIP,CN=Users,DC=electricite,DC=sn"),
        patch.object(settings, "ldap_bind_password", "secret"),
        patch.object(settings, "ldap_hosts", "srv-siegedc0.electricite.sn"),
        patch("app.services.ldap_service.Connection", return_value=conn),
    ):
        host = ldap_service.bind_service_account()
    assert host == "srv-siegedc0.electricite.sn"
    conn.bind.assert_called_once()
    conn.unbind.assert_called_once()


def _annuaire(nom: str, hotes: tuple[str, ...]) -> ldap_service.Annuaire:
    return ldap_service.Annuaire(
        nom=nom, hotes=hotes, port=389, use_ssl=False, start_tls=False, ca_cert_file="",
        bind_dn="CN=service SIP,CN=Users,DC=electricite,DC=sn", bind_password="secret",
        base_dn="DC=electricite,DC=sn", filtre_utilisateur="(sAMAccountName={login})",
    )


def _conn_refusee(description: str) -> MagicMock:
    conn = MagicMock()
    conn.bind.return_value = False
    conn.result = {"description": description}
    return conn


def test_annuaire_de_secours_configure() -> None:
    with (
        patch.object(settings, "ldap_enabled", True),
        patch.object(settings, "ldap_bind_dn", "CN=service SIP,CN=Users,DC=electricite,DC=sn"),
        patch.object(settings, "ldap_bind_password", "secret"),
        patch.object(settings, "ldap2_enabled", True),
        patch.object(settings, "ldap2_hosts", "dc01.senelec.sn"),
    ):
        liste = ldap_service.annuaires()
    assert [a.nom for a in liste] == ["principal", "secours"]
    assert liste[1].hotes == ("dc01.senelec.sn",)
    assert liste[1].bind_dn == liste[0].bind_dn  # champs vides = annuaire principal


def test_controleur_refuse_passe_au_suivant() -> None:
    """strongerAuthRequired sur le premier contrôleur : le second est essayé."""
    ok = MagicMock()
    ok.bind.return_value = True
    annuaire = _annuaire("principal", ("srv-siegedc0.electricite.sn", "srv-siegedc2.electricite.sn"))
    with patch("app.services.ldap_service.Connection", side_effect=[_conn_refusee("strongerAuthRequired"), ok]):
        assert ldap_service._service_connection(annuaire=annuaire) is ok


def test_bascule_vers_annuaire_de_secours() -> None:
    """Annuaire principal injoignable : compte cherché et vérifié dans l'annuaire de secours."""
    principal = _annuaire("principal", ("srv-siegedc0.electricite.sn",))
    secours = _annuaire("secours", ("dc01.senelec.sn",))
    compte = ldap_service.LdapUser("CN=Awa,DC=senelec,DC=sn", "adiop", None, None, None)

    def chercher(annuaire: ldap_service.Annuaire, _login: str) -> ldap_service.LdapUser:
        if annuaire.nom == "principal":
            raise ldap_service.LdapBindError("strongerAuthRequired")
        return compte

    ok = MagicMock()
    ok.bind.return_value = True
    with (
        patch("app.services.ldap_service.annuaires", return_value=[principal, secours]),
        patch("app.services.ldap_service._chercher", side_effect=chercher),
        patch("app.services.ldap_service.Connection", return_value=ok) as connection,
    ):
        assert ldap_service.verify_user_password("adiop", "MotDePasseAD") is True
    assert connection.call_args.kwargs["user"] == compte.dn


def test_mot_de_passe_refuse_tranche() -> None:
    """invalidCredentials : refus définitif, pas d'essai sur les autres contrôleurs."""
    principal = _annuaire("principal", ("dc-a", "dc-b"))
    compte = ldap_service.LdapUser("CN=Awa,DC=electricite,DC=sn", "adiop", None, None, None)
    with (
        patch("app.services.ldap_service.annuaires", return_value=[principal]),
        patch("app.services.ldap_service._chercher", return_value=compte),
        patch("app.services.ldap_service.Connection", return_value=_conn_refusee("invalidCredentials")) as connection,
    ):
        assert ldap_service.verify_user_password("adiop", "faux") is False
    assert connection.call_count == 1
