"""CU 1.5 · Importer le dump d'une base existante

Attendus : cahier de recette du sprint 1 (CU 1.5) et dossier de conception V1.3, § 4.2 et § 5.1.4.
Route : POST /api/projets/{id_projet}/import. Le serveur ne reçoit jamais le dump, seulement le
diagramme que l'éditeur en a tiré : les tests envoient donc directement le diagramme D1.
"""

import pytest

from e2e.donnees import (
    ajouter_table,
    cle,
    colonne,
    corps_import,
    diagramme_d1,
    en_tete,
    importer,
    table,
    table_client,
    table_commande,
)

pytestmark = pytest.mark.cu("1.5")

# D1 : 2 tables, 6 colonnes (3 + 3), 2 index, 1 relation.
NB_ELEMENTS_D1 = 11


def _importer(api, projet, utilisateur, diagramme, **options):
    return api.post(f"/api/projets/{projet}/import", json=corps_import(diagramme, **options), headers=en_tete(utilisateur))


def _nb_imports(base, id_projet) -> int:
    return base.valeur("SELECT count(*) FROM import_dump WHERE id_projet = :p", p=id_projet)


def _projet_p2(api, projet, i):
    """P2 : projet dont le schéma contient déjà deux tables (identifiants distincts de ceux de D1)."""

    def autres(prefixe):
        return i(f"o{prefixe}")

    ajouter_table(api, projet.id, projet.responsable, table_client(autres))
    ajouter_table(api, projet.id, projet.responsable, table_commande(autres))
    return autres


def test_t01_import_sur_un_schema_vide(api, base, projet, i):
    """Import sur un schéma vide

    Référence : CU 1.5, scénario 1-7, RG-11, RG-16, RG-17 ; § 4.2.8 (données écrites), § 5.1.4 (sortie 201).
    La partie « l'éditeur affiche le schéma importé avec le rapport » se vérifie dans l'éditeur.
    """
    s = base.sequence(projet.id)

    r = _importer(api, projet.id, projet.responsable, diagramme_d1(i))

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert reponse["id_import"]
    assert reponse["numero_sequence"] == s + 1
    assert reponse["nb_elements_crees"] == NB_ELEMENTS_D1

    # Éléments enregistrés avec leurs identifiants ChartDB
    elements = {
        l["id_element"]
        for l in base.lignes(
            "SELECT id_element FROM element_schema WHERE id_projet = :p AND date_suppression IS NULL", p=projet.id
        )
    }
    attendus = {i(x) for x in ("t_cli", "c_cli_id", "c_cli_nom", "c_cli_email", "t_cmd", "c_cmd_id",
                               "c_cmd_client", "c_cmd_total")}
    assert elements == attendus
    index_ = {l["id_index"] for l in base.lignes(
        "SELECT id_index FROM index_schema WHERE id_table IN (:a, :b)", a=i("t_cli"), b=i("t_cmd"))}
    assert index_ == {i("i_cli_pk"), i("i_cmd_client")}
    assert base.valeur("SELECT count(*) FROM relation WHERE id_relation = :r", r=i("r_cmd_cli")) == 1

    # Projet, opération, trace d'import, journal ; aucune version
    assert base.ligne("SELECT type_base, numero_sequence FROM projet WHERE id_projet = :p", p=projet.id) == {
        "type_base": "postgresql",
        "numero_sequence": s + 1,
    }
    operation = base.ligne(
        "SELECT action, numero_sequence, id_auteur FROM operation WHERE id_projet = :p", p=projet.id
    )
    assert operation == {"action": "import", "numero_sequence": s + 1, "id_auteur": projet.responsable}
    trace = base.ligne(
        """SELECT nom_fichier, dialecte, taille_octets, rapport::text AS rapport, id_version_produite
           FROM import_dump WHERE id_import = :id""",
        id=reponse["id_import"],
    )
    assert trace is not None
    assert (trace["nom_fichier"], trace["dialecte"], trace["taille_octets"]) == ("dump.sql", "postgresql", 2048)
    assert "instruction de données" in trace["rapport"]
    assert trace["id_version_produite"] is None
    assert base.valeur(
        "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'IMPORT'", p=projet.id
    ) == 1
    assert base.valeur("SELECT count(*) FROM version WHERE id_projet = :p", p=projet.id) == 0


