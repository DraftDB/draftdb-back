"""CU 2.10 · Clôturer une discussion

Attendus : cahier des charges (CU 2.10, EX-11, EX-13), dossier de conception (RG-26, RG-27, vue 5 du MCD). Il n'y a pas
encore de cahier de recette pour ce CU : tous les tests sont « extra ».
"""

from uuid import uuid4

import pytest

from e2e.donnees import deux_canaux, en_meme_temps, recevoir
from e2e.test_cu_2_8_ouvrir_discussion import _appeler, _lister, _ouvrir, d1  # noqa: F401 (fixture)
from e2e.test_cu_2_9_repondre_discussion import _repondre, fil  # noqa: F401 (fixture)
from e2e.test_cu_3_1_creer_version import _creer

pytestmark = pytest.mark.cu("2.10")


def _cloturer(api, projet, fil, decision="On garde.", qui=None):
    chemin = f"/{fil['id_discussion']}/cloture"
    return _appeler(api, projet, "POST", chemin, qui or projet.concepteur2, {"decision": decision})


def _version(api, projet, nom):
    r = _creer(api, projet.id, projet.responsable, nom=nom)
    assert r.status_code == 201, r.text
    return r.json()["id_version"]


@pytest.mark.parametrize(("decision", "attendu"), [("  On garde. ", "On garde."), (" ", None)], ids=["avec", "sans"])
def test_extra_cloture_vue_en_direct(api, base_url, d1, fil, decision, attendu):
    """Le fil passe réglé chez tous les participants, avec qui l'a clôturé, quand, et la décision si elle est donnée"""
    with deux_canaux(base_url, d1.id, d1.relecteur, d1.concepteur2) as (a, _, b):
        r = _cloturer(api, d1, fil, decision)
        assert r.status_code == 200, r.text
        for socket in (a, b):
            assert recevoir(socket) == {"type": "discussion", "discussion": r.json()}
    assert r.json()["statut"] == "REGLEE"
    premier, cloture = r.json()["messages"]
    assert (cloture["nature"], cloture["contenu"], cloture["id_auteur"]) == ("CLOTURE", attendu, str(d1.concepteur2))
    assert cloture["date_envoi"] > premier["date_envoi"]


def test_extra_plus_de_reponse_apres_la_cloture(api, d1, fil):
    """On ne répond pas dans une discussion réglée, qui reste consultable"""
    reglee = _cloturer(api, d1, fil).json()
    for r in (_repondre(api, d1, fil), _cloturer(api, d1, fil)):
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "DISCUSSION_REGLEE"
    assert _lister(api, d1) == [reglee]


def test_extra_repondre_et_cloturer_en_meme_temps(api, base_url, d1, i):
    """Une réponse envoyée pendant la clôture passe avant elle ou est refusée, jamais après"""
    for _ in range(10):
        fil = _ouvrir(api, d1, i("t_cli"))
        *reponses, cloture = en_meme_temps(
            base_url,
            [
                lambda client, f=fil: _repondre(client, d1, f),
                lambda client, f=fil: _repondre(client, d1, f),
                lambda client, f=fil: _cloturer(client, d1, f),
            ],
        )
        assert cloture.status_code == 200, cloture.text
        assert {r.status_code for r in reponses} <= {201, 409}
        final = next(d for d in _lister(api, d1) if d["id_discussion"] == fil["id_discussion"])
        natures = [m["nature"] for m in final["messages"]]
        assert natures == ["MESSAGE"] * (1 + [r.status_code for r in reponses].count(201)) + ["CLOTURE"]
        assert final["statut"] == "REGLEE"


def test_extra_clotures_simultanees(api, base_url, d1, fil):
    """Quatre clôtures en même temps : une seule est enregistrée"""
    reponses = en_meme_temps(base_url, [lambda client: _cloturer(client, d1, fil)] * 4)
    assert sorted(r.status_code for r in reponses) == [200, 409, 409, 409]
    (final,) = _lister(api, d1)
    assert [m["nature"] for m in final["messages"]] == ["MESSAGE", "CLOTURE"]


def test_extra_discussions_d_une_version(api, d1, fil, i):
    """En consultant une version, on retrouve les discussions telles qu'elles étaient à sa date"""
    avant = _version(api, d1, "v1")
    repondu = _repondre(api, d1, fil).json()
    ouverte = _version(api, d1, "v2")
    reglee = _cloturer(api, d1, fil).json()
    apres = _version(api, d1, "v3")
    autre = _ouvrir(api, d1, i("t_cmd"))
    assert _lister(api, d1, f"?id_version={avant}") == [fil]
    assert _lister(api, d1, f"?id_version={ouverte}") == [repondu]
    assert _lister(api, d1, f"?id_version={apres}") == [reglee]
    assert _lister(api, d1) == [reglee, autre]


def test_extra_version_introuvable(api, d1):
    """Les discussions d'une version inconnue répondent 404"""
    r = _appeler(api, d1, "GET", f"?id_version={uuid4()}", d1.relecteur)
    assert r.status_code == 404, r.text


def test_extra_droits(api, d1, i):
    """Tout participant peut clôturer, quel que soit son rôle ; un étranger non"""
    for qui in (d1.responsable, d1.concepteur2, d1.relecteur):
        assert _cloturer(api, d1, _ouvrir(api, d1, i("t_cli")), qui=qui).status_code == 200
    fil = _ouvrir(api, d1, i("t_cli"))
    assert _cloturer(api, d1, fil, qui=d1.etranger).status_code == 403
    assert _cloturer(api, d1, fil, qui=d1.inconnu).status_code == 401
