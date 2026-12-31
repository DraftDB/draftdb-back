"""CU 2.4 · Relier deux tables par une clé étrangère

Attendus : cahier de recette du sprint 2 (CU 2.4, 13 tests) et dossier de conception V1.5, § 4.7
(§ 4.7.4 notions, § 4.7.6 scénario nominal, § 4.7.7 erreurs, § 4.7.9 données écrites, § 4.7.12 contrat).
Route : POST /api/projets/{id_projet}/relations.

Le jeu de données P1 des cahiers (clients, commandes, produits, lignes_commande, categories, la relation
fk_commandes_clients et l'index idx_commandes_date) est monté par la route d'import (CU 1.5), seule route
capable de créer plusieurs tables et une relation d'un coup. Les tests qui ajoutent une table passent par
la route d'ajout de table (CU 2.1).

Sens de la relation (§ 4.7.4) : la SOURCE porte la clé étrangère (côté « many »), la CIBLE est la colonne
référencée (clé primaire ou unique). Le serveur n'inverse rien : c'est l'éditeur qui retourne la relation
avant l'envoi.
"""

from uuid import uuid4

import pytest

from e2e.donnees import (
    ajouter_table,
    cle,
    diagramme_p1,
    en_tete,
    importer,
    ouvrir,
    relation,
    supprimer_table,
    table,
    table_p1_commandes,
)

pytestmark = pytest.mark.cu("2.4")


def _relier(api, id_projet, utilisateur, corps):
    return api.post(f"/api/projets/{id_projet}/relations", json=corps, headers=en_tete(utilisateur))


def _existe(base, id_relation) -> bool:
    return base.valeur("SELECT count(*) FROM relation WHERE id_relation = :r", r=id_relation) == 1


def _nb_relations(base, id_projet) -> int:
    """Relations du projet, rattachées au projet par la colonne qui porte la clé étrangère."""
    return base.valeur(
        """SELECT count(*) FROM relation r
           JOIN colonne cs ON cs.id_element = r.id_colonne_source
           JOIN element_schema es ON es.id_element = cs.id_element
           WHERE es.id_projet = :p""",
        p=id_projet,
    )


def _codes(reponse: dict) -> set[str]:
    return {a["code"] for a in reponse["avertissements"]}


@pytest.fixture
def p1(api, projet, i):
    """Projet P1 des cahiers du sprint 2, monté par l'import (CU 1.5) : 5 tables et fk_commandes_clients."""
    importer(api, projet.id, projet.responsable, diagramme_p1(i))
    return projet


# ---------------------------------------------------------------------------------------------
# Tests du cahier de recette
# ---------------------------------------------------------------------------------------------


