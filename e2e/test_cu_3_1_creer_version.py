"""CU 3.1 · Créer une version nommée

Attendus : cahier de recette du sprint 2 (CU 3.1, 11 tests) et dossier de conception V1.5, § 4.9
(§ 4.9.6 scénario nominal, § 4.9.7 erreurs, § 4.9.9 données écrites, § 4.9.10 choix de conception).
Route : POST /api/projets/{id_projet}/versions, corps {nom, description}.

La ROUTE et le CORPS ne sont pas fixés par le dossier (§ 4.9.1 : « à définir avec le contrat de l'API »,
§ 4.9.12) : ils sont lus dans le code, comme le demande le contexte de recette du sprint 2. Tous les
autres attendus (droits, codes de réponse, numérotation, données écrites) viennent du dossier et du cahier.

Le jeu de données P1 est monté par la route d'import (CU 1.5). Le test 11 s'appuie aussi sur la
suppression d'une table (CU 2.3) et sur la consultation d'une version (CU 3.2) ; le test 2 sur la
modification d'une colonne (CU 2.2).
"""

from uuid import UUID, uuid4

import pytest

from e2e.donnees import diagramme_p1, en_meme_temps, en_tete, importer, supprimer_table

pytestmark = pytest.mark.cu("3.1")

DESCRIPTION = "État initial du schéma"


@pytest.fixture
def p1(api, projet, i):
    """Projet P1 des cahiers du sprint 2, monté par l'import (CU 1.5)."""
    importer(api, projet.id, projet.responsable, diagramme_p1(i))
    return projet


def _creer(api, id_projet, utilisateur, nom="v1-initiale", description=DESCRIPTION):
    corps = {}
    if nom is not None:
        corps["nom"] = nom
    if description is not None:
        corps["description"] = description
    return api.post(f"/api/projets/{id_projet}/versions", json=corps, headers=en_tete(utilisateur))


def _nb_versions(base, id_projet) -> int:
    return base.valeur("SELECT count(*) FROM version WHERE id_projet = :p", p=id_projet)


def _nb_evenements_version(base, id_projet) -> int:
    return base.valeur(
        "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'VERSION'", p=id_projet
    )


def _rien_cree(base, id_projet, versions=0, evenements=0) -> None:
    assert _nb_versions(base, id_projet) == versions, "Aucune version ne doit être créée"
    assert _nb_evenements_version(base, id_projet) == evenements, "Aucun événement VERSION ne doit être créé"


# ---------------------------------------------------------------------------------------------
# Tests du cahier de recette
# ---------------------------------------------------------------------------------------------


def test_t01_creation_nominale_d_une_version_nommee(api, base, p1, i):
    """Création nominale d'une version nommée

    Référence : CU 3.1, scénario nominal (§ 4.9.6), RG-17, RG-18, RG-19 ; § 4.9.9 (une ligne dans version,
    un événement VERSION). L'apparition de la version dans l'historique de l'éditeur se vérifie dans l'éditeur.
    """
    s = base.sequence(p1.id)

    r = _creer(api, p1.id, p1.responsable)

    assert r.status_code == 201, r.text
    version = r.json()
    assert version["numero"] == 1
    assert version["statut"] == "BROUILLON"
    assert version["nature"] == "NOMMEE"
    assert version["nom"] == "v1-initiale"
    assert version["description"] == DESCRIPTION
    assert version["numero_sequence"] == s
    assert UUID(version["id_auteur"]) == p1.responsable
    assert "instantane" not in version and "diagramme" not in version, "La réponse ne contient pas l'instantané"
    ligne = base.ligne(
        "SELECT nature, numero, nom, description, statut, numero_sequence, id_auteur, instantane"
        " FROM version WHERE id_version = :v",
        v=version["id_version"],
    )
    assert {k: ligne[k] for k in ("nature", "numero", "nom", "description", "statut", "numero_sequence")} == {
        "nature": "NOMMEE",
        "numero": 1,
        "nom": "v1-initiale",
        "description": DESCRIPTION,
        "statut": "BROUILLON",
        "numero_sequence": s,
    }
    assert ligne["id_auteur"] == p1.responsable
    # § 4.9.4 / P3 : l'instantané est le diagramme complet, avec les identifiants ChartDB conservés.
    instantane = ligne["instantane"]
    assert {t["id"] for t in instantane["tables"]} == {
        i("p_cli"), i("p_cmd"), i("p_prd"), i("p_lig"), i("p_cat")
    }
    assert {x["id"] for x in instantane["relationships"]} == {i("r_cmd_cli")}
    evenement = base.ligne(
        "SELECT id_utilisateur FROM evenement_journal WHERE id_projet = :p AND nature = 'VERSION'", p=p1.id
    )
    assert evenement == {"id_utilisateur": p1.responsable}


