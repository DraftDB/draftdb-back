"""CU 2.1 · Ajouter une table

Attendus : cahier de recette du sprint 1 (CU 2.1) et dossier de conception V1.5, § 4.4 et § 5.1.6.
Route : POST /api/projets/{id_projet}/tables.
"""

import pytest

from e2e.donnees import cle, colonne, en_tete, ouvrir, supprimer_table, table, table_commande

pytestmark = pytest.mark.cu("2.1")


def _ajouter(api, id_projet, utilisateur, corps):
    return api.post(f"/api/projets/{id_projet}/tables", json=corps, headers=en_tete(utilisateur))


def _existe(base, id_table) -> bool:
    return base.valeur("SELECT count(*) FROM element_schema WHERE id_element = :t", t=id_table) == 1


def test_t01_ajout_d_une_table_avec_cle_primaire(api, base, projet, i):
    """Ajout d'une table avec clé primaire

    Référence : CU 2.1, scénario 1-7, RG-08, RG-09, RG-16, P4 ; § 4.4.9 (données écrites), § 5.1.6 (sortie 201).
    L'affichage dans l'éditeur se vérifie dans l'éditeur.
    """
    s = base.sequence(projet.id)

    r = _ajouter(api, projet.id, projet.responsable, table_commande(i))

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert reponse["table"]["id"] == i("t_cmd")
    assert reponse["numero_sequence"] == s + 1
    assert not reponse["avertissement"]
    assert reponse["avertissements"] == []
    colonnes = base.lignes(
        "SELECT id_element, nom, rang FROM colonne WHERE id_table = :t ORDER BY rang", t=i("t_cmd")
    )
    assert [(c["id_element"], c["nom"], c["rang"]) for c in colonnes] == [
        (i("c_cmd_id"), "id", 1),
        (i("c_cmd_client"), "client_id", 2),
        (i("c_cmd_total"), "total", 3),
    ]
    assert base.valeur("SELECT count(*) FROM index_schema WHERE id_index = :x AND id_table = :t",
                       x=i("i_cmd_client"), t=i("t_cmd")) == 1
    operation = base.ligne(
        """SELECT cible, action, id_entite, numero_sequence, id_auteur,
                  horodatage IS NOT NULL AS date, donnees_apres IS NOT NULL AS etat_apres
           FROM operation WHERE id_projet = :p AND numero_sequence = :n""",
        p=projet.id,
        n=s + 1,
    )
    assert operation == {
        "cible": "table",
        "action": "ajout",
        "id_entite": i("t_cmd"),
        "numero_sequence": s + 1,
        "id_auteur": projet.responsable,
        "date": True,
        "etat_apres": True,
    }
    assert base.sequence(projet.id) == s + 1


def test_t02_table_sans_cle_primaire(api, base, projet, i):
    """Table sans clé primaire

    Référence : CU 2.1, EX-05, RG-12 (201 avec l'avertissement « table sans clé primaire », non bloquant).
    """
    journal = table(i("t_jrn"), "journal", [colonne(i("c_jrn_msg"), "message", "text")])

    r = _ajouter(api, projet.id, projet.responsable, journal)

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert reponse["avertissement"]["code"] == "TABLE_SANS_CLE_PRIMAIRE"
    assert "TABLE_SANS_CLE_PRIMAIRE" in {a["code"] for a in reponse["avertissements"]}
    assert "journal" in base.tables_actives(projet.id)


def test_t03_utilisateur_non_identifie_ou_inconnu(api, base, projet, i):
    """Utilisateur non identifié ou inconnu

    Référence : CU 2.1, tableau des erreurs (401, rien n'est modifié).
    """
    s = base.sequence(projet.id)

    sans_en_tete = api.post(f"/api/projets/{projet.id}/tables", json=table_commande(i))
    inconnu = _ajouter(api, projet.id, projet.inconnu, table_commande(i))

    assert sans_en_tete.status_code == 401
    assert inconnu.status_code == 401
    assert base.sequence(projet.id) == s
    assert not _existe(base, i("t_cmd"))


def test_t04_utilisateur_qui_n_est_pas_concepteur(api, base, projet, i):
    """Utilisateur qui n'est pas concepteur

    Référence : CU 2.1, RG-05, RG-06, EX-08 (403 pour le relecteur et pour le non-participant).
    """
    s = base.sequence(projet.id)

    relecteur = _ajouter(api, projet.id, projet.relecteur, table_commande(i))
    etranger = _ajouter(api, projet.id, projet.etranger, table_commande(i))

    assert relecteur.status_code == 403, relecteur.text
    assert etranger.status_code == 403, etranger.text
    assert base.sequence(projet.id) == s
    assert not _existe(base, i("t_cmd"))


