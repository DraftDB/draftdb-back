"""CU 1.6 · Ouvrir un projet

Attendus : cahier de recette du sprint 1 (CU 1.6) et dossier de conception V1.5, § 4.3 et § 5.1.5.
Route : GET /api/projets/{id_projet}.
"""

import pytest

from e2e.donnees import cle, diagramme_d1, en_tete, importer, supprimer_table, table

pytestmark = pytest.mark.cu("1.6")


@pytest.fixture
def p1(api, projet, i):
    """P1 du cahier : T1 « client » (id, nom, email), T2 « commande », reliées ; T3 « archive » supprimée logiquement.

    Préparé par les routes d'import (CU 1.5) et de suppression (CU 2.3) : seule l'import crée des relations.
    """
    archive = table(i("t_arc"), "archive", [cle(i("c_arc_id"))])
    importer(api, projet.id, projet.responsable, diagramme_d1(i, archive))
    supprimer_table(api, projet.id, projet.responsable, i("t_arc"))
    return projet


def _ouvrir(api, id_projet, utilisateur=None):
    return api.get(f"/api/projets/{id_projet}", headers=en_tete(utilisateur) if utilisateur else {})


def test_t01_ouverture_par_le_responsable(api, base, p1, i):
    """Ouverture par le responsable

    Référence : CU 1.6, scénario 1-7, EX-07, RG-09, P1, P2 ; § 5.1.5 (sortie 200). L'affichage dans l'éditeur
    se vérifie dans l'éditeur.
    """
    s = base.sequence(p1.id)
    operations, evenements = base.nb_operations(p1.id), base.nb_evenements(p1.id)

    r = _ouvrir(api, p1.id, p1.responsable)

    assert r.status_code == 200, r.text
    projet_ouvert = r.json()
    assert {"id_projet", "nom", "description", "type_base", "numero_sequence", "diagramme"} <= set(projet_ouvert)
    assert projet_ouvert["id_projet"] == str(p1.id)
    assert projet_ouvert["numero_sequence"] == s
    tables = {t["id"]: t for t in projet_ouvert["diagramme"]["tables"]}
    assert set(tables) == {i("t_cli"), i("t_cmd")}
    assert [c["name"] for c in tables[i("t_cli")]["fields"]] == ["id", "nom", "email"]
    assert [c["id"] for c in tables[i("t_cli")]["fields"]] == [i("c_cli_id"), i("c_cli_nom"), i("c_cli_email")]
    relations = projet_ouvert["diagramme"]["relationships"]
    assert [rel["id"] for rel in relations] == [i("r_cmd_cli")]
    assert relations[0]["sourceFieldId"] == i("c_cmd_client")
    assert relations[0]["targetFieldId"] == i("c_cli_id")
    # Lecture seule
    assert base.sequence(p1.id) == s
    assert base.nb_operations(p1.id) == operations
    assert base.nb_evenements(p1.id) == evenements


def test_t02_ouverture_par_un_participant(api, p1):
    """Ouverture par un participant

    Référence : CU 1.6, RG-05, EX-08 (un participant non responsable ouvre le projet).
    """
    par_responsable = _ouvrir(api, p1.id, p1.responsable)
    par_relecteur = _ouvrir(api, p1.id, p1.relecteur)

    assert par_relecteur.status_code == 200, par_relecteur.text
    assert par_relecteur.json() == par_responsable.json()


def test_t03_utilisateur_non_identifie_ou_inconnu(api, p1):
    """Utilisateur non identifié ou inconnu

    Référence : CU 1.6, tableau des erreurs (401, rien n'est lu).
    """
    sans_en_tete = _ouvrir(api, p1.id)
    inconnu = _ouvrir(api, p1.id, p1.inconnu)

    assert sans_en_tete.status_code == 401
    assert inconnu.status_code == 401
    assert "diagramme" not in sans_en_tete.json()
    assert "diagramme" not in inconnu.json()


def test_t04_non_participant(api, p1):
    """Non-participant

    Référence : CU 1.6, RG-05, EX-08, P2 (403, aucune donnée du schéma renvoyée).
    """
    r = _ouvrir(api, p1.id, p1.etranger)

    assert r.status_code == 403, r.text
    assert "diagramme" not in r.json()
    assert "client" not in r.text


def test_t05_elements_supprimes_non_renvoyes(api, base, p1, i):
    """Éléments supprimés non renvoyés

    Référence : CU 1.6, RG-15, P4 (non renvoyés, mais pas effacés).
    """
    r = _ouvrir(api, p1.id, p1.responsable)

    assert r.status_code == 200, r.text
    assert i("t_arc") not in {t["id"] for t in r.json()["diagramme"]["tables"]}
    ligne = base.ligne("SELECT date_suppression FROM element_schema WHERE id_element = :t", t=i("t_arc"))
    assert ligne is not None, "La table supprimée doit rester en base"
    assert ligne["date_suppression"] is not None


def test_extra_projet_sans_table(api, projet):
    """Projet sans aucune table : diagramme vide

    Référence : CU 1.6, critère d'acceptation « un projet sans aucune table renvoie un diagramme vide ». Réserve du cahier.
    """
    r = _ouvrir(api, projet.id, projet.responsable)

    assert r.status_code == 200, r.text
    assert r.json()["diagramme"]["tables"] == []
    assert r.json()["diagramme"]["relationships"] == []


def test_extra_projet_introuvable(api, projet):
    """Projet introuvable : 404

    Référence : CU 1.6, § 4.3.2, § 5.1.5.
    """
    r = _ouvrir(api, projet.inconnu, projet.responsable)

    assert r.status_code == 404, r.text