def test_t02_utilisateur_non_identifie_ou_inconnu(api, base, projet, i):
    """Utilisateur non identifié ou inconnu

    Référence : CU 1.5, tableau des erreurs (401, rien n'est modifié).
    """
    s = base.sequence(projet.id)

    sans_en_tete = api.post(f"/api/projets/{projet.id}/import", json=corps_import(diagramme_d1(i)))
    inconnu = _importer(api, projet.id, projet.inconnu, diagramme_d1(i))

    assert sans_en_tete.status_code == 401
    assert inconnu.status_code == 401
    assert base.sequence(projet.id) == s
    assert _nb_imports(base, projet.id) == 0
    assert base.tables_actives(projet.id) == set()


def test_t03_schema_non_vide_sans_confirmation(api, base, projet, i):
    """Schéma non vide sans confirmation

    Référence : CU 1.5, scénario 5, P2 ; § 5.1.4 (409 CONFIRMATION_REQUISE avec nb_tables_existantes).
    """
    _projet_p2(api, projet, i)
    s = base.sequence(projet.id)

    r = _importer(api, projet.id, projet.responsable, diagramme_d1(i))

    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "CONFIRMATION_REQUISE"
    assert detail["nb_tables_existantes"] == 2
    assert base.tables_actives(projet.id) == {"client", "commande"}
    assert base.sequence(projet.id) == s
    assert _nb_imports(base, projet.id) == 0


def test_t04_remplacement_confirme(api, base, projet, i):
    """Remplacement confirmé

    Référence : CU 1.5, RG-15, P4 (suppression logique de l'ancien état, rien n'est effacé), RG-16.
    """
    autres = _projet_p2(api, projet, i)
    assert _importer(api, projet.id, projet.responsable, diagramme_d1(i)).status_code == 409
    s = base.sequence(projet.id)

    r = _importer(api, projet.id, projet.responsable, diagramme_d1(i), confirme=True)

    assert r.status_code == 201, r.text
    anciennes = base.lignes(
        "SELECT id_element, date_suppression FROM element_schema WHERE id_element IN (:a, :b)",
        a=autres("t_cli"),
        b=autres("t_cmd"),
    )
    assert len(anciennes) == 2, "Les anciennes tables doivent rester en base (aucune ligne effacée)"
    assert all(l["date_suppression"] is not None for l in anciennes)
    actives = base.lignes(
        """SELECT e.id_element FROM element_schema e
           WHERE e.id_projet = :p AND e.nature = 'TABLE' AND e.date_suppression IS NULL""",
        p=projet.id,
    )
    assert {l["id_element"] for l in actives} == {i("t_cli"), i("t_cmd")}
    assert base.sequence(projet.id) == s + 1


def test_extra_diagramme_sans_table(api, base, projet, i):
    """Diagramme sans aucune table : 422, rien n'est créé

    Référence : CU 1.5, § 4.2.6, § 5.8 (diagramme vide refusé). Réserve du cahier (« diagramme invalide ou vide »).
    """
    vide = diagramme_d1(i) | {"tables": [], "relationships": []}

    r = _importer(api, projet.id, projet.responsable, vide)

    assert r.status_code == 422, r.text
    assert _nb_imports(base, projet.id) == 0


def test_extra_cle_primaire_nullable(api, base, projet, i):
    """Colonne clé primaire nullable dans le diagramme : 422

    Référence : CU 1.5, RG-12, § 5.8.
    """
    d = diagramme_d1(i)
    d["tables"][0]["fields"][0]["nullable"] = True

    r = _importer(api, projet.id, projet.responsable, d)

    assert r.status_code == 422, r.text
    assert _nb_imports(base, projet.id) == 0


def test_extra_non_participant_ou_non_responsable(api, base, projet, i):
    """Non-participant ou participant qui n'est pas le responsable : 403

    Référence : CU 1.5, § 4.2.6 (EX-08, 403 dans les deux cas). Réserve du cahier (« rôle de responsable »).
    """
    etranger = _importer(api, projet.id, projet.etranger, diagramme_d1(i))
    concepteur = _importer(api, projet.id, projet.concepteur2, diagramme_d1(i))
    relecteur = _importer(api, projet.id, projet.relecteur, diagramme_d1(i))

    assert (etranger.status_code, concepteur.status_code, relecteur.status_code) == (403, 403, 403)
    assert _nb_imports(base, projet.id) == 0
    assert base.tables_actives(projet.id) == set()