@pytest.mark.parametrize("cas", ["colonne_sans_type", "nom_vide"])
def test_t05_table_invalide(api, base, projet, i, cas):
    """Table invalide

    Référence : CU 2.1, tableau des erreurs, P2 (422 avec un message, rien n'est créé).
    """
    corps = table_commande(i)
    if cas == "colonne_sans_type":
        del corps["fields"][1]["type"]
    else:
        corps["name"] = ""
    s = base.sequence(projet.id)

    r = _ajouter(api, projet.id, projet.responsable, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(projet.id) == s
    assert not _existe(base, i("t_cmd"))


def test_extra_nom_deja_pris_casse_ignoree(api, base, projet, i):
    """Nom de table déjà pris dans le projet, casse ignorée : 422

    Référence : CU 2.1, § 4.4.7, RG-10. Réserve du cahier (« nom de table déjà pris »).
    """
    assert _ajouter(api, projet.id, projet.responsable, table_commande(i)).status_code == 201
    doublon = table(i("t_cmd2"), "COMMANDE", [cle(i("c_cmd2_id"))])

    r = _ajouter(api, projet.id, projet.responsable, doublon)

    assert r.status_code == 422, r.text
    assert not _existe(base, i("t_cmd2"))


def test_extra_identifiant_deja_utilise(api, base, projet, i):
    """Identifiant ChartDB déjà présent en base, hors restauration : 422

    Référence : CU 2.1, § 4.4.7, P3, RG-09. Réserve du cahier (« identifiant ChartDB déjà présent »).
    """
    assert _ajouter(api, projet.id, projet.responsable, table_commande(i)).status_code == 201
    s = base.sequence(projet.id)
    meme_id = table(i("t_cmd"), "facture", [cle(i("c_fac_id"))])

    r = _ajouter(api, projet.id, projet.responsable, meme_id)

    assert r.status_code == 422, r.text
    assert base.sequence(projet.id) == s
    assert "facture" not in base.tables_actives(projet.id)


def test_extra_type_non_admis_pour_le_dialecte(api, base, projet, i):
    """Type de colonne non admis pour le dialecte du projet : 422

    Référence : CU 2.1, § 4.4.7, RG-11.
    """
    corps = table(i("t_typ"), "mesure", [cle(i("c_typ_id")), colonne(i("c_typ_v"), "valeur", "type_inexistant")])

    r = _ajouter(api, projet.id, projet.responsable, corps)

    assert r.status_code == 422, r.text
    assert not _existe(base, i("t_typ"))


def test_extra_valeur_refusee_par_la_base(api, base, projet, i):
    """Valeur refusée par la base (caractère NUL) : 422, rien n'est enregistré

    Référence : CU 2.1, § 4.4.7 (rollback). Réserve du cahier.
    """
    corps = table_commande(i)
    corps["comments"] = "commentaire\x00interdit"
    s = base.sequence(projet.id)

    r = _ajouter(api, projet.id, projet.responsable, corps)

    assert r.status_code == 422, r.text
    assert base.sequence(projet.id) == s
    assert not _existe(base, i("t_cmd"))


def test_extra_nom_reserve_avertissement(api, base, projet, i):
    """Nom réservé par MySQL ou PostgreSQL : table enregistrée, avec l'avertissement NOM_RESERVE

    Référence : CU 2.1, § 4.4.7, RG-10.
    """
    r = _ajouter(api, projet.id, projet.responsable, table(i("t_ord"), "order", [cle(i("c_ord_id"))]))

    assert r.status_code == 201, r.text
    assert "NOM_RESERVE" in {a["code"] for a in r.json()["avertissements"]}
    assert "order" in base.tables_actives(projet.id)


def test_extra_restauration_d_une_table_supprimee(api, base, projet, i):
    """Identifiant d'une table supprimée du même projet : la table est restaurée

    Référence : CU 2.1, § 4.4.7, RG-09, RG-15 (201, restauree à vrai), RG-16.
    """
    assert _ajouter(api, projet.id, projet.responsable, table_commande(i)).status_code == 201
    supprimer_table(api, projet.id, projet.responsable, i("t_cmd"))
    s = base.sequence(projet.id)

    r = _ajouter(api, projet.id, projet.responsable, table_commande(i))

    assert r.status_code == 201, r.text
    assert r.json()["restauree"] is True
    assert r.json()["numero_sequence"] == s + 1
    assert i("t_cmd") in {t["id"] for t in ouvrir(api, projet.id, projet.responsable)["diagramme"]["tables"]}


def test_extra_concepteur_non_responsable(api, base, projet, i):
    """Un concepteur qui n'est pas le responsable ajoute une table

    Référence : CU 2.1, RG-06, matrice des droits (§ 2.5) : le rôle de concepteur suffit.
    """
    r = _ajouter(api, projet.id, projet.concepteur2, table_commande(i))

    assert r.status_code == 201, r.text
    auteur = base.valeur(
        "SELECT id_auteur FROM operation WHERE id_projet = :p AND id_entite = :t", p=projet.id, t=i("t_cmd")
    )
    assert auteur == projet.concepteur2


def test_extra_ordre_403_avant_422(api, base, projet, i):
    """Ordre des contrôles : une table invalide envoyée par un non-concepteur reçoit 403, pas 422

    Référence : CU 2.1, § 4.4.7 (ordre 401, 403, 422), § 4.4.11.
    """
    corps = table_commande(i)
    corps["name"] = ""

    r = _ajouter(api, projet.id, projet.relecteur, corps)

    assert r.status_code == 403, r.text
