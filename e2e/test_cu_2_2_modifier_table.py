"""CU 2.2 · Modifier une table

Attendus : cahier de recette du sprint 2 (CU 2.2, 12 tests) et dossier de conception V1.5, § 4.5
(§ 4.5.4 notions, § 4.5.6 scénario nominal, § 4.5.7 erreurs, § 4.5.9 données écrites).
Route : PATCH /api/projets/{id_projet}/tables/{id_table}, un seul changement par requête.

La FORME DU CORPS n'est pas fixée par le dossier (§ 4.5.12 : « proposition », à valider) : elle est donc lue
dans le code, comme le demande le contexte de recette du sprint 2. Natures utilisées : ``renommer_table``,
``ajouter_colonne``, ``renommer_colonne``, ``modifier_colonne``, ``supprimer_colonne``,
``changer_cle_primaire``. Tous les autres attendus (codes de réponse, ordre des contrôles, numéros de
séquence, opérations, avertissements) viennent du dossier et du cahier.

Le jeu de données P1 est monté par la route d'import (CU 1.5), comme pour le CU 2.4.
"""

from uuid import uuid4

import pytest

from e2e.donnees import (
    colonne,
    diagramme_p1,
    en_meme_temps,
    en_tete,
    importer,
    ouvrir,
    supprimer_table,
)

pytestmark = pytest.mark.cu("2.2")

TYPE_DECIMAL = {"id": "decimal", "name": "decimal"}
TYPE_VARCHAR = {"id": "varchar", "name": "varchar"}


@pytest.fixture
def p1(api, projet, i):
    """Projet P1 des cahiers du sprint 2, monté par l'import (CU 1.5)."""
    importer(api, projet.id, projet.responsable, diagramme_p1(i))
    return projet


def _modifier(api, id_projet, utilisateur, id_table, corps, **params):
    return api.patch(
        f"/api/projets/{id_projet}/tables/{id_table}", json=corps, params=params, headers=en_tete(utilisateur)
    )


def _table(api, projet, id_table) -> dict:
    """La table telle que l'éditeur la reçoit à l'ouverture du projet (CU 1.6)."""
    tables = ouvrir(api, projet.id, projet.responsable)["diagramme"]["tables"]
    return next(t for t in tables if t["id"] == id_table)


def _champ(api, projet, id_table, id_colonne) -> dict | None:
    return next((c for c in _table(api, projet, id_table)["fields"] if c["id"] == id_colonne), None)


def _operations_apres(base, id_projet, sequence) -> list[dict]:
    return base.lignes(
        """SELECT numero_sequence, cible, action, id_entite, id_auteur,
                  donnees_avant, donnees_apres
           FROM operation WHERE id_projet = :p AND numero_sequence > :n ORDER BY numero_sequence""",
        p=id_projet,
        n=sequence,
    )


def _renommer_table(nom: str) -> dict:
    return {"nature": "renommer_table", "name": nom}


def _renommer_colonne(id_colonne: str, nom: str) -> dict:
    return {"nature": "renommer_colonne", "id_colonne": id_colonne, "name": nom}


def _modifier_colonne(id_colonne: str, **champs) -> dict:
    return {"nature": "modifier_colonne", "id_colonne": id_colonne, "champs": champs}


def _supprimer_colonne(id_colonne: str, confirme: bool = False) -> dict:
    return {"nature": "supprimer_colonne", "id_colonne": id_colonne, "confirme_suppression": confirme}


def _cle_primaire(*ids_colonnes: str) -> dict:
    return {"nature": "changer_cle_primaire", "ids_colonnes": list(ids_colonnes)}


# ---------------------------------------------------------------------------------------------
# Tests du cahier de recette
# ---------------------------------------------------------------------------------------------