def test_t02_numero_de_version_suivant(api, base, p1, i):
    """Numéro de version suivant

    Référence : CU 3.1, RG-16, RG-18 ; § 4.9.4 (« la version reprend le numéro de séquence du projet, sans
    créer d'opération »). Le renommage de colonne passe par la route du CU 2.2.
    """
    assert _creer(api, p1.id, p1.responsable).status_code == 201
    renommage = api.patch(
        f"/api/projets/{p1.id}/tables/{i('p_cli')}",
        json={"nature": "renommer_colonne", "id_colonne": i("c_cli_nom"), "name": "nom_client"},
        headers=en_tete(p1.responsable),
    )
    assert renommage.status_code == 200, renommage.text
    n2 = renommage.json()["numero_sequence"]
    operations = base.nb_operations(p1.id)

    r = _creer(api, p1.id, p1.responsable, nom="v2-evolution", description="Après renommage")

    assert r.status_code == 201, r.text
    assert r.json()["numero"] == 2
    assert r.json()["numero_sequence"] == n2
    assert base.sequence(p1.id) == n2, "Le numéro de séquence du projet n'a pas bougé"
    assert base.nb_operations(p1.id) == operations, "Aucune opération n'a été ajoutée"


def test_t03_utilisateur_non_identifie_ou_inconnu(api, base, p1):
    """Utilisateur non identifié ou inconnu

    Référence : CU 3.1, § 4.9.7, tableau des erreurs (401, rien n'est créé).
    """
    corps = {"nom": "v1-initiale", "description": DESCRIPTION}

    sans_en_tete = api.post(f"/api/projets/{p1.id}/versions", json=corps)
    inconnu = _creer(api, p1.id, p1.inconnu)

    assert sans_en_tete.status_code == 401, sans_en_tete.text
    assert inconnu.status_code == 401, inconnu.text
    _rien_cree(base, p1.id)


def test_t04_utilisateur_qui_ne_participe_pas_au_projet(api, base, p1):
    """Utilisateur qui ne participe pas au projet

    Référence : CU 3.1, § 4.9.7, RG-05, EX-08 (403, rien n'est créé).
    """
    r = _creer(api, p1.id, p1.etranger)

    assert r.status_code == 403, r.text
    _rien_cree(base, p1.id)


def test_t05_participant_qui_n_est_pas_responsable(api, base, p1):
    """Participant qui n'est pas responsable

    Référence : CU 3.1, § 4.9.7, RG-18 (403 pour le concepteur non responsable et pour le relecteur).
    """
    concepteur = _creer(api, p1.id, p1.concepteur2)
    relecteur = _creer(api, p1.id, p1.relecteur)

    assert concepteur.status_code == 403, concepteur.text
    assert relecteur.status_code == 403, relecteur.text
    _rien_cree(base, p1.id)


@pytest.mark.parametrize(
    ("nom", "description"),
    [(None, DESCRIPTION), ("", DESCRIPTION), ("v1-initiale", None), ("v1-initiale", "")],
    ids=["sans_nom", "nom_vide", "sans_description", "description_vide"],
)
def test_t06_nom_ou_description_absent(api, base, p1, nom, description):
    """Nom ou description absent

    Référence : CU 3.1, § 4.9.7, RG-18 (422 avec un message, rien n'est créé).
    """
    r = _creer(api, p1.id, p1.responsable, nom=nom, description=description)

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    _rien_cree(base, p1.id)


