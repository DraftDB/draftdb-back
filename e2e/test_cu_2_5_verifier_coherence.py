"""CU 2.5 · Vérifier la cohérence du schéma

Attendus : cahier des charges, § 3.3.5 (noms en double, tables sans clé primaire, clés étrangères de types
incompatibles, mots réservés, colonnes orphelines ; erreurs et avertissements ; le schéma n'est jamais modifié) et
RG-13. Pas de cahier de recette pour ce CU : tous les cas sont en `test_extra_…`.
Route : GET /api/projets/{id_projet}/coherence.
"""

import pytest

from e2e.donnees import (
    ajouter_relation,
    ajouter_table,
    cle,
    colonne,
    diagramme_p1,
    en_tete,
    importer,
    ouvrir,
    relation,
    supprimer_table,
    table,
)

pytestmark = pytest.mark.cu("2.5")


def _verifier(api, id_projet, utilisateur):
    return api.get(f"/api/projets/{id_projet}/coherence", headers=en_tete(utilisateur))


def _alertes(reponse, liste: str) -> set[tuple[str, str]]:
    assert reponse.status_code == 200, reponse.text
    return {(a["code"], a["id_element"]) for a in reponse.json()[liste]}


def test_extra_problemes_classes_avec_leur_element(api, base, projet, i):
    """Chaque problème est classé (erreur ou avertissement) et désigne son élément, sans rien modifier

    Référence : CU 2.5, cahier des charges § 3.3.5 ; RG-12, RG-13.
    """
    importer(api, projet.id, projet.responsable, diagramme_p1(i))
    avant = ouvrir(api, projet.id, projet.responsable)
    deja_la = _alertes(_verifier(api, projet.id, projet.responsable), "avertissements")
    ajouter_table(
        api,
        projet.id,
        projet.responsable,
        table(i("t_x"), "journal", [colonne(i("c_x"), "order"), colonne(i("c_y"), "auteur", "uuid")]),
    )
    ajouter_relation(
        api,
        projet.id,
        projet.responsable,
        relation(i("r_x"), "fk_journal_auteur", (i("t_x"), i("c_y")), (i("p_cli"), i("c_cli_id"))),
    )
    s = base.sequence(projet.id)

    r = _verifier(api, projet.id, projet.responsable)

    assert _alertes(r, "erreurs") == {("TYPE_INCOMPATIBLE", i("r_x"))}
    assert _alertes(r, "avertissements") - deja_la == {
        ("TABLE_SANS_CLE_PRIMAIRE", i("t_x")),
        ("NOM_RESERVE", i("c_x")),
        ("COLONNE_ORPHELINE", i("c_x")),
    }
    assert r.json()["numero_sequence"] == s == base.sequence(projet.id) == avant["numero_sequence"] + 2


def test_extra_colonne_orpheline(api, projet, i):
    """Une colonne isolée (ni clé, ni relation, ni index) est signalée tant qu'aucune relation ne la relie

    Référence : CU 2.5, « colonnes orphelines », dossier V1.6 § 4.16.4.
    """
    ajouter_table(api, projet.id, projet.responsable, table(i("t_a"), "auteurs", [cle(i("c_a"))]))
    ajouter_table(
        api, projet.id, projet.responsable, table(i("t_l"), "livres", [cle(i("c_l")), colonne(i("c_la"), "auteur_id")])
    )
    avant = _alertes(_verifier(api, projet.id, projet.responsable), "avertissements")
    ajouter_relation(
        api, projet.id, projet.responsable, relation(i("r_la"), "fk_la", (i("t_l"), i("c_la")), (i("t_a"), i("c_a")))
    )

    assert avant == {("COLONNE_ORPHELINE", i("c_la"))}
    assert _alertes(_verifier(api, projet.id, projet.responsable), "avertissements") == set()


def test_extra_table_supprimee_ignoree(api, projet, i):
    """Une table supprimée ne fait plus partie du schéma vérifié (RG-15)"""
    ajouter_table(api, projet.id, projet.responsable, table(i("t_x"), "journal", [colonne(i("c_x"), "texte")]))
    assert _alertes(_verifier(api, projet.id, projet.responsable), "avertissements")

    supprimer_table(api, projet.id, projet.responsable, i("t_x"))

    assert _alertes(_verifier(api, projet.id, projet.responsable), "avertissements") == set()


def test_extra_droits(api, projet):
    """Tout participant peut vérifier, relecteur compris ; personne d'autre (EX-08)"""
    assert _verifier(api, projet.id, projet.relecteur).status_code == 200
    assert _verifier(api, projet.id, projet.etranger).status_code == 403
    assert api.get(f"/api/projets/{projet.id}/coherence").status_code == 401
