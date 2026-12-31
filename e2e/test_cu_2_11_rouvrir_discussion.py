"""CU 2.11 · Rouvrir une discussion

Attendus : cahier des charges (CU 2.11, EX-11), dossier de conception (RG-26, RG-27). Il n'y a pas encore de cahier de
recette pour ce CU : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import deux_canaux, en_meme_temps, recevoir
from e2e.test_cu_2_8_ouvrir_discussion import _appeler, _lister, _ouvrir, d1  # noqa: F401 (fixture)
from e2e.test_cu_2_9_repondre_discussion import _repondre, fil  # noqa: F401 (fixture)
from e2e.test_cu_2_10_cloturer_discussion import _cloturer, _version

pytestmark = pytest.mark.cu("2.11")


@pytest.fixture
def reglee(api, d1, fil):
    r = _cloturer(api, d1, fil)
    assert r.status_code == 200, r.text
    return r.json()


def _rouvrir(api, projet, fil, raison="Le besoin a changé.", qui=None):
    chemin = f"/{fil['id_discussion']}/reouverture"
    return _appeler(api, projet, "POST", chemin, qui or projet.relecteur, {"raison": raison})


@pytest.mark.parametrize(("raison", "attendu"), [(" Oubli. ", "Oubli."), (None, None)], ids=["avec", "sans"])
def test_extra_reouverture_vue_en_direct(api, base_url, d1, reglee, raison, attendu):
    """Le fil redevient ouvert chez tous les participants ; la décision notée à la clôture y reste"""
    with deux_canaux(base_url, d1.id, d1.relecteur, d1.concepteur2) as (a, _, b):
        r = _rouvrir(api, d1, reglee, raison)
        assert r.status_code == 200, r.text
        for socket in (a, b):
            assert recevoir(socket) == {"type": "discussion", "discussion": r.json()}
    assert r.json()["statut"] == "OUVERTE"
    *avant, reouverture = r.json()["messages"]
    assert avant == reglee["messages"]
    assert avant[-1]["contenu"] == "On garde."
    assert (reouverture["nature"], reouverture["contenu"]) == ("REOUVERTURE", attendu)
    assert reouverture["id_auteur"] == str(d1.relecteur)


def test_extra_repondre_apres_la_reouverture(api, d1, reglee):
    """Une fois le fil rouvert, les participants peuvent de nouveau y répondre"""
    assert _repondre(api, d1, reglee).status_code == 409
    assert _rouvrir(api, d1, reglee).status_code == 200
    assert _repondre(api, d1, reglee).status_code == 201


def test_extra_seule_une_discussion_reglee(api, d1, fil):
    """Seule une discussion réglée peut être rouverte"""
    r = _rouvrir(api, d1, fil)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "DISCUSSION_OUVERTE"
    assert _lister(api, d1) == [fil]


def test_extra_reouvertures_simultanees(api, base_url, d1, reglee):
    """Quatre réouvertures en même temps : une seule est enregistrée"""
    reponses = en_meme_temps(base_url, [lambda client: _rouvrir(client, d1, reglee)] * 4)
    assert sorted(r.status_code for r in reponses) == [200, 409, 409, 409]
    (final,) = _lister(api, d1)
    assert [m["nature"] for m in final["messages"]] == ["MESSAGE", "CLOTURE", "REOUVERTURE"]


def test_extra_version_d_avant_la_reouverture(api, d1, reglee):
    """Dans la version prise entre la clôture et la réouverture, le fil reste réglé"""
    version = _version(api, d1, "v1")
    rouverte = _rouvrir(api, d1, reglee).json()
    assert _lister(api, d1, f"?id_version={version}") == [reglee]
    assert _lister(api, d1, f"?id_version={_version(api, d1, 'v2')}") == [rouverte]


def test_extra_droits(api, d1, i):
    """Tout participant peut rouvrir, quel que soit son rôle ; un étranger non"""
    for qui in (d1.responsable, d1.concepteur2, d1.relecteur):
        fil = _ouvrir(api, d1, i("t_cli"))
        _cloturer(api, d1, fil)
        assert _rouvrir(api, d1, fil, qui=qui).status_code == 200
    _cloturer(api, d1, fil)
    assert _rouvrir(api, d1, fil, qui=d1.etranger).status_code == 403
    assert _rouvrir(api, d1, fil, qui=d1.inconnu).status_code == 401