def test_t07_nom_deja_pris_dans_le_projet(api, base, p1):
    """Nom déjà pris dans le projet

    Référence : CU 3.1, § 4.9.7, RG-18 (422 avec un message ; aucune nouvelle version, aucun nouvel événement).
    """
    assert _creer(api, p1.id, p1.responsable).status_code == 201

    r = _creer(api, p1.id, p1.responsable, description="Autre description")

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    _rien_cree(base, p1.id, versions=1, evenements=1)


@pytest.mark.parametrize("cas", ["schema_inchange", "schema_vide"])
def test_t08_version_sans_changement_ou_schema_vide(api, base, projet, i, cas):
    """Version sans changement ou schéma vide

    Référence : CU 3.1, § 4.9.7 (« 201 : la version est créée quand même », à valider), § 4.9.12. La version
    reprend le numéro de séquence courant du projet.
    """
    if cas == "schema_inchange":
        importer(api, projet.id, projet.responsable, diagramme_p1(i))
        assert _creer(api, projet.id, projet.responsable, nom="v2-evolution").status_code == 201
        nom = "v3-identique"
    else:
        nom = "v1-vide"
    s = base.sequence(projet.id)

    r = _creer(api, projet.id, projet.responsable, nom=nom)

    assert r.status_code == 201, r.text
    assert r.json()["numero_sequence"] == s
    if cas == "schema_vide":
        instantane = base.valeur("SELECT instantane FROM version WHERE id_version = :v", v=r.json()["id_version"])
        assert instantane["tables"] == []


@pytest.mark.parametrize("methode", ["PATCH", "PUT", "DELETE"])
def test_t09_version_non_modifiable(api, base, p1, methode):
    """Version non modifiable

    Référence : CU 3.1, § 4.9.11 (« aucune route ne modifie ni ne supprime une version »), RG-18, P4.
    Refus attendu : 405 ou 404 ; le nom, la description et l'instantané sont inchangés.
    """
    version = _creer(api, p1.id, p1.responsable).json()
    avant = base.ligne(
        "SELECT nom, description, instantane FROM version WHERE id_version = :v", v=version["id_version"]
    )

    r = api.request(
        methode,
        f"/api/projets/{p1.id}/versions/{version['id_version']}",
        json={"nom": "renomee", "description": "modifiée"} if methode != "DELETE" else None,
        headers=en_tete(p1.responsable),
    )

    assert r.status_code in (404, 405), r.text
    apres = base.ligne(
        "SELECT nom, description, instantane FROM version WHERE id_version = :v", v=version["id_version"]
    )
    assert apres == avant


def test_t10_deux_creations_simultanees(api, base_url, base, p1):
    """Deux créations simultanées

    Référence : CU 3.1, § 4.9.10 (verrou du projet : « deux versions créées en même temps ne reçoivent pas le
    même numéro »), RG-18, P2. Deux fils, une barrière.
    """

    def creer(nom):
        def appel(client):
            return client.post(
                f"/api/projets/{p1.id}/versions",
                json={"nom": nom, "description": DESCRIPTION},
                headers=en_tete(p1.responsable),
            )

        return appel

    r_a, r_b = en_meme_temps(base_url, [creer("v-a"), creer("v-b")])

    assert r_a.status_code == 201, r_a.text
    assert r_b.status_code == 201, r_b.text
    assert sorted([r_a.json()["numero"], r_b.json()["numero"]]) == [1, 2], "Deux numéros différents et consécutifs"
    assert _nb_versions(base, p1.id) == 2


def test_t11_instantane_sans_elements_supprimes(api, base, p1, i):
    """Instantané sans éléments supprimés

    Référence : CU 3.1, RG-15 ; § 4.9.4 (« les éléments supprimés logiquement n'en font pas partie »).
    Suppose les CU 2.3 (suppression) et 3.2 (consultation) livrés.
    """
    supprimer_table(api, p1.id, p1.responsable, i("p_cat"))
    version = _creer(api, p1.id, p1.responsable)
    assert version.status_code == 201, version.text

    r = api.get(f"/api/projets/{p1.id}/versions/{version.json()['id_version']}", headers=en_tete(p1.responsable))

    assert r.status_code == 200, r.text
    tables = {t["id"] for t in r.json()["diagramme"]["tables"]}
    assert i("p_cat") not in tables, "La table supprimée ne figure pas dans la version"
    assert {i("p_cli"), i("p_cmd"), i("p_prd"), i("p_lig")} <= tables


