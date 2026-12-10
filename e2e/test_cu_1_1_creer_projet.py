"""CU 1.1 · Créer un projet

Attendus : cahier de recette du sprint 1 (CU 1.1) et dossier de conception V1.5, § 4.1 et § 5.1.3.
Route : POST /api/projets.
"""

import pytest

from e2e.donnees import en_tete

pytestmark = pytest.mark.cu("1.1")


def _projets_nommes(base, nom: str) -> int:
    return base.valeur("SELECT count(*) FROM projet WHERE nom = :n", n=nom)


def test_t01_creation_avec_nom_et_description(api, base, projet, i):
    """Création d'un projet avec nom et description

    Référence : CU 1.1, scénario 1-7, RG-04, RG-08 ; § 5.1.3 (sortie 201).
    """
    nom = f"Projet test {i('p')}"
    r = api.post(
        "/api/projets", json={"nom": nom, "description": "Premier projet de test"}, headers=en_tete(projet.etranger)
    )

    assert r.status_code == 201, r.text
    cree = r.json()
    assert cree["nom"] == nom
    assert cree["description"] == "Premier projet de test"
    assert cree["type_base"] == "generic"
    assert cree["numero_sequence"] == 0

    # « L'éditeur ouvre le projet : son schéma est vide » : vérifié par la route d'ouverture (CU 1.6).
    ouvert = api.get(f"/api/projets/{cree['id_projet']}", headers=en_tete(projet.etranger))
    assert ouvert.status_code == 200, ouvert.text
    assert ouvert.json()["diagramme"]["tables"] == []


def test_t02_utilisateur_non_identifie_ou_inconnu(api, base, projet, i):
    """Utilisateur non identifié ou inconnu

    Référence : CU 1.1, tableau des erreurs (401).
    """
    nom = f"Projet refusé {i('p')}"
    sans_en_tete = api.post("/api/projets", json={"nom": nom})
    inconnu = api.post("/api/projets", json={"nom": nom}, headers=en_tete(projet.inconnu))

    assert sans_en_tete.status_code == 401
    assert inconnu.status_code == 401
    assert _projets_nommes(base, nom) == 0


@pytest.mark.parametrize(
    "corps",
    [
        pytest.param({"description": "sans nom"}, id="sans_nom"),
        pytest.param({"nom": ""}, id="nom_vide"),
        pytest.param({"nom": "n" * 101}, id="nom_101"),
        pytest.param({"nom": "{nom}", "description": "d" * 501}, id="description_501"),
    ],
)
def test_t03_formulaire_invalide_refuse_par_le_serveur(api, base, projet, i, corps):
    """Formulaire invalide contrôlé par le serveur : refus

    Référence : CU 1.1, P2, tableau des erreurs (422 avec un message, rien n'est créé).
    """
    nom_reference = f"Projet invalide {i('p')}"
    corps = {k: (nom_reference if v == "{nom}" else v) for k, v in corps.items()}
    avant = base.valeur("SELECT count(*) FROM projet WHERE id_responsable = :u", u=projet.etranger)

    r = api.post("/api/projets", json=corps, headers=en_tete(projet.etranger))

    assert r.status_code == 422, r.text
    assert r.json().get("detail"), "Le 422 doit porter un message"
    assert base.valeur("SELECT count(*) FROM projet WHERE id_responsable = :u", u=projet.etranger) == avant


def test_t03_formulaire_aux_limites_accepte(api, base, projet, i):
    """Formulaire invalide contrôlé par le serveur : limites acceptées (nom de 100, description de 500)

    Référence : CU 1.1, P2 ; § 5.1.3 (nom de 1 à 100 caractères, description de 500 au plus).
    """
    nom = i("p").ljust(100, "n")  # unique à chaque test, pour ne pas dépendre des données déjà en base
    assert len(nom) == 100
    r = api.post("/api/projets", json={"nom": nom, "description": "d" * 500}, headers=en_tete(projet.etranger))

    assert r.status_code == 201, r.text


def test_t04_champ_obligatoire_manquant_dans_l_editeur():
    """Champ obligatoire manquant dans l'éditeur

    Référence : CU 1.1, scénario 2 (contrôle de l'éditeur, aucune requête envoyée).
    """
    pytest.skip("Manuel : contrôle fait par l'éditeur avant l'envoi, hors de portée d'un test d'API")


def test_extra_donnees_ecrites_a_la_creation(api, base, projet, i):
    """Données écrites à la création : projet, participation du créateur, événement du journal

    Référence : CU 1.1, § 4.1.9, RG-04, RG-05, RG-06, P4. Réserve du cahier (« données écrites : non testées »).
    """
    r = api.post("/api/projets", json={"nom": f"Projet {i('p')}"}, headers=en_tete(projet.etranger))
    assert r.status_code == 201, r.text
    id_projet = r.json()["id_projet"]

    ligne = base.ligne(
        "SELECT type_base, numero_sequence, id_responsable FROM projet WHERE id_projet = :p", p=id_projet
    )
    assert ligne == {"type_base": "generic", "numero_sequence": 0, "id_responsable": projet.etranger}
    participation = base.ligne(
        "SELECT est_concepteur, est_relecteur FROM participation WHERE id_projet = :p AND id_utilisateur = :u",
        p=id_projet,
        u=projet.etranger,
    )
    assert participation == {"est_concepteur": True, "est_relecteur": False}
    natures = [
        l["nature"]
        for l in base.lignes(
            "SELECT nature FROM evenement_journal WHERE id_projet = :p AND id_utilisateur = :u",
            p=id_projet,
            u=projet.etranger,
        )
    ]
    assert natures == ["CREATION_PROJET"]
    assert base.nb_operations(id_projet) == 0
    assert base.valeur("SELECT count(*) FROM element_schema WHERE id_projet = :p", p=id_projet) == 0


def test_extra_nom_de_projet_deja_pris(api, base, projet, i):
    """Nom de projet déjà pris : le second projet est refusé (422), rien n'est créé

    Référence : CU 1.1, réserve du cahier (« deux projets de même nom »). Décision de l'équipe : un nom de projet est
    unique. Le dossier V1.5 dit l'inverse (§ 4.1.7 « 201 », § 4.1.10 « nom non unique ») : c'est une erreur du dossier,
    à corriger.
    """
    nom = f"Doublon {i('p')}"
    premier = api.post("/api/projets", json={"nom": nom}, headers=en_tete(projet.etranger))
    second = api.post("/api/projets", json={"nom": nom}, headers=en_tete(projet.etranger))

    assert premier.status_code == 201, premier.text
    assert second.status_code == 422, second.text
    assert second.json().get("detail"), "Le 422 doit porter un message"
    assert base.valeur("SELECT count(*) FROM projet WHERE nom = :n", n=nom) == 1


def test_extra_valeur_refusee_par_la_base(api, base, projet, i):
    """Valeur refusée par la base (caractère NUL) : 422, rien n'est créé

    Référence : CU 1.1, § 4.1.7 (422, rollback). Réserve du cahier.
    """
    avant = base.valeur("SELECT count(*) FROM projet WHERE id_responsable = :u", u=projet.etranger)

    r = api.post("/api/projets", json={"nom": f"Projet\x00{i('p')}"}, headers=en_tete(projet.etranger))

    assert r.status_code == 422, r.text
    assert base.valeur("SELECT count(*) FROM projet WHERE id_responsable = :u", u=projet.etranger) == avant