def test_t01_creation_nominale_d_une_relation(api, base, p1, i):
    """Création nominale d'une relation

    Référence : CU 2.4, scénario nominal (§ 4.7.6), RG-13, RG-16 ; § 4.7.9 (données écrites), § 4.7.12
    (sortie 201 : relation, numero_sequence, avertissements). L'affichage dans l'éditeur se vérifie
    dans l'éditeur (cf. test 12).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert reponse["relation"]["id"] == i("r_lig_prd")
    assert reponse["relation"]["name"] == "fk_lignes_produits"
    assert reponse["relation"]["sourceFieldId"] == i("c_lig_prd")
    assert reponse["relation"]["targetFieldId"] == i("c_prd_id")
    assert reponse["numero_sequence"] == s + 1
    assert reponse["avertissements"] == [], "Types identiques, pas de doublon, pas de réflexivité"
    # § 4.7.9 : une ligne dans relation, une opération d'ajout (cible relation) avec l'état après,
    # le numero_sequence du projet incrémenté.
    enregistree = base.ligne(
        "SELECT nom, cardinalite_source, cardinalite_cible, id_colonne_source, id_colonne_cible"
        " FROM relation WHERE id_relation = :r",
        r=i("r_lig_prd"),
    )
    assert enregistree == {
        "nom": "fk_lignes_produits",
        "cardinalite_source": "many",
        "cardinalite_cible": "one",
        "id_colonne_source": i("c_lig_prd"),
        "id_colonne_cible": i("c_prd_id"),
    }
    operation = base.ligne(
        """SELECT cible, action, id_entite, numero_sequence, id_auteur,
                  donnees_apres IS NOT NULL AS etat_apres, donnees_avant IS NULL AS sans_etat_avant
           FROM operation WHERE id_projet = :p AND numero_sequence = :n""",
        p=p1.id,
        n=s + 1,
    )
    assert operation == {
        "cible": "relation",
        "action": "ajout",
        "id_entite": i("r_lig_prd"),
        "numero_sequence": s + 1,
        "id_auteur": p1.responsable,
        "etat_apres": True,
        "sans_etat_avant": True,
    }
    assert base.sequence(p1.id) == s + 1
    # P1 : la relation est dans le diagramme renvoyé à l'ouverture (CU 1.6).
    relations = ouvrir(api, p1.id, p1.responsable)["diagramme"]["relationships"]
    assert i("r_lig_prd") in {x["id"] for x in relations}


def test_t02_utilisateur_non_identifie_ou_inconnu(api, base, p1, i):
    """Utilisateur non identifié ou inconnu

    Référence : CU 2.4, § 4.7.7, tableau des erreurs (401, rien n'est modifié).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )

    sans_en_tete = api.post(f"/api/projets/{p1.id}/relations", json=corps)
    inconnu = _relier(api, p1.id, p1.inconnu, corps)

    assert sans_en_tete.status_code == 401, sans_en_tete.text
    assert inconnu.status_code == 401, inconnu.text
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_lig_prd"))


def test_t03_utilisateur_non_autorise(api, base, p1, i):
    """Utilisateur non autorisé

    Référence : CU 2.4, § 4.7.7, RG-05, RG-06, EX-08 (403 pour le non-participant et pour le relecteur).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )

    etranger = _relier(api, p1.id, p1.etranger, corps)
    relecteur = _relier(api, p1.id, p1.relecteur, corps)

    assert etranger.status_code == 403, etranger.text
    assert relecteur.status_code == 403, relecteur.text
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_lig_prd"))


@pytest.mark.parametrize("cas", ["champ_absent", "cardinalite_invalide", "identifiant_trop_long"])
def test_t04_relation_mal_formee(api, base, p1, i, cas):
    """Relation mal formée

    Référence : CU 2.4, § 4.7.7 (422 avec un message : champ obligatoire absent, cardinalité autre que
    « one » ou « many », identifiant de plus de 25 caractères), § 4.7.12.
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )
    if cas == "champ_absent":
        del corps["targetFieldId"]
    elif cas == "cardinalite_invalide":
        corps["sourceCardinality"] = "plusieurs"
    else:
        corps["id"] = "r" * 26

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s
    assert not _existe(base, corps["id"])