def test_extra_projet_inexistant(api, projet, i):
    """Projet inexistant : 404

    Référence : CU 1.5, § 4.2.6, § 5.1.4.
    """
    r = _importer(api, projet.inconnu, projet.responsable, diagramme_d1(i))

    assert r.status_code == 404, r.text


def test_extra_ordre_422_avant_403(api, base, projet, i):
    """Ordre des contrôles : un diagramme invalide envoyé par un non-responsable reçoit 422, pas 403

    Référence : CU 1.5, § 4.2.2 et § 4.2.6 (ordre 401, 422, 404 et 403, 413, 409).
    """
    vide = diagramme_d1(i) | {"tables": [], "relationships": []}

    r = _importer(api, projet.id, projet.relecteur, vide)

    assert r.status_code == 422, r.text


def test_extra_taille_maximale(api, base, projet, i):
    """Fichier déclaré plus grand que le maximum configuré (50 Mo par défaut) : 413

    Référence : CU 1.5, § 4.2.6, § 4.2.10. Réserve du cahier (« taille maximale »).
    """
    r = _importer(api, projet.id, projet.responsable, diagramme_d1(i), taille=50 * 1024 * 1024 + 1)

    assert r.status_code == 413, r.text
    assert _nb_imports(base, projet.id) == 0


def test_extra_identifiant_deja_present(api, base, projet, i):
    """Identifiant ChartDB déjà présent en base : 422, l'import est entièrement annulé

    Référence : CU 1.5, § 4.2.6, RG-09, P3 (l'import exige des identifiants neufs). Réserve du cahier.
    """
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    autre = api.post("/api/projets", json={"nom": f"Autre {i('p')}"}, headers=en_tete(projet.responsable))
    assert autre.status_code == 201, autre.text
    id_autre = autre.json()["id_projet"]

    r = _importer(api, id_autre, projet.responsable, diagramme_d1(i))

    assert r.status_code == 422, r.text
    assert base.tables_actives(id_autre) == set()
    assert base.sequence(id_autre) == 0
    assert _nb_imports(base, id_autre) == 0


def test_extra_valeur_refusee_par_la_base(api, base, projet, i):
    """Valeur refusée par la base (caractère NUL) : 422, rien n'est enregistré

    Référence : CU 1.5, § 4.2.6 (rollback). Réserve du cahier.
    """
    d = diagramme_d1(i)
    d["tables"][0]["comments"] = "commentaire\x00interdit"

    r = _importer(api, projet.id, projet.responsable, d)

    assert r.status_code == 422, r.text
    assert base.tables_actives(projet.id) == set()
    assert _nb_imports(base, projet.id) == 0


def test_extra_table_sans_cle_primaire_acceptee(api, base, projet, i):
    """Table sans clé primaire dans un dump : acceptée, sans avertissement de clé primaire

    Référence : CU 1.5, § 4.2.10 (RG-12 : l'avertissement de clé primaire n'est produit qu'à l'ajout, CU 2.1).
    Réserve du cahier.
    """
    journal = table(i("t_jrn"), "journal", [colonne(i("c_jrn_msg"), "message", "text")])

    r = _importer(api, projet.id, projet.responsable, diagramme_d1(i, journal))

    assert r.status_code == 201, r.text
    codes = {a["code"] for a in r.json()["avertissements"]}
    assert "TABLE_SANS_CLE_PRIMAIRE" not in codes
    assert "journal" in base.tables_actives(projet.id)


def test_extra_avertissements_non_bloquants(api, base, projet, i):
    """Nom réservé et type inconnu du dialecte : import fait, avec des avertissements

    Référence : CU 1.5, § 4.2.6, RG-10, RG-11, EX-14 ; § 5.1.4 (avertissements NOM_RESERVE, TYPE_INCONNU).
    """
    order = table(i("t_ord"), "order", [cle(i("c_ord_id")), colonne(i("c_ord_x"), "x", "type_inexistant")])

    r = _importer(api, projet.id, projet.responsable, diagramme_d1(i, order))

    assert r.status_code == 201, r.text
    avertissements = r.json()["avertissements"]
    assert {"NOM_RESERVE", "TYPE_INCONNU"} <= {a["code"] for a in avertissements}
    assert all({"code", "message", "id_element"} <= set(a) for a in avertissements)
    assert "order" in base.tables_actives(projet.id)