def test_t01_renommer_une_table(api, base, p1, i):
    """Renommer une table

    Référence : CU 2.2, scénario nominal (§ 4.5.6), RG-09, RG-16 ; § 4.5.9 (une opération « modification »
    avec l'état avant et après). L'affichage du nouveau nom se vérifie dans l'éditeur.
    """
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.responsable, i("p_cmd"), _renommer_table("commande_client"))

    assert r.status_code == 200, r.text
    reponse = r.json()
    assert reponse["table"]["id"] == i("p_cmd"), "RG-09 : le renommage garde l'identifiant ChartDB"
    assert reponse["table"]["name"] == "commande_client"
    assert reponse["numero_sequence"] == s + 1
    assert reponse["avertissements"] == []
    operations = _operations_apres(base, p1.id, s)
    assert len(operations) == 1
    assert operations[0]["numero_sequence"] == s + 1
    assert operations[0]["cible"] == "table"
    assert operations[0]["action"] == "modification"
    assert operations[0]["id_entite"] == i("p_cmd")
    assert operations[0]["id_auteur"] == p1.responsable
    assert operations[0]["donnees_avant"]["name"] == "commandes"
    assert operations[0]["donnees_apres"]["name"] == "commande_client"
    assert base.sequence(p1.id) == s + 1
    assert _table(api, p1, i("p_cmd"))["name"] == "commande_client"


def test_t02_ajouter_renommer_et_modifier_une_colonne(api, base, p1, i):
    """Ajouter, renommer et modifier une colonne

    Référence : CU 2.2, scénario nominal, RG-09, RG-16 ; § 4.5.9. Trois changements, donc trois opérations
    distinctes (§ 4.5.10 « un changement par requête, une opération »).
    """
    s = base.sequence(p1.id)

    ajout = _modifier(
        api,
        p1.id,
        p1.responsable,
        i("p_cmd"),
        {
            "nature": "ajouter_colonne",
            "field": colonne(i("c_cmd_stat"), "statut", "varchar", characterMaximumLength="20", nullable=True),
        },
    )
    renommage = _modifier(
        api, p1.id, p1.responsable, i("p_cmd"), _renommer_colonne(i("c_cmd_date"), "date_passee")
    )
    type_ = _modifier(
        api,
        p1.id,
        p1.responsable,
        i("p_cmd"),
        _modifier_colonne(i("c_cmd_mnt"), type=TYPE_DECIMAL, precision=12, scale=2),
    )

    for numero, reponse in enumerate((ajout, renommage, type_), start=1):
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["numero_sequence"] == s + numero, "+1 à chaque changement"
        assert reponse.json()["table"]["id"] == i("p_cmd")
    # La colonne renommée garde son identifiant : ce n'est pas une suppression suivie d'un ajout.
    assert _champ(api, p1, i("p_cmd"), i("c_cmd_date"))["name"] == "date_passee"
    assert _champ(api, p1, i("p_cmd"), i("c_cmd_stat"))["name"] == "statut"
    montant = _champ(api, p1, i("p_cmd"), i("c_cmd_mnt"))
    assert (montant["precision"], montant["scale"]) == (12, 2)
    operations = _operations_apres(base, p1.id, s)
    assert [o["numero_sequence"] for o in operations] == [s + 1, s + 2, s + 3]
    assert {o["action"] for o in operations} == {"modification"}
    for operation in operations:
        assert operation["donnees_apres"] is not None
        assert operation["donnees_avant"] is not None
        assert operation["donnees_avant"] != operation["donnees_apres"]
    assert base.sequence(p1.id) == s + 3


def test_t03_changer_la_cle_primaire(api, base, p1, i):
    """Changer la clé primaire

    Référence : CU 2.2, scénario nominal, RG-12 (200 ; la table garde une clé primaire, donc aucun
    avertissement).
    """
    code = colonne(i("c_cli_code"), "code", "varchar", characterMaximumLength="10", nullable=False)
    ajout = _modifier(api, p1.id, p1.responsable, i("p_cli"), {"nature": "ajouter_colonne", "field": code})
    assert ajout.status_code == 200, ajout.text

    r = _modifier(api, p1.id, p1.responsable, i("p_cli"), _cle_primaire(i("c_cli_code")))

    assert r.status_code == 200, r.text
    assert r.json()["avertissements"] == []
    assert _champ(api, p1, i("p_cli"), i("c_cli_code"))["primaryKey"] is True
    assert not _champ(api, p1, i("p_cli"), i("c_cli_id")).get("primaryKey")


def test_t04_utilisateur_non_identifie_ou_inconnu(api, base, p1, i):
    """Utilisateur non identifié ou inconnu

    Référence : CU 2.2, § 4.5.7, tableau des erreurs (401, rien n'est modifié).
    """
    s = base.sequence(p1.id)
    corps = _renommer_table("commande_client")

    sans_en_tete = api.patch(f"/api/projets/{p1.id}/tables/{i('p_cmd')}", json=corps)
    inconnu = _modifier(api, p1.id, p1.inconnu, i("p_cmd"), corps)

    assert sans_en_tete.status_code == 401, sans_en_tete.text
    assert inconnu.status_code == 401, inconnu.text
    assert base.sequence(p1.id) == s
    assert _table(api, p1, i("p_cmd"))["name"] == "commandes"


