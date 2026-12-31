"""CU 2.9 · Répondre dans une discussion

Attendus : cahier des charges (CU 2.9, EX-10, EX-11), dossier de conception (RG-25 à RG-27). Il n'y a pas encore de cahier
de recette pour ce CU : tous les tests sont « extra ».
"""

from uuid import uuid4

import pytest

from e2e.donnees import deux_canaux, en_meme_temps, en_tete, recevoir, supprimer_table
from e2e.test_cu_2_8_ouvrir_discussion import _appeler, _lister, _ouvrir, d1  # noqa: F401 (fixture)

pytestmark = pytest.mark.cu("2.9")


@pytest.fixture
def fil(api, d1, i):
    return _ouvrir(api, d1, i("t_cli"))


def _repondre(api, projet, fil, contenu="Parce que.", qui=None):
    chemin = f"/{fil['id_discussion']}/messages"
    return _appeler(api, projet, "POST", chemin, qui or projet.concepteur2, {"contenu": contenu})


def test_extra_reponse_vue_en_direct(api, base_url, d1, fil):
    """La réponse s'ajoute à la suite du fil chez tous les participants, avec sa date et son auteur"""
    with deux_canaux(base_url, d1.id, d1.relecteur, d1.concepteur2) as (a, _, b):
        r = _repondre(api, d1, fil)
        assert r.status_code == 201, r.text
        for socket in (a, b):
            assert recevoir(socket) == {"type": "discussion", "discussion": r.json()}
    premier, reponse = r.json()["messages"]
    assert [premier] == fil["messages"]
    assert (reponse["contenu"], reponse["id_auteur"]) == ("Parce que.", str(d1.concepteur2))
    assert reponse["date_envoi"] > premier["date_envoi"]
    assert _lister(api, d1) == [r.json()]


def test_extra_reponses_simultanees(api, base_url, d1, fil):
    """Des réponses envoyées en même temps sont toutes gardées, dans l'ordre de leurs dates"""
    textes = [f"Réponse {n}" for n in range(8)]
    reponses = en_meme_temps(base_url, [lambda client, t=t: _repondre(client, d1, fil, t) for t in textes])
    assert [r.status_code for r in reponses] == [201] * 8
    # Chaque réponse voit toutes celles écrites avant elle : 2, 3, … 9 messages.
    assert sorted(len(r.json()["messages"]) for r in reponses) == list(range(2, 10))
    (final,) = _lister(api, d1)
    assert {m["contenu"] for m in final["messages"][1:]} == set(textes)
    dates = [m["date_envoi"] for m in final["messages"]]
    assert dates == sorted(set(dates))
    for r in reponses:
        recus = r.json()["messages"]
        assert recus == final["messages"][: len(recus)], "Un fil ne fait que s'allonger"


def test_extra_element_supprime(api, d1, fil, i):
    """On peut encore répondre quand la table a été supprimée"""
    supprimer_table(api, d1.id, d1.responsable, i("t_cli"))
    r = _repondre(api, d1, fil)
    assert r.status_code == 201, r.text
    assert r.json()["element"]["supprime"] is True


@pytest.mark.parametrize("contenu", [None, "", "   \n "], ids=["absent", "vide", "espaces"])
def test_extra_message_vide(api, d1, fil, contenu):
    """La réponse ne peut pas être vide"""
    assert _repondre(api, d1, fil, contenu).status_code == 422
    assert _lister(api, d1) == [fil]


def test_extra_droits(api, d1, fil):
    """Tout participant peut répondre, quel que soit son rôle ; un étranger non"""
    for qui in (d1.responsable, d1.concepteur2, d1.relecteur):
        assert _repondre(api, d1, fil, qui=qui).status_code == 201
    assert _repondre(api, d1, fil, qui=d1.etranger).status_code == 403
    assert _repondre(api, d1, fil, qui=d1.inconnu).status_code == 401


def test_extra_discussion_d_un_autre_projet(api, base, d1, fil):
    """Un fil d'un autre projet est introuvable, comme un fil inconnu"""
    autre = uuid4()
    base.executer(
        "INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, :nom, :r)",
        p=autre,
        nom=f"Autre {autre.hex[:8]}",
        r=d1.responsable,
    )
    for id_projet, id_discussion in ((autre, fil["id_discussion"]), (d1.id, uuid4())):
        r = api.post(
            f"/api/projets/{id_projet}/discussions/{id_discussion}/messages",
            json={"contenu": "x"},
            headers=en_tete(d1.responsable),
        )
        assert r.status_code == 404, r.text
    assert _lister(api, d1) == [fil]
