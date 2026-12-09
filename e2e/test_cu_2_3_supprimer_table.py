"""CU 2.3 · Supprimer une table

Attendus : cahier de recette du sprint 1 (CU 2.3) et dossier de conception V1.3, § 4.5 et § 5.1.7.
Route : DELETE /api/projets/{id_projet}/tables/{id_table}.
"""

import pytest

from e2e.donnees import ajouter_table, cle, diagramme_d1, en_tete, ids_de, importer, ouvrir, table

pytestmark = pytest.mark.cu("2.3")


@pytest.fixture
def p1(api, projet, i):
    """P1 du cahier : T1 « client » (clé primaire, un index) et T3 « commande », qui référence T1 par une clé étrangère.

    Préparé par la route d'import (CU 1.5), seule à créer des relations à ce jour. Dans les données,
    T1 = table ``t_cli`` et T3 = table ``t_cmd``.
    """
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    return projet


def _supprimer(api, id_projet, id_table, utilisateur=None, confirme=None):
    params = {} if confirme is None else {"confirme_suppression": confirme}
    return api.delete(
        f"/api/projets/{id_projet}/tables/{id_table}",
        params=params,
        headers=en_tete(utilisateur) if utilisateur else {},
    )


def _elements_supprimes(base, *ids) -> dict:
    lignes = base.lignes(
        "SELECT id_element, date_suppression FROM element_schema WHERE id_element = ANY(:ids)", ids=list(ids)
    )
    return {l["id_element"]: l["date_suppression"] for l in lignes}


def _t1_active(base, i) -> bool:
    return _elements_supprimes(base, i("t_cli")).get(i("t_cli"), "absente") is None


def test_t01_premier_appel_sans_confirmation(api, base, p1, i):
    """Premier appel sans confirmation

    Référence : CU 2.3, scénario 4-5, P2 ; § 5.1.7 (409 CONFIRMATION_REQUISE, cles_etrangeres, index).
    """
    s = base.sequence(p1.id)
    operations = base.nb_operations(p1.id)

    r = _supprimer(api, p1.id, i("t_cli"), p1.responsable)

    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "CONFIRMATION_REQUISE"
    assert ids_de(detail["cles_etrangeres"]) == {i("r_cmd_cli")}
    assert ids_de(detail["index"]) == {i("i_cli_pk")}
    etats = _elements_supprimes(base, i("t_cli"), i("c_cli_id"), i("c_cli_nom"), i("c_cli_email"))
    assert len(etats) == 4 and all(d is None for d in etats.values())
    assert base.sequence(p1.id) == s
    assert base.nb_operations(p1.id) == operations


def test_t02_second_appel_avec_confirmation(api, base, p1, i):
    """Second appel avec confirmation

    Référence : CU 2.3, scénario 6-7, RG-16, P4 (suppression logique, opération avec l'état avant).
    """
    assert _supprimer(api, p1.id, i("t_cli"), p1.responsable).status_code == 409
    s = base.sequence(p1.id)

    r = _supprimer(api, p1.id, i("t_cli"), p1.responsable, confirme=True)

    assert r.status_code == 200, r.text
    assert r.json()["id_table"] == i("t_cli")
    assert r.json()["numero_sequence"] == s + 1
    etats = _elements_supprimes(base, i("t_cli"), i("c_cli_id"), i("c_cli_nom"), i("c_cli_email"))
    assert len(etats) == 4, "Aucune ligne ne doit être effacée"
    assert all(d is not None for d in etats.values())
    assert base.sequence(p1.id) == s + 1
    operation = base.ligne(
        """SELECT cible, action, id_entite, numero_sequence, id_auteur,
                  horodatage IS NOT NULL AS date, donnees_avant IS NOT NULL AS etat_avant
           FROM operation WHERE id_projet = :p AND numero_sequence = :n""",
        p=p1.id,
        n=s + 1,
    )
    assert operation == {
        "cible": "table",
        "action": "suppression",
        "id_entite": i("t_cli"),
        "numero_sequence": s + 1,
        "id_auteur": p1.responsable,
        "date": True,
        "etat_avant": True,
    }