def test_t05_utilisateur_non_autorise(api, base, p1, i):
    """Utilisateur non autorisé

    Référence : CU 2.2, § 4.5.7, RG-05, RG-06, EX-08 (403 pour le non-participant et pour le relecteur).
    """
    s = base.sequence(p1.id)
    corps = _renommer_table("commande_client")

    etranger = _modifier(api, p1.id, p1.etranger, i("p_cmd"), corps)
    relecteur = _modifier(api, p1.id, p1.relecteur, i("p_cmd"), corps)

    assert etranger.status_code == 403, etranger.text
    assert relecteur.status_code == 403, relecteur.text
    assert base.sequence(p1.id) == s
    assert _table(api, p1, i("p_cmd"))["name"] == "commandes"


@pytest.mark.parametrize(
    "cas", ["sans_nature", "nature_inconnue", "nouveau_nom_vide", "ajout_colonne_type_invalide"]
)
def test_t06_changement_mal_forme(api, base, p1, i, cas):
    """Changement mal formé contrôlé par le serveur

    Référence : CU 2.2, § 4.5.7 (« champ absent, type ou nom invalide : 422, avec un message »), étape 5.
    """
    s = base.sequence(p1.id)
    corps = {
        "sans_nature": {"name": "commande_client"},
        "nature_inconnue": {"nature": "teleporter_table", "name": "commande_client"},
        "nouveau_nom_vide": _renommer_table(""),
        "ajout_colonne_type_invalide": {
            "nature": "ajouter_colonne",
            "field": colonne(i("c_cmd_inv"), "invalide", "type_inexistant"),
        },
    }[cas]

    r = _modifier(api, p1.id, p1.responsable, i("p_cmd"), corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s
    assert _champ(api, p1, i("p_cmd"), i("c_cmd_inv")) is None


@pytest.mark.parametrize("cas", ["table_inexistante", "colonne_inexistante", "table_supprimee"])
def test_t07_table_ou_colonne_introuvable(api, base, p1, i, cas):
    """Table ou colonne introuvable

    Référence : CU 2.2, § 4.5.7, RG-15 (404, rien n'est modifié). Le dernier cas suppose le CU 2.3 livré.
    """
    id_table, corps = i("p_cli"), _renommer_colonne("c_inexistante_00000000", "autre")
    if cas == "table_inexistante":
        id_table, corps = "t_inexistante_000000000", _renommer_table("autre")
    elif cas == "table_supprimee":
        supprimer_table(api, p1.id, p1.responsable, i("p_cat"))
        id_table, corps = i("p_cat"), _renommer_table("autre")
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.responsable, id_table, corps)

    assert r.status_code == 404, r.text
    assert base.sequence(p1.id) == s


