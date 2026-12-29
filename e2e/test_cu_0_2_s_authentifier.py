"""CU 0.2 · S'authentifier

Attendus : dossier de conception V1.6, § 4.2 (RG-03, EX-08) et conception validée le 29/12/2026 (refresh token en
cookie). Le dossier n'a pas de cahier de recette pour ce CU.
Routes : POST /api/auth/connexion, /rafraichir et /deconnexion.
"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest

from e2e.conftest import MOT_DE_PASSE
from e2e.donnees import en_tete

pytestmark = pytest.mark.cu("0.2")

FAUX = "un-mauvais-mot-de-passe"


@pytest.fixture
def compte(base_url) -> str:
    login = f"e2e-{uuid4().hex[:12]}"
    corps = {"login": login, "mot_de_passe": MOT_DE_PASSE}
    assert httpx.post(f"{base_url}/api/auth/inscription", json=corps, timeout=30).status_code == 201
    return login


@pytest.fixture
def appareil(base_url):
    """Un navigateur : il garde et renvoie seul le cookie du refresh token."""
    with httpx.Client(base_url=base_url, timeout=30) as client:
        yield client


def _connecter(client, login, mot_de_passe=MOT_DE_PASSE):
    return client.post("/api/auth/connexion", json={"login": login, "mot_de_passe": mot_de_passe})


def test_extra_connexion_rafraichissement_deconnexion(appareil, compte):
    """Se connecter, renouveler son jeton par le cookie, puis se déconnecter

    Référence : CU 0.2, scénario nominal et durée de la connexion.
    """
    assert _connecter(appareil, compte).status_code == 200
    renouvele = appareil.post("/api/auth/rafraichir")
    assert renouvele.status_code == 200 and renouvele.json()["utilisateur"]["login"] == compte
    en_tetes = {"Authorization": f"Bearer {renouvele.json()['jeton_acces']}"}
    assert appareil.get("/api/projets", headers=en_tetes).status_code == 200

    assert appareil.post("/api/auth/deconnexion").status_code == 204
    assert not appareil.cookies  # le navigateur a effacé le cookie
    assert appareil.post("/api/auth/rafraichir").status_code == 401


def test_extra_le_cookie_ne_part_pas_vers_les_autres_routes(appareil, compte):
    """Le refresh token n'est envoyé qu'aux routes de compte

    Référence : conception du 29/12/2026 (Path=/api/auth).
    """
    _connecter(appareil, compte)
    assert "cookie" in appareil.build_request("POST", "/api/auth/rafraichir").headers
    assert "cookie" not in appareil.build_request("GET", "/api/projets").headers


def test_extra_blocage_apres_cinq_echecs(appareil, base, compte):
    """Cinq échecs successifs bloquent le compte, même avec le bon mot de passe

    Référence : CU 0.2, RG-03 (5 échecs, 5 minutes) ; le serveur valide les échecs malgré la réponse 401.
    """
    for _ in range(5):
        assert _connecter(appareil, compte, FAUX).status_code == 401
    assert _connecter(appareil, compte).status_code == 429
    base.executer("UPDATE utilisateur SET bloque_jusqu_au = now() WHERE login = :l", l=compte)  # fin du délai
    assert _connecter(appareil, compte).status_code == 200


def test_extra_echecs_simultanes_tous_comptes(base_url, base, compte):
    """Dix essais simultanés ne contournent pas le blocage

    Référence : CU 0.2, RG-03. Au 5e échec le compte se bloque : les essais suivants sont refusés sans vérification.
    """
    corps = {"login": compte, "mot_de_passe": FAUX}
    with ThreadPoolExecutor(10) as fils:
        reponses = fils.map(
            lambda _: httpx.post(f"{base_url}/api/auth/connexion", json=corps, timeout=30), range(10)
        )
        codes = [r.status_code for r in reponses]

    assert (codes.count(401), codes.count(429)) == (5, 5)
    sql = "SELECT count(*) FROM evenement_journal WHERE nature = 'CONNEXION_ECHOUEE' AND details->>'login' = :l"
    assert base.valeur(sql, l=compte) == 5


def test_extra_refresh_token_a_usage_unique(base_url, appareil, compte):
    """Le même refresh token présenté plusieurs fois en même temps ne sert qu'une fois

    Référence : CU 0.2, rotation du refresh token.
    """
    _connecter(appareil, compte)
    en_tetes = {"Cookie": f"draftdb_refresh={appareil.cookies['draftdb_refresh']}"}
    with ThreadPoolExecutor(5) as fils:
        reponses = fils.map(
            lambda _: httpx.post(f"{base_url}/api/auth/rafraichir", headers=en_tetes, timeout=30), range(5)
        )
        codes = sorted(r.status_code for r in reponses)

    assert codes == [200, 401, 401, 401, 401]


def test_extra_mes_projets(api, projet):
    """La liste des projets ne montre que ceux où l'utilisateur est invité

    Référence : CU 0.2 (arrivée sur « Mes projets »), RG-05, EX-08.
    """
    def lister(utilisateur):
        return [p["id_projet"] for p in api.get("/api/projets", headers=en_tete(utilisateur)).json()]

    assert lister(projet.responsable) == lister(projet.relecteur) == [str(projet.id)]
    assert lister(projet.etranger) == []