# ---------------------------------------------------------------------------------------------
# Cas ajoutés (absents du cahier : à y ajouter)
# ---------------------------------------------------------------------------------------------


def test_extra_ordre_403_avant_422(api, base, p1):
    """Ordre des contrôles : un corps invalide envoyé par un non-responsable reçoit 403, pas 422

    Référence : CU 3.1, § 4.9.7 (« l'ordre est : 401, 403, puis 422 »).
    """
    r = _creer(api, p1.id, p1.concepteur2, nom="", description="")

    assert r.status_code == 403, r.text
    _rien_cree(base, p1.id)


def test_extra_meme_nom_dans_un_autre_projet(api, base, p1, projet):
    """Le même nom de version dans deux projets différents est accepté

    Référence : CU 3.1, RG-18, § 4.9.5 (« unique dans le projet » : l'unicité est propre au projet).
    """
    assert _creer(api, p1.id, p1.responsable).status_code == 201
    autre = uuid4()
    base.executer(
        "INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, :nom, :r)",
        p=autre,
        nom=f"Autre projet {autre.hex[:8]}",
        r=projet.responsable,
    )
    base.executer(
        "INSERT INTO participation (id_utilisateur, id_projet, est_concepteur, est_relecteur) VALUES (:u, :p, true, false)",
        u=projet.responsable,
        p=autre,
    )

    r = _creer(api, autre, projet.responsable)

    assert r.status_code == 201, r.text
    assert r.json()["numero"] == 1, "La numérotation repart de 1 dans chaque projet"


def test_extra_valeur_refusee_par_la_base(api, base, p1):
    """Valeur refusée par la base (caractère NUL) : 422, rien n'est enregistré

    Référence : CU 3.1, § 4.9.7 (« la transaction est annulée, l'état précédent est intact »). Réserve du cahier.
    """
    r = _creer(api, p1.id, p1.responsable, nom="v1\x00nul")

    assert r.status_code == 422, r.text
    _rien_cree(base, p1.id)


def test_extra_la_version_ne_touche_pas_au_schema(api, base, p1):
    """La création ne modifie ni le numéro de séquence, ni les opérations, ni les éléments du schéma

    Référence : CU 3.1, § 4.9.9 (« aucune écriture dans projet, operation ni element_schema »), P4.
    """
    s, operations = base.sequence(p1.id), base.nb_operations(p1.id)
    elements = base.valeur("SELECT count(*) FROM element_schema WHERE id_projet = :p", p=p1.id)

    assert _creer(api, p1.id, p1.responsable).status_code == 201

    assert base.sequence(p1.id) == s
    assert base.nb_operations(p1.id) == operations
    assert base.valeur("SELECT count(*) FROM element_schema WHERE id_projet = :p", p=p1.id) == elements


def test_extra_instantane_fige_apres_modification_du_schema(api, base, p1, i):
    """L'instantané n'est pas modifié par une modification ultérieure du schéma

    Référence : CU 3.1, RG-17, RG-18 (la version est figée dès sa création).
    """
    version = _creer(api, p1.id, p1.responsable).json()
    avant = base.valeur("SELECT instantane FROM version WHERE id_version = :v", v=version["id_version"])

    r = api.patch(
        f"/api/projets/{p1.id}/tables/{i('p_cmd')}",
        json={"nature": "renommer_table", "name": "commande_client"},
        headers=en_tete(p1.responsable),
    )
    assert r.status_code == 200, r.text

    apres = base.valeur("SELECT instantane FROM version WHERE id_version = :v", v=version["id_version"])
    assert apres == avant
    assert {t["name"] for t in apres["tables"]} >= {"commandes"}


def test_extra_projet_inexistant(api, projet):
    """Projet inexistant : 404

    Référence : CU 3.1, cohérence avec les CU 1.5, 1.6, 2.2 et 2.4 (le § 4.9.7 ne le liste pas).
    """
    r = _creer(api, uuid4(), projet.responsable)

    assert r.status_code == 404, r.text
