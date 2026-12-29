"""CU 1.2 · Inviter un participant

Présence, déplacements en direct et curseurs. Le cahier de recette (DRAFTDB-104) n'est pas encore disponible : tous
les tests sont « extra ».
"""

import json

import pytest

from e2e.donnees import canal, deux_canaux, diagramme_d1, importer, ouvrir, recevoir

pytestmark = pytest.mark.cu("1.2")


def _envoyer(socket, **message):
    socket.send(json.dumps(message))


def test_extra_presence_deplacement_et_curseur_relayes(base_url, projet):
    """La sélection, le déplacement en cours et le curseur sont vus par l'autre participant"""
    with deux_canaux(base_url, projet.id, projet.responsable, projet.concepteur2) as (a, accueil_a, b):
        auteur = {"id_connexion": accueil_a["id_connexion"], "id_utilisateur": str(projet.responsable)}
        for message in (
            {"type": "presence", "id_element": "tbl_client"},
            {"type": "deplacement", "numero_sequence": 0, "tables": [{"id": "tbl_client", "x": 130, "y": 42}]},
            {"type": "curseur", "x": 512.5, "y": 88},
        ):
            _envoyer(a, **message)
            assert recevoir(b) == {**message, **auteur}


def test_extra_relecteur_ne_deplace_pas_en_direct(base_url, projet):
    """Un relecteur reçoit une erreur s'il envoie un déplacement, et reste connecté"""
    with canal(base_url, projet.id, projet.relecteur) as socket:
        assert recevoir(socket)["type"] == "auth_ok"
        _envoyer(socket, type="deplacement", numero_sequence=0, tables=[{"id": "a", "x": 1, "y": 2}])
        assert recevoir(socket)["code"] == "DROIT_INSUFFISANT"
        _envoyer(socket, type="inconnu")
        assert recevoir(socket)["code"] == "TYPE_INCONNU"


def test_extra_auteur_coupe_en_plein_glisser(api, base, base_url, projet, i):
    """L'auteur d'un glisser se déconnecte : les autres l'apprennent et la table garde sa position enregistrée"""
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    operations = base.nb_operations(projet.id)
    with canal(base_url, projet.id, projet.concepteur2) as b:
        assert recevoir(b)["type"] == "auth_ok"
        with canal(base_url, projet.id, projet.responsable) as a:
            accueil = recevoir(a)
            assert recevoir(b)["type"] == "connexion_ouverte"
            _envoyer(a, type="deplacement", numero_sequence=1, tables=[{"id": i("t_cli"), "x": 900, "y": 900}])
            assert recevoir(b)["type"] == "deplacement"
        assert recevoir(b) == {"type": "connexion_fermee", "id_connexion": accueil["id_connexion"]}
    tables = ouvrir(api, projet.id, projet.responsable)["diagramme"]["tables"]
    client = next(t for t in tables if t["id"] == i("t_cli"))
    assert (client["x"], client["y"]) == (10, 20)
    assert base.nb_operations(projet.id) == operations
