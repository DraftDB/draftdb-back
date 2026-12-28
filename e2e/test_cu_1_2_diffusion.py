"""CU 1.2 · Inviter un participant

Diffusion des modifications du schéma : A écrit, B reçoit. Le cahier de recette (DRAFTDB-104) n'est pas encore
disponible : tous les tests sont « extra ».
"""

from contextlib import contextmanager

import pytest

from e2e.donnees import (
    ajouter_table,
    canal,
    cle,
    diagramme_d1,
    en_meme_temps,
    en_tete,
    importer,
    ouvrir,
    recevoir,
    relation_commande_client,
    supprimer_table,
    table,
    table_client,
    table_commande,
)

pytestmark = pytest.mark.cu("1.2")


@contextmanager
def observateur(base_url, id_projet, id_utilisateur):
    with canal(base_url, id_projet, id_utilisateur) as socket:
        assert recevoir(socket)["type"] == "auth_ok"
        yield socket


def _table_du_get(api, projet, id_table):
    tables = ouvrir(api, projet.id, projet.responsable)["diagramme"]["tables"]
    return next(t for t in tables if t["id"] == id_table)


def _simple(i, prefixe, nom):
    return table(i(prefixe), nom, [cle(i(f"c_{prefixe}"))])


def test_extra_chaque_modification_est_recue(api, base_url, projet, i):
    """L'autre participant reçoit chaque modification, dans l'ordre et conforme à ce que renvoie le serveur"""
    url, auteur = f"/api/projets/{projet.id}", en_tete(projet.responsable)
    with observateur(base_url, projet.id, projet.concepteur2) as b:

        def recu(cible, action, id_entite, recharger=False):
            message = recevoir(b)
            assert message["type"] == "operation_appliquee", message
            assert (message["cible"], message["action"], message["id_entite"]) == (cible, action, id_entite)
            assert message["recharger"] is recharger and message["id_auteur"] == str(projet.responsable)
            return message

        ajouter_table(api, projet.id, projet.responsable, table_client(i))
        m = recu("table", "ajout", i("t_cli"))
        assert m["numero_sequence"] == 1 and m["apres"]["name"] == "client"

        ajouter_table(api, projet.id, projet.responsable, table_commande(i))
        recu("table", "ajout", i("t_cmd"))

        r = api.post(f"{url}/relations", json=relation_commande_client(i), headers=auteur)
        assert r.status_code == 201, r.text
        assert recu("relation", "ajout", i("r_cmd_cli"))["apres"] == r.json()["relation"]

        changement = {"nature": "renommer_table", "name": "clients"}
        r = api.patch(f"{url}/tables/{i('t_cli')}", json=changement, headers=auteur)
        assert r.status_code == 200, r.text
        m = recu("table", "modification", i("t_cli"))
        assert m["apres"] == r.json()["table"] == _table_du_get(api, projet, i("t_cli"))

        changement = {"nature": "renommer_colonne", "id_colonne": i("c_cli_nom"), "name": "nom_complet"}
        r = api.patch(f"{url}/tables/{i('t_cli')}", json=changement, headers=auteur)
        assert r.status_code == 200, r.text
        m = recu("colonne", "modification", i("c_cli_nom"))
        assert m["apres"] == _table_du_get(api, projet, i("t_cli"))

        r = api.delete(f"{url}/relations/{i('r_cmd_cli')}", headers=auteur)
        assert r.status_code == 200, r.text
        assert recu("relation", "suppression", i("r_cmd_cli"))["apres"] is None

        supprimer_table(api, projet.id, projet.responsable, i("t_cmd"))
        assert recu("table", "suppression", i("t_cmd"))["apres"] is None

        ajouter_table(api, projet.id, projet.responsable, table_commande(i))  # restauration
        assert recu("table", "ajout", i("t_cmd"), recharger=True)["numero_sequence"] == 8


def test_extra_import_recu_avec_demande_de_rechargement(api, base_url, projet, i):
    """Après un import, l'autre participant reçoit le résumé et doit recharger"""
    with observateur(base_url, projet.id, projet.concepteur2) as b:
        importer(api, projet.id, projet.responsable, diagramme_d1(i))
        message = recevoir(b)
        assert (message["cible"], message["action"], message["id_entite"]) == ("projet", "import", None)
        assert message["recharger"] is True and message["apres"]["tables"] == 2


def test_extra_auteur_recoit_aussi_son_operation(api, base_url, projet, i):
    """L'auteur d'une modification la reçoit aussi sur son canal"""
    with observateur(base_url, projet.id, projet.responsable) as a:
        ajouter_table(api, projet.id, projet.responsable, _simple(i, "t_a", "a"))
        assert recevoir(a)["id_entite"] == i("t_a")


def test_extra_une_ecriture_refusee_n_est_pas_diffusee(api, base_url, projet, i):
    """Une modification refusée n'est envoyée à personne"""
    url = f"/api/projets/{projet.id}/tables"
    with observateur(base_url, projet.id, projet.concepteur2) as b:
        r = api.post(url, json=_simple(i, "t_a", "a"), headers=en_tete(projet.relecteur))
        assert r.status_code == 403
        r = api.post(url, json={"id": i("t_a")}, headers=en_tete(projet.responsable))
        assert r.status_code == 422
        ajouter_table(api, projet.id, projet.responsable, _simple(i, "t_b", "b"))
        message = recevoir(b)
        assert message["id_entite"] == i("t_b") and message["numero_sequence"] == 1


def test_extra_le_relecteur_recoit_tout(api, base_url, projet, i):
    """Un relecteur reçoit les modifications, sans pouvoir en faire"""
    with observateur(base_url, projet.id, projet.relecteur) as b:
        ajouter_table(api, projet.id, projet.responsable, _simple(i, "t_a", "a"))
        assert recevoir(b)["id_entite"] == i("t_a")
        url = f"/api/projets/{projet.id}/tables"
        assert api.post(url, json=_simple(i, "t_b", "b"), headers=en_tete(projet.relecteur)).status_code == 403


def test_extra_ecritures_simultanees_sans_trou(base_url, projet, i):
    """20 modifications simultanées arrivent toutes, avec des numéros sans trou"""
    url = f"/api/projets/{projet.id}/tables"

    def appel(rang):
        corps = _simple(i, f"t_{rang:02d}", f"table_{rang}")
        return lambda client: client.post(url, json=corps, headers=en_tete(projet.responsable))

    with observateur(base_url, projet.id, projet.concepteur2) as b:
        reponses = en_meme_temps(base_url, [appel(rang) for rang in range(20)])
        assert [r.status_code for r in reponses] == [201] * 20
        # Deux tâches de fond peuvent partir dans le désordre : le client trie par numéro.
        assert sorted(recevoir(b)["numero_sequence"] for _ in range(20)) == list(range(1, 21))
