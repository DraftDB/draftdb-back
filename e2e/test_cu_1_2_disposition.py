"""CU 1.2 · Inviter un participant

Position et couleur des tables, enregistrées et diffusées. Le cahier de recette (DRAFTDB-104) n'est pas encore
disponible : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import canal, diagramme_d1, en_tete, importer, ouvrir, recevoir

pytestmark = pytest.mark.cu("1.2")


def _table(api, projet, id_table):
    tables = ouvrir(api, projet.id, projet.responsable)["diagramme"]["tables"]
    return next(t for t in tables if t["id"] == id_table)


def _deplacer(api, projet, utilisateur, *tables):
    url = f"/api/projets/{projet.id}/disposition"
    return api.patch(url, json={"tables": list(tables)}, headers=en_tete(utilisateur))


def test_extra_deplacement_enregistre_et_recu(api, base_url, projet, i):
    """Un déplacement est enregistré et reçu par l'autre participant"""
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    with canal(base_url, projet.id, projet.concepteur2) as b:
        assert recevoir(b)["type"] == "auth_ok"
        r = _deplacer(
            api, projet, projet.responsable, {"id": i("t_cli"), "x": 512, "y": 64}, {"id": i("t_cmd"), "x": 8, "y": 9}
        )
        assert r.status_code == 200, r.text
        message = recevoir(b)
        assert (message["cible"], message["action"], message["recharger"]) == ("projet", "modification", False)
        assert message["numero_sequence"] == r.json()["numero_sequence"] == 2
        assert message["apres"] == {"disposition": r.json()["tables"]}
    assert (_table(api, projet, i("t_cli"))["x"], _table(api, projet, i("t_cli"))["y"]) == (512, 64)


def test_extra_renommer_ne_ramene_pas_la_table(api, base_url, projet, i):
    """Renommer une table déplacée par un autre ne la remet pas à son ancienne place"""
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    url = f"/api/projets/{projet.id}/tables/{i('t_cli')}"
    with canal(base_url, projet.id, projet.responsable) as a, canal(base_url, projet.id, projet.concepteur2) as b:
        assert recevoir(a)["type"] == "auth_ok" and recevoir(b)["type"] == "auth_ok"
        assert recevoir(a)["type"] == "connexion_ouverte"
        assert _deplacer(api, projet, projet.responsable, {"id": i("t_cli"), "x": 700, "y": 80}).status_code == 200
        r = api.patch(url, json={"nature": "renommer_table", "name": "acheteur"}, headers=en_tete(projet.concepteur2))
        assert r.status_code == 200, r.text
        for socket in (a, b):
            assert recevoir(socket)["cible"] == "projet"
            apres = recevoir(socket)["apres"]
            assert (apres["name"], apres["x"], apres["y"]) == ("acheteur", 700, 80)


def test_extra_relecteur_ne_deplace_pas(api, projet, i):
    """Un relecteur ne peut pas déplacer une table"""
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    r = _deplacer(api, projet, projet.relecteur, {"id": i("t_cli"), "x": 1})
    assert r.status_code == 403, r.text
    assert _table(api, projet, i("t_cli"))["x"] == 10
