"""CU 0.1 · Créer un compte

Attendus : dossier de conception V1.6, § 4.1 (RG-01, RG-02, EX-08). Le dossier n'a pas de cahier de recette pour ce CU.
Route : POST /api/auth/inscription.
"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest

from e2e.conftest import MOT_DE_PASSE

pytestmark = pytest.mark.cu("0.1")


def _inscrire(base_url, login, mot_de_passe=MOT_DE_PASSE):
    corps = {"login": login, "mot_de_passe": mot_de_passe}
    return httpx.post(f"{base_url}/api/auth/inscription", json=corps, timeout=30)


def test_extra_inscription_ouvre_une_connexion(base_url, base):
    """Un visiteur crée son compte et arrive connecté, sans aucun projet

    Référence : CU 0.1, scénario nominal ; EX-08 (aucun projet visible).
    """
    login = f"e2e-{uuid4().hex[:12]}"
    r = _inscrire(base_url, login)

    assert r.status_code == 201, r.text
    en_tetes = {"Authorization": f"Bearer {r.json()['jeton_acces']}"}
    assert httpx.get(f"{base_url}/api/projets", headers=en_tetes, timeout=30).json() == []
    ligne = base.ligne("SELECT empreinte_mdp FROM utilisateur WHERE login = :l", l=login)
    assert ligne is not None and ligne["empreinte_mdp"].startswith("$argon2id$")  # RG-02


def test_extra_login_deja_pris_meme_en_simultane(base_url, base):
    """Deux inscriptions simultanées du même login : une seule réussit

    Référence : CU 0.1, RG-01 (login unique).
    """
    login = f"e2e-{uuid4().hex[:12]}"
    with ThreadPoolExecutor(5) as fils:
        codes = sorted(r.status_code for r in fils.map(lambda _: _inscrire(base_url, login), range(5)))

    assert codes == [201, 422, 422, 422, 422]
    assert base.valeur("SELECT count(*) FROM utilisateur WHERE login = :l", l=login) == 1


@pytest.mark.parametrize(("longueur", "attendu"), [(11, 422), (12, 201), (128, 201), (129, 422)])
def test_extra_longueur_du_mot_de_passe(base_url, longueur, attendu):
    """Le mot de passe a entre 12 et 128 caractères

    Référence : CU 0.1, RG-02.
    """
    assert _inscrire(base_url, f"e2e-{uuid4().hex[:12]}", "x" * longueur).status_code == attendu