@pytest.mark.parametrize(
    "cas", ["table_inexistante", "colonne_inexistante", "colonne_d_une_autre_table", "table_supprimee"]
)
def test_t05_table_ou_colonne_introuvable(api, base, p1, i, cas):
    """Table ou colonne introuvable

    Référence : CU 2.4, § 4.7.7, RG-15 (422 avec un message : table ou colonne introuvable, supprimée,
    ou colonne qui n'appartient pas à la table indiquée). Le dernier cas suppose le CU 2.3 livré.
    """
    s = base.sequence(p1.id)
    source, cible = (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    if cas == "table_inexistante":
        cible = ("t_inexistante_000000000", i("c_prd_id"))
    elif cas == "colonne_inexistante":
        cible = (i("p_prd"), "c_inexistante_00000000")
    elif cas == "colonne_d_une_autre_table":
        source = (i("p_lig"), i("c_cmd_cli"))  # colonne de « commandes », table annoncée « lignes_commande »
    else:
        supprimer_table(api, p1.id, p1.responsable, i("p_cat"))
        s = base.sequence(p1.id)  # la suppression est elle-même une opération numérotée (RG-16)
        source, cible = (i("p_cat"), i("c_cat_par")), (i("p_cli"), i("c_cli_id"))

    r = _relier(api, p1.id, p1.responsable, relation(i("r_err"), "fk_erreur", source, cible))

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_err"))


def test_t06_identifiant_de_relation_deja_utilise(api, base, p1, i):
    """Identifiant de relation déjà utilisé

    Référence : CU 2.4, § 4.7.7, P3 (422 avec un message, rien n'est créé).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_cmd_cli"),  # identifiant de fk_commandes_clients, déjà présent dans P1
        "fk_lignes_produits",
        (i("p_lig"), i("c_lig_prd")),
        (i("p_prd"), i("c_prd_id")),
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s
    assert _nb_relations(base, p1.id) == 1, "fk_commandes_clients seule, inchangée"


def test_t07_colonne_source_identique_a_la_colonne_cible(api, base, p1, i):
    """Colonne source identique à la colonne cible

    Référence : CU 2.4, § 4.7.7, RG-13 (422 avec un message, rien n'est créé).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_refl"), "fk_clients_clients", (i("p_cli"), i("c_cli_id")), (i("p_cli"), i("c_cli_id"))
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_refl"))


@pytest.mark.parametrize("cas", ["colonne_ordinaire", "cle_primaire_composite"])
def test_t08_cible_ni_cle_primaire_ni_unique(api, base, p1, i, cas):
    """Cible ni clé primaire ni unique

    Référence : CU 2.4, § 4.7.7, RG-13 (422, « cible non unique »). Une colonne d'une clé primaire
    COMPOSITE n'est pas unique à elle seule (§ 4.7.4, colonne cible valide).
    """
    s = base.sequence(p1.id)
    cible = (i("p_cli"), i("c_cli_nom")) if cas == "colonne_ordinaire" else (i("p_lig"), i("c_lig_cmd"))

    r = _relier(api, p1.id, p1.responsable, relation(i("r_cible"), "fk_cible", (i("p_cmd"), i("c_cmd_cli")), cible))

    assert r.status_code == 422, r.text
    message = str(r.json().get("detail", ""))
    # Le cahier attend un message « cible non unique » : il distingue ce refus d'un élément introuvable.
    assert "uniqu" in message.lower() and "cible" in message.lower(), message
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_cible"))


def test_t09_nom_de_relation_deja_utilise(api, base, p1, i):
    """Nom de relation déjà utilisé

    Référence : CU 2.4, § 4.7.4 (« le nom est unique dans le projet ») et § 4.7.7 (422 avec un message).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_lig_prd"),
        "fk_commandes_clients",  # nom déjà porté par la relation de P1
        (i("p_lig"), i("c_lig_prd")),
        (i("p_prd"), i("c_prd_id")),
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_lig_prd"))


def test_t10_types_incompatibles_relation_creee_avec_avertissement(api, base, p1, i):
    """Types incompatibles : relation créée avec avertissement

    Référence : CU 2.4, § 4.7.7 (201 avec TYPE_INCOMPATIBLE, qui dit que la clé étrangère ne fonctionnera
    pas dans le script SQL), RG-13, EX-05. commandes.id_client (int) vers clients.email (varchar unique).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_cmd_mail"), "fk_commandes_email", (i("p_cmd"), i("c_cmd_cli")), (i("p_cli"), i("c_cli_mail"))
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert "TYPE_INCOMPATIBLE" in _codes(reponse), reponse["avertissements"]
    incompatible = next(a for a in reponse["avertissements"] if a["code"] == "TYPE_INCOMPATIBLE")
    assert "script SQL" in incompatible["message"], incompatible["message"]
    assert reponse["numero_sequence"] == s + 1
    assert _existe(base, i("r_cmd_mail")), "L'avertissement ne bloque pas : la relation est enregistrée"


@pytest.mark.parametrize("cas", ["relation_en_double", "relation_reflexive"])
def test_t11_relation_en_double_et_relation_vers_la_meme_table(api, base, p1, i, cas):
    """Relation en double et relation vers la même table

    Référence : CU 2.4, § 4.7.7, EX-05 (201 avec RELATION_EN_DOUBLE, puis avec RELATION_REFLEXIVE :
    les deux relations sont enregistrées).
    """
    s = base.sequence(p1.id)
    if cas == "relation_en_double":  # mêmes colonnes que fk_commandes_clients, autre identifiant et autre nom
        corps = relation(
            i("r_cmd_cli2"), "fk_commandes_clients_2", (i("p_cmd"), i("c_cmd_cli")), (i("p_cli"), i("c_cli_id"))
        )
        attendu = "RELATION_EN_DOUBLE"
    else:  # categories.id_parent vers categories.id_categorie (hiérarchie)
        corps = relation(
            i("r_cat_cat"), "fk_categories_parent", (i("p_cat"), i("c_cat_par")), (i("p_cat"), i("c_cat_id"))
        )
        attendu = "RELATION_REFLEXIVE"

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert attendu in _codes(reponse), reponse["avertissements"]
    assert reponse["numero_sequence"] == s + 1
    assert _existe(base, corps["id"])


def test_t12_sens_du_lien_trace_dans_l_editeur():
    """Sens du lien tracé dans l'éditeur

    Référence : CU 2.4, § 4.7.4 (sens de la relation). L'éditeur retourne la relation avant l'envoi quand
    la clé étrangère est sur la cible : ce retournement est fait par le navigateur, le serveur n'inverse
    rien. Le tracé et le rechargement du diagramme ne sont pas observables depuis l'API.
    """
    pytest.skip(
        "Manuel : tracer le lien dans l'éditeur (clients.id_client vers commandes.id_client, one vers many) "
        "puis recharger le projet. Côté API, le retournement relève du front ; le serveur reçoit déjà la clé "
        "étrangère en source (test extra « le serveur n'inverse pas la relation reçue »)."
    )


def test_t13_refus_affiche_et_nom_par_defaut_trop_long():
    """Refus affiché et nom par défaut trop long

    Référence : CU 2.4, § 4.7.10 (choix de conception côté éditeur). L'affichage du motif du refus et la
    troncature du nom par défaut <table>_<colonne>_fk à 63 octets sont faits par l'éditeur.
    """
    pytest.skip(
        "Manuel : dans l'éditeur, tracer un lien vers clients.nom (cible non unique) et vérifier que le motif "
        "du refus 422 est affiché ; puis relier deux tables dont le nom par défaut dépasse 63 octets. "
        "Côté API, le refus est couvert par le test 8."
    )


# ---------------------------------------------------------------------------------------------
# Cas ajoutés (absents du cahier : à y ajouter)
# ---------------------------------------------------------------------------------------------


def test_extra_concepteur_non_responsable(api, base, p1, i):
    """Un concepteur qui n'est pas le responsable relie deux tables

    Référence : CU 2.4, § 4.7.8, RG-06 (seul un concepteur modifie le schéma ; le rôle suffit, être
    responsable n'est pas demandé). U2 du jeu de données des cahiers.
    """
    corps = relation(
        i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )

    r = _relier(api, p1.id, p1.concepteur2, corps)

    assert r.status_code == 201, r.text
    auteur = base.valeur(
        "SELECT id_auteur FROM operation WHERE id_projet = :p AND id_entite = :r", p=p1.id, r=i("r_lig_prd")
    )
    assert auteur == p1.concepteur2


def test_extra_ordre_403_avant_422(api, base, p1, i):
    """Ordre des contrôles : une relation mal formée envoyée par un relecteur reçoit 403, pas 422

    Référence : CU 2.4, § 4.7.7 (« l'ordre des contrôles est : 401, 403, puis 422 »).
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )
    corps["sourceCardinality"] = "plusieurs"

    r = _relier(api, p1.id, p1.relecteur, corps)

    assert r.status_code == 403, r.text
    assert base.sequence(p1.id) == s


def test_extra_le_serveur_n_inverse_pas_la_relation_recue(api, base, p1, i):
    """Le serveur n'inverse rien : une cible non unique est refusée même si la source est unique

    Référence : CU 2.4, § 4.7.4 (sens de la relation : « le serveur n'inverse rien ») et § 4.7.10.
    Partie automatisable du test 12 du cahier : la relation clients.id_client (one) vers
    commandes.id_client (many) envoyée telle quelle, sans retournement par l'éditeur, est refusée.
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_inverse"),
        "fk_clients_commandes",
        (i("p_cli"), i("c_cli_id")),  # source = la clé primaire : l'éditeur aurait dû retourner la relation
        (i("p_cmd"), i("c_cmd_cli")),  # cible = colonne ordinaire
        cardinalite_source="one",
        cardinalite_cible="many",
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_inverse"))


def test_extra_types_differents_mais_compatibles(api, base, p1, i):
    """Types différents mais compatibles : relation créée avec un avertissement

    Référence : CU 2.4, § 4.7.7 (ligne « types différents mais compatibles : 201, avec un avertissement »).
    Le dossier ne nomme pas le code de cet avertissement : le test contrôle seulement qu'il y en a un et
    que ce n'est pas TYPE_INCOMPATIBLE (point à faire confirmer par l'équipe).
    """
    ajouter_table(
        api,
        p1.id,
        p1.responsable,
        table(i("p_four"), "fournisseurs", [cle(i("c_four_id"), "id_fournisseur", "bigint")]),
    )
    s = base.sequence(p1.id)
    corps = relation(
        i("r_cmd_four"), "fk_commandes_fournisseur", (i("p_cmd"), i("c_cmd_cli")), (i("p_four"), i("c_four_id"))
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 201, r.text
    reponse = r.json()
    assert reponse["avertissements"], "Des types différents doivent être signalés (§ 4.7.7)"
    assert "TYPE_INCOMPATIBLE" not in _codes(reponse), reponse["avertissements"]
    assert reponse["numero_sequence"] == s + 1
    assert _existe(base, i("r_cmd_four"))


def test_extra_valeur_refusee_par_la_base(api, base, p1, i):
    """Valeur refusée par la base (caractère NUL) : 422, rien n'est enregistré

    Référence : CU 2.4, § 4.7.7 (« la transaction est annulée, l'état précédent est intact »).
    Réserve du cahier.
    """
    s = base.sequence(p1.id)
    corps = relation(
        i("r_nul"), "fk_nul\x00interdit", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id"))
    )

    r = _relier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s
    assert not _existe(base, i("r_nul"))
    assert _nb_relations(base, p1.id) == 1, "fk_commandes_clients seule, inchangée"


def test_extra_projet_inexistant(api, projet, i):
    """Projet inexistant : 404

    Référence : CU 2.4, ordre des contrôles du contexte de recette du sprint 2 (401, 403, 422, 404).
    Le § 4.7.12 ne liste pas le 404 : cohérence avec les CU 1.5 et 1.6 (point à faire confirmer).
    """
    corps = relation(i("r_lig_prd"), "fk_lignes_produits", (i("p_lig"), i("c_lig_prd")), (i("p_prd"), i("c_prd_id")))

    r = _relier(api, uuid4(), projet.responsable, corps)

    assert r.status_code == 404, r.text


def test_extra_relation_masquee_par_la_suppression_de_sa_table(api, base, p1, i):
    """Une relation disparaît du schéma courant avec sa table (suppression logique)

    Référence : CU 2.4, § 4.7.8, RG-15 (« une relation disparaît du schéma courant avec sa table ou sa
    colonne »), P4 (sa ligne n'est pas effacée). Suppose le CU 2.3 livré.
    """
    supprimer_table(api, p1.id, p1.responsable, i("p_cmd"))

    relations = ouvrir(api, p1.id, p1.responsable)["diagramme"]["relationships"]

    assert i("r_cmd_cli") not in {x["id"] for x in relations}
    assert _existe(base, i("r_cmd_cli")), "P4 : rien n'est effacé, la ligne de la relation reste en base"


def test_extra_relation_apres_restauration_de_la_table(api, base, p1, i):
    """La relation réapparaît quand sa table est restaurée

    Référence : CU 2.4, § 4.7.8, RG-15 ; CU 2.1, § 4.4.10 (« les relations dont les deux colonnes sont de
    nouveau actives réapparaissent »). Suppose les CU 2.1 et 2.3 livrés.
    """
    supprimer_table(api, p1.id, p1.responsable, i("p_cmd"))
    ajouter_table(api, p1.id, p1.responsable, table_p1_commandes(i))

    relations = ouvrir(api, p1.id, p1.responsable)["diagramme"]["relationships"]

    assert i("r_cmd_cli") in {x["id"] for x in relations}


def _modifier(api, id_projet, utilisateur, corps):
    return api.put(f"/api/projets/{id_projet}/relations/{corps['id']}", json=corps, headers=en_tete(utilisateur))


def test_extra_modifier_une_relation(api, base, p1, i):
    """Renommer une relation, puis la passer en plusieurs à plusieurs

    Référence : suite du CU 2.4 (DRAFTDB-84), RG-10, RG-16. Le dossier ne décrit pas ce cas : contrat à valider.
    """
    s = base.sequence(p1.id)
    corps = relation(i("r_cmd_cli"), "fk_renommee", (i("p_cmd"), i("c_cmd_cli")), (i("p_cli"), i("c_cli_id")))

    renommee = _modifier(api, p1.id, p1.responsable, corps)
    plusieurs = _modifier(api, p1.id, p1.responsable, {**corps, "targetCardinality": "many"})

    assert renommee.status_code == 200, renommee.text
    assert renommee.json() == {"relation": corps, "numero_sequence": s + 1, "avertissements": []}
    assert plusieurs.status_code == 200, plusieurs.text
    assert _codes(plusieurs.json()) == {"CLE_ETRANGERE_RETIREE"}
    assert base.sequence(p1.id) == s + 2
    (relue,) = ouvrir(api, p1.id, p1.responsable)["diagramme"]["relationships"]
    assert (relue["name"], relue["targetCardinality"]) == ("fk_renommee", "many")


def test_extra_modifier_ne_change_pas_les_colonnes(api, base, p1, i):
    """Une modification ne peut pas relier d'autres colonnes

    Référence : suite du CU 2.4 (DRAFTDB-84). Relier d'autres colonnes, c'est supprimer puis créer.
    """
    s = base.sequence(p1.id)
    corps = relation(i("r_cmd_cli"), "fk_renommee", (i("p_cmd"), i("c_cmd_cli")), (i("p_prd"), i("c_prd_id")))

    r = _modifier(api, p1.id, p1.responsable, corps)

    assert r.status_code == 422, r.text
    assert base.sequence(p1.id) == s
