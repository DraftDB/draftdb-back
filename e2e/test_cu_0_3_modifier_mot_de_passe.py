"""CU 0.3 · Modifier son mot de passe

Attendus : dossier de conception V1.6, § 4.3 (RG-02, RG-03). Le dossier n'a pas de cahier de recette pour ce CU.
Route : PUT /api/auth/mot-de-passe.
"""

from uuid import uuid4

import httpx
import pytest

from e2e.conftest import MOT_DE_PASSE

pytestmark = pytest.mark.cu("0.3")

NOUVEAU = "nouveau-mot-de-passe-e2e"


@pytest.fixture
def appareils(base_url):
    """Deux navigateurs connectés au même compte neuf : (login, client, en-têtes) pour l'un, le client de l'autre."""
    login = f"e2e-{uuid4().hex[:12]}"
    corps = {"login": login, "mot_de_passe": MOT_DE_PASSE}
    with httpx.Client(base_url=base_url, timeout=30) as a, httpx.Client(base_url=base_url, timeout=30) as b:
        jeton = a.post("/api/auth/inscription", json=corps).json()["jeton_acces"]
        assert b.post("/api/auth/connexion", json=corps).status_code == 200
        yield login, a, {"Authorization": f"Bearer {jeton}"}, b


def _changer(client, en_tetes, actuel, nouveau=NOUVEAU):
    corps = {"mot_de_passe_actuel": actuel, "nouveau_mot_de_passe": nouveau}
    return client.put("/api/auth/mot-de-passe", json=corps, headers=en_tetes)


def test_extra_changement_ferme_les_autres_connexions(appareils):
    """Le nouveau mot de passe remplace l'ancien et déconnecte les autres appareils

    Référence : CU 0.3, scénario nominal, RG-03 ; l'appareil courant reste connecté.
    """
    login, courant, en_tetes, autre = appareils
    assert _changer(courant, en_tetes, MOT_DE_PASSE).status_code == 204

    assert autre.post("/api/auth/rafraichir").status_code == 401
    assert courant.post("/api/auth/rafraichir").status_code == 200
    ancien, nouveau = ({"login": login, "mot_de_passe": m} for m in (MOT_DE_PASSE, NOUVEAU))
    assert autre.post("/api/auth/connexion", json=ancien).status_code == 401
    assert autre.post("/api/auth/connexion", json=nouveau).status_code == 200


def test_extra_mot_de_passe_actuel_faux(appareils):
    """Un mot de passe actuel faux est refusé et compte pour le blocage

    Référence : CU 0.3, tableau des erreurs, RG-03.
    """
    login, courant, en_tetes, autre = appareils
    for _ in range(5):
        assert _changer(courant, en_tetes, "pas-le-bon-actuel").status_code == 422
    assert _changer(courant, en_tetes, MOT_DE_PASSE).status_code == 429
    corps = {"login": login, "mot_de_passe": MOT_DE_PASSE}
    assert autre.post("/api/auth/connexion", json=corps).status_code == 429  # même compteur pour les deux CU


def test_extra_changement_sans_connexion(base_url):
    """Sans connexion, le changement est refusé avant l'examen du corps

    Référence : CU 0.3, tableau des erreurs (401 en premier).
    """
    assert httpx.put(f"{base_url}/api/auth/mot-de-passe", json={}, timeout=30).status_code == 401
