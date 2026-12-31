"""CU 2.8 · Ouvrir une discussion sur une table ou une colonne

Attendus : cahier des charges (CU 2.8, EX-10, EX-12), dossier de conception (RG-25, RG-26, RG-29). Il n'y a pas encore de
cahier de recette pour ce CU : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import cle, deux_canaux, diagramme_d1, en_tete, importer, recevoir, supprimer_table, table

pytestmark = pytest.mark.cu("2.8")


@pytest.fixture
def d1(api, projet, i):
    """Projet avec les tables « client » et « commande », montées par l'import (CU 1.5)."""
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    return projet


def _appeler(api, projet, methode, chemin, qui, corps=None):
    return api.request(methode, f"/api/projets/{projet.id}/discussions{chemin}", json=corps, headers=en_tete(qui))


def _ouvrir(api, projet, id_element, contenu="Pourquoi ce choix ?", qui=None):
    corps = {"id_element": id_element, "contenu": contenu}
    r = _appeler(api, projet, "POST", "", qui or projet.relecteur, corps)
    assert r.status_code == 201, r.text
    return r.json()


def _lister(api, projet, suffixe=""):
    r = _appeler(api, projet, "GET", suffixe, projet.relecteur)
    assert r.status_code == 200, r.text
    return r.json()


def test_extra_ouverture_vue_en_direct(api, base, base_url, d1, i):
    """Le fil ouvert sur une colonne apparaît aussitôt chez tous les participants, auteur compris"""
    sequence = base.sequence(d1.id)
    with deux_canaux(base_url, d1.id, d1.relecteur, d1.concepteur2) as (a, _, b):
        ouverte = _ouvrir(api, d1, i("c_cli_nom"), "  Nom complet ou nom de famille ?  ")
        for socket in (a, b):
            assert recevoir(socket) == {"type": "discussion", "discussion": ouverte}
    assert ouverte["statut"] == "OUVERTE"
    assert ouverte["element"] == {"nature": "COLONNE", "nom": "nom", "nom_table": "client", "supprime": False}
    assert [m["contenu"] for m in ouverte["messages"]] == ["Nom complet ou nom de famille ?"]
    assert ouverte["messages"][0]["id_auteur"] == str(d1.relecteur)
    assert _lister(api, d1) == [ouverte]
    assert base.sequence(d1.id) == sequence, "Une discussion n'est pas une modification du schéma"


def test_extra_pendant_une_prise_de_main(api, d1, i):
    """Pendant une prise de main, tous les participants peuvent ouvrir une discussion"""
    r = api.post(f"/api/projets/{d1.id}/main/demandes", headers=en_tete(d1.responsable))
    assert r.json()["detenteur"] is not None, r.text
    _ouvrir(api, d1, i("t_cli"))


def test_extra_plusieurs_fils_sur_un_element(api, d1, i):
    """Un élément porte autant de fils que nécessaire, rendus du plus ancien au plus récent"""
    ouvertes = [_ouvrir(api, d1, i("t_cli"), f"Question {n}") for n in range(3)]
    assert _lister(api, d1) == ouvertes


def test_extra_fil_conserve_apres_renommage_et_suppression(api, d1, i):
    """Le fil suit la table renommée et reste quand elle est supprimée"""
    ouverte = _ouvrir(api, d1, i("t_cli"))
    r = api.patch(
        f"/api/projets/{d1.id}/tables/{i('t_cli')}",
        json={"nature": "renommer_table", "name": "acheteur"},
        headers=en_tete(d1.responsable),
    )
    assert r.status_code == 200, r.text
    supprimer_table(api, d1.id, d1.responsable, i("t_cli"))
    ouverte["element"] = {"nature": "TABLE", "nom": "acheteur", "nom_table": None, "supprime": True}
    assert _lister(api, d1) == [ouverte]


def test_extra_fil_conserve_apres_un_import(api, d1, i):
    """L'import qui remplace le schéma garde les discussions"""
    ouverte = _ouvrir(api, d1, i("t_cli"))
    autre = {"id": i("diag2"), "name": "Autre", "tables": [table(i("t_autre"), "autre", [cle(i("c_autre"))])]}
    importer(api, d1.id, d1.responsable, autre, confirme=True)
    ouverte["element"]["supprime"] = True
    assert _lister(api, d1) == [ouverte]


@pytest.mark.parametrize("contenu", [None, "", "   \n "], ids=["absent", "vide", "espaces"])
def test_extra_message_vide(api, d1, i, contenu):
    """Le premier message ne peut pas être vide"""
    r = _appeler(api, d1, "POST", "", d1.relecteur, {"id_element": i("t_cli"), "contenu": contenu})
    assert r.status_code == 422, r.text
    assert _lister(api, d1) == []


def test_extra_droits(api, d1, i):
    """Tout participant peut ouvrir et lire, quel que soit son rôle ; un étranger non"""
    for qui in (d1.responsable, d1.concepteur2, d1.relecteur):
        _ouvrir(api, d1, i("t_cli"), qui=qui)
    corps = {"id_element": i("t_cli"), "contenu": "x"}
    for qui, attendu in ((d1.etranger, 403), (d1.inconnu, 401)):
        assert _appeler(api, d1, "POST", "", qui, corps).status_code == attendu
        assert _appeler(api, d1, "GET", "", qui).status_code == attendu
    assert len(_lister(api, d1)) == 3