def test_t03_utilisateur_non_identifie_ou_inconnu(api, base, p1, i):
    """Utilisateur non identifié ou inconnu

    Référence : CU 2.3, tableau des erreurs (401, rien n'est modifié).
    """
    s = base.sequence(p1.id)

    sans_en_tete = _supprimer(api, p1.id, i("t_cli"), confirme=True)
    inconnu = _supprimer(api, p1.id, i("t_cli"), p1.inconnu, confirme=True)

    assert sans_en_tete.status_code == 401
    assert inconnu.status_code == 401
    assert _t1_active(base, i)
    assert base.sequence(p1.id) == s


def test_t04_non_participant_ou_non_concepteur(api, base, p1, i):
    """Non-participant ou non concepteur

    Référence : CU 2.3, RG-05, EX-08, RG-06 (403 dans tous les cas, sans liste de liens).
    """
    s = base.sequence(p1.id)

    reponses = [
        _supprimer(api, p1.id, i("t_cli"), p1.etranger),
        _supprimer(api, p1.id, i("t_cli"), p1.relecteur, confirme=True),
        _supprimer(api, p1.id, i("t_cli"), p1.relecteur),
    ]

    assert [r.status_code for r in reponses] == [403, 403, 403]
    for r in reponses:
        detail = r.json().get("detail")
        assert not (isinstance(detail, dict) and ("cles_etrangeres" in detail or "index" in detail))
    assert _t1_active(base, i)
    assert base.sequence(p1.id) == s


def test_t05_affichage_apres_suppression():
    """Affichage après suppression

    Référence : CU 2.3, scénario 8 (la table est retirée du diagramme de l'éditeur, les autres gardent leur place).
    """
    pytest.skip("Manuel : affichage dans l'éditeur ; la partie serveur est couverte par test_extra_etat_apres_suppression")


def test_extra_etat_apres_suppression(api, p1, i):
    """État renvoyé à l'ouverture après la suppression : table et relation absentes, autres tables à leur place

    Référence : CU 2.3, scénario 8 (côté serveur), RG-15 (index et relations disparaissent avec leur table).
    Réserve du cahier (« sort des relations liées »).
    """
    avant = {t["id"]: t for t in ouvrir(api, p1.id, p1.responsable)["diagramme"]["tables"]}
    assert _supprimer(api, p1.id, i("t_cli"), p1.responsable, confirme=True).status_code == 200

    apres = ouvrir(api, p1.id, p1.responsable)["diagramme"]

    tables = {t["id"]: t for t in apres["tables"]}
    assert set(tables) == {i("t_cmd")}
    assert (tables[i("t_cmd")]["x"], tables[i("t_cmd")]["y"]) == (avant[i("t_cmd")]["x"], avant[i("t_cmd")]["y"])
    assert apres["relationships"] == []


def test_extra_confirmation_meme_sans_lien(api, base, projet, i):
    """Table sans aucun lien : le premier appel demande quand même la confirmation (409, listes vides)

    Référence : CU 2.3, § 4.5.4 (« le premier appel ne supprime jamais rien »). Réserve du cahier.
    """
    ajouter_table(api, projet.id, projet.responsable, table(i("t_seule"), "seule", []))

    r = _supprimer(api, projet.id, i("t_seule"), projet.responsable)

    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "CONFIRMATION_REQUISE"
    assert detail["cles_etrangeres"] == [] and detail["index"] == []
    assert "seule" in base.tables_actives(projet.id)


def test_extra_nom_libere_apres_suppression(api, base, p1, i):
    """Le nom d'une table supprimée est de nouveau disponible

    Référence : CU 2.3 et 2.1, RG-10 (unicité entre tables ACTIVES). Réserve du cahier.
    """
    assert _supprimer(api, p1.id, i("t_cli"), p1.responsable, confirme=True).status_code == 200

    r = api.post(
        f"/api/projets/{p1.id}/tables",
        json=table(i("t_cli2"), "client", [cle(i("c_cli2_id"))]),
        headers=en_tete(p1.responsable),
    )

    assert r.status_code == 201, r.text