@pytest.mark.parametrize("cas", ["table", "colonne"])
def test_t08_nom_deja_pris(api, base, p1, i, cas):
    """Nom déjà pris

    Référence : CU 2.2, § 4.5.7, RG-10 (422 : table active du projet, ou colonne active de la table).
    """
    s = base.sequence(p1.id)
    if cas == "table":
        id_table, corps = i("p_prd"), _renommer_table("clients")
    else:
        id_table, corps = i("p_cli"), _renommer_colonne(i("c_cli_nom"), "email")

    r = _modifier(api, p1.id, p1.responsable, id_table, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s


@pytest.mark.parametrize("cas", ["colonne_de_la_cle_rendue_nullable", "colonne_nullable_ajoutee_a_la_cle"])
def test_t09_cle_primaire_rendue_nullable(api, base, p1, i, cas):
    """Clé primaire rendue nullable

    Référence : CU 2.2, § 4.5.7, RG-12 (422 : colonne de la clé rendue nullable, ou colonne nullable ajoutée
    à la clé).
    """
    s = base.sequence(p1.id)
    if cas == "colonne_de_la_cle_rendue_nullable":
        id_table, corps = i("p_cli"), _modifier_colonne(i("c_cli_id"), nullable=True)
    else:  # « libelle » est nullable
        id_table, corps = i("p_prd"), _cle_primaire(i("c_prd_id"), i("c_prd_lib"))

    r = _modifier(api, p1.id, p1.responsable, id_table, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s


def test_t10_suppression_d_une_colonne_liee_confirmation(api, base, p1, i):
    """Suppression d'une colonne liée : confirmation

    Référence : CU 2.2, § 4.5.7 (409 CONFIRMATION_REQUISE avec la liste des liens, rien n'est modifié),
    RG-15, P4 ; § 4.5.12 (le format des liens suit celui du CU 2.3 : cles_etrangeres, index).
    """
    s = base.sequence(p1.id)

    cle_etrangere = _modifier(api, p1.id, p1.responsable, i("p_cmd"), _supprimer_colonne(i("c_cmd_cli")))
    avec_index = _modifier(api, p1.id, p1.responsable, i("p_cmd"), _supprimer_colonne(i("c_cmd_date")))

    for r in (cle_etrangere, avec_index):
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "CONFIRMATION_REQUISE"
    assert {x["id"] for x in cle_etrangere.json()["detail"]["cles_etrangeres"]} == {i("r_cmd_cli")}
    assert {x["id"] for x in avec_index.json()["detail"]["index"]} == {i("x_cmd_date")}
    assert base.sequence(p1.id) == s, "Rien n'est modifié sans confirmation"
    assert _champ(api, p1, i("p_cmd"), i("c_cmd_cli")) is not None

    confirmee = _modifier(
        api, p1.id, p1.responsable, i("p_cmd"), _supprimer_colonne(i("c_cmd_cli"), confirme=True)
    )

    assert confirmee.status_code == 200, confirmee.text
    assert confirmee.json()["numero_sequence"] == s + 1, "+1 pour la demande confirmée seulement"
    assert _champ(api, p1, i("p_cmd"), i("c_cmd_cli")) is None, "La colonne disparaît du schéma courant"
    diagramme = ouvrir(api, p1.id, p1.responsable)["diagramme"]
    assert i("r_cmd_cli") not in {x["id"] for x in diagramme["relationships"]}, "La relation qui en dépend aussi"
    # P4 : suppression logique, la ligne de la colonne reste en base.
    assert (
        base.valeur(
            "SELECT date_suppression IS NOT NULL FROM element_schema WHERE id_element = :c", c=i("c_cmd_cli")
        )
        is True
    )


def test_t11_avertissements_non_bloquants(api, base, p1, i):
    """Avertissements non bloquants

    Référence : CU 2.2, § 4.5.7 (200 avec un avertissement : table sans clé primaire, lien devenu
    incompatible), RG-12, RG-13, EX-05. Le changement est enregistré, l'avertissement ne bloque pas.
    """
    s = base.sequence(p1.id)

    sans_cle = _modifier(api, p1.id, p1.responsable, i("p_prd"), _cle_primaire())
    incompatible = _modifier(
        api,
        p1.id,
        p1.responsable,
        i("p_cli"),
        _modifier_colonne(i("c_cli_id"), type=TYPE_VARCHAR, characterMaximumLength="10"),
    )

    assert sans_cle.status_code == 200, sans_cle.text
    assert "TABLE_SANS_CLE_PRIMAIRE" in {a["code"] for a in sans_cle.json()["avertissements"]}
    assert incompatible.status_code == 200, incompatible.text
    alertes = incompatible.json()["avertissements"]
    assert alertes, "Un lien devenu incompatible doit être signalé"
    assert i("r_cmd_cli") in {a["id_element"] for a in alertes}, alertes
    assert base.sequence(p1.id) == s + 2, "Les deux changements sont enregistrés"
    assert _champ(api, p1, i("p_cli"), i("c_cli_id"))["type"]["id"] == "varchar"


def test_t12_deux_concepteurs_sur_le_meme_element(api, base_url, base, p1, i):
    """Deux concepteurs sur le même élément

    Référence : CU 2.2, § 4.5.4 (numéro de séquence) et § 4.5.10, RG-16, P2. Deux concepteurs agissent au
    même instant (deux fils, une barrière). Cas 1 : propriétés différentes de montant, les deux changements
    sont conservés, avec deux numéros consécutifs. Cas 2 : même colonne renommée de deux façons, appliquées
    l'une après l'autre, le dernier arrivé l'emporte.
    """
    s = base.sequence(p1.id)

    def type_(client):
        return _modifier_via(client, p1, p1.responsable, i("p_cmd"), _modifier_colonne(i("c_cmd_mnt"), type=TYPE_DECIMAL, precision=12, scale=2))

    def nullabilite(client):
        return _modifier_via(client, p1, p1.concepteur2, i("p_cmd"), _modifier_colonne(i("c_cmd_mnt"), nullable=False))

    r_type, r_null = en_meme_temps(base_url, [type_, nullabilite])

    assert r_type.status_code == 200, r_type.text
    assert r_null.status_code == 200, r_null.text
    assert sorted([r_type.json()["numero_sequence"], r_null.json()["numero_sequence"]]) == [s + 1, s + 2]
    montant = _champ(api, p1, i("p_cmd"), i("c_cmd_mnt"))
    assert (montant["precision"], montant["scale"]) == (12, 2), "Le changement de type est conservé"
    assert montant["nullable"] is False, "Le changement de nullabilité est conservé"

    s = base.sequence(p1.id)

    def nom_a(client):
        return _modifier_via(client, p1, p1.responsable, i("p_cmd"), _renommer_colonne(i("c_cmd_date"), "nom_a"))

    def nom_b(client):
        return _modifier_via(client, p1, p1.concepteur2, i("p_cmd"), _renommer_colonne(i("c_cmd_date"), "nom_b"))

    r_a, r_b = en_meme_temps(base_url, [nom_a, nom_b])

    assert r_a.status_code == 200, r_a.text
    assert r_b.status_code == 200, r_b.text
    assert sorted([r_a.json()["numero_sequence"], r_b.json()["numero_sequence"]]) == [s + 1, s + 2]
    dernier = max((r_a, r_b), key=lambda r: r.json()["numero_sequence"])
    nom_final = _champ(api, p1, i("p_cmd"), i("c_cmd_date"))["name"]
    nom_du_dernier = "nom_a" if dernier is r_a else "nom_b"
    assert nom_final == nom_du_dernier, "Le dernier arrivé (numéro de séquence le plus haut) l'emporte"


def _modifier_via(client, projet, utilisateur, id_table, corps):
    return client.patch(
        f"/api/projets/{projet.id}/tables/{id_table}", json=corps, headers=en_tete(utilisateur)
    )


# ---------------------------------------------------------------------------------------------
# Cas ajoutés (absents du cahier : à y ajouter)
# ---------------------------------------------------------------------------------------------


def test_extra_ordre_403_avant_422(api, base, p1, i):
    """Ordre des contrôles : un changement mal formé envoyé par un relecteur reçoit 403, pas 422

    Référence : CU 2.2, § 4.5.7 (« les contrôles sont faits dans l'ordre : 401, 403, 422, 404, puis 409 »).
    """
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.relecteur, i("p_cmd"), {"nature": "teleporter_table"})

    assert r.status_code == 403, r.text
    assert base.sequence(p1.id) == s


def test_extra_ordre_422_avant_404(api, base, p1, i):
    """Ordre des contrôles : un changement mal formé visant une table inexistante reçoit 422, pas 404

    Référence : CU 2.2, § 4.5.7 (ordre : 401, 403, 422, 404, puis 409).
    """
    r = _modifier(api, p1.id, p1.responsable, "t_inexistante_000000000", _renommer_table(""))

    assert r.status_code == 422, r.text


def test_extra_concepteur_non_responsable(api, base, p1, i):
    """Un concepteur qui n'est pas le responsable modifie une table

    Référence : CU 2.2, RG-06 (seul un concepteur modifie le schéma ; le rôle suffit). U2 des cahiers.
    """
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.concepteur2, i("p_cmd"), _renommer_table("commande_client"))

    assert r.status_code == 200, r.text
    assert _operations_apres(base, p1.id, s)[0]["id_auteur"] == p1.concepteur2


def test_extra_renommer_en_changeant_la_casse(api, base, p1, i):
    """Renommer une table en changeant seulement la casse de son propre nom

    Référence : CU 2.2, RG-10 (deux AUTRES tables actives ne portent pas le même nom : la table n'entre pas
    en conflit avec elle-même).
    """
    r = _modifier(api, p1.id, p1.responsable, i("p_cmd"), _renommer_table("COMMANDES"))

    assert r.status_code == 200, r.text
    assert r.json()["table"]["name"] == "COMMANDES"


def test_extra_nom_pris_casse_ignoree(api, base, p1, i):
    """Nom de table déjà pris, casse ignorée : 422

    Référence : CU 2.2, RG-10 (même règle que CU 2.1, § 4.4.7 : unicité sans tenir compte de la casse).
    """
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.responsable, i("p_prd"), _renommer_table("CLIENTS"))

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s


def test_extra_identifiant_de_colonne_deja_utilise(api, base, p1, i):
    """Ajout d'une colonne dont l'identifiant ChartDB est déjà utilisé : 422

    Référence : CU 2.2, P3, RG-09 (un identifiant déjà présent est refusé).
    """
    s = base.sequence(p1.id)
    doublon = colonne(i("c_cli_nom"), "autre_nom", "varchar", characterMaximumLength="20")

    r = _modifier(api, p1.id, p1.responsable, i("p_prd"), {"nature": "ajouter_colonne", "field": doublon})

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s


def test_extra_nom_de_colonne_deja_pris_a_l_ajout(api, base, p1, i):
    """Ajout d'une colonne dont le nom est déjà pris dans la table : 422

    Référence : CU 2.2, § 4.5.7, RG-10 (colonne active de la table).
    """
    s = base.sequence(p1.id)
    doublon = colonne(i("c_cli_nom2"), "NOM", "varchar", characterMaximumLength="20")

    r = _modifier(api, p1.id, p1.responsable, i("p_cli"), {"nature": "ajouter_colonne", "field": doublon})

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s


def test_extra_suppression_d_une_colonne_libre_sans_confirmation(api, base, p1, i):
    """Suppression d'une colonne sans lien : 200 sans confirmation

    Référence : CU 2.2, § 4.5.7 (la confirmation n'est demandée que pour une colonne liée), RG-15.
    """
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.responsable, i("p_cli"), _supprimer_colonne(i("c_cli_nom")))

    assert r.status_code == 200, r.text
    assert r.json()["numero_sequence"] == s + 1
    assert _champ(api, p1, i("p_cli"), i("c_cli_nom")) is None


def test_extra_confirmation_en_chaine_de_requete(api, base, p1, i):
    """Confirmation de suppression envoyée en paramètre de requête (?confirme_suppression=true)

    Référence : CU 2.3 (§ 5.1.7 : la confirmation est un paramètre de requête) ; CU 2.2, § 4.5.12 (« même
    mécanisme que CU 2.3 »). Le § 4.5.5 la place dans le corps : les deux formes sont acceptées par le code.
    """
    s = base.sequence(p1.id)

    r = _modifier(
        api, p1.id, p1.responsable, i("p_cmd"), _supprimer_colonne(i("c_cmd_cli")), confirme_suppression=True
    )

    assert r.status_code == 200, r.text
    assert r.json()["numero_sequence"] == s + 1


def test_extra_valeur_refusee_par_la_base(api, base, p1, i):
    """Valeur refusée par la base (caractère NUL) : 422, rien n'est enregistré

    Référence : CU 2.2, réserve du cahier (« écriture annulée si la base refuse une valeur »), CLAUDE.md
    (jamais un 500).
    """
    s = base.sequence(p1.id)

    r = _modifier(api, p1.id, p1.responsable, i("p_cmd"), _renommer_table("commande\x00interdite"))

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s
    assert _table(api, p1, i("p_cmd"))["name"] == "commandes"


def test_extra_projet_inexistant(api, projet, i):
    """Projet inexistant : 404

    Référence : CU 2.2, cohérence avec les CU 1.5, 1.6 et 2.4 (le § 4.5.7 ne le liste pas).
    """
    r = _modifier(api, uuid4(), projet.responsable, i("p_cmd"), _renommer_table("autre"))

    assert r.status_code == 404, r.text


def test_extra_nom_libere_par_un_renommage(api, base, p1, i):
    """Le nom qu'une table vient de quitter est de nouveau disponible

    Référence : CU 2.2, RG-10 (unicité entre tables actives).
    """
    assert _modifier(api, p1.id, p1.responsable, i("p_prd"), _renommer_table("articles")).status_code == 200

    r = _modifier(api, p1.id, p1.responsable, i("p_cat"), _renommer_table("produits"))

    assert r.status_code == 200, r.text
