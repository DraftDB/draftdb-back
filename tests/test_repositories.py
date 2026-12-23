"""Dépôts (app/repositories) : chaque méthode contre la vraie base, dans une transaction annulée à la fin."""

from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.database import transaction_de_requete
from app.repositories import Depots
from app.repositories.colonnes import PROPRIETES_MODIFIABLES
from app.schemas.chartdb import Diagramme
from app.services.importer import construire_lignes
from tests.conftest import diagramme_exemple, i

integration = pytest.mark.integration


@pytest.fixture
def depots(db_session):
    return Depots(db_session)


@pytest.fixture
async def schema(depots, monde):
    """Le diagramme d'exemple (client, commande, une relation) écrit dans le projet du monde."""
    lignes = construire_lignes(Diagramme.model_validate(diagramme_exemple()), monde["projet"])
    await depots.schema.inserer_lignes(lignes)
    return lignes


# --- Depots --------------------------------------------------------------------------------------------------------


class _SessionFactice:
    def __init__(self):
        self.appels = []

    async def rollback(self):
        self.appels.append("rollback")


async def test_depots_partagent_la_meme_session_et_la_pilotent():
    session = _SessionFactice()
    depots = Depots(session)

    await depots.rollback()

    assert session.appels == ["rollback"]
    assert depots.projets._db is session  # noqa: SLF001 : tous les dépôts sur la même transaction
    assert depots.schema._db is session  # noqa: SLF001


# --- Utilisateurs, projets, participations -------------------------------------------------------------------------


@integration
async def test_utilisateur_existe(depots, monde):
    assert await depots.utilisateurs.existe(monde["responsable"]) is True
    assert await depots.utilisateurs.existe(uuid4()) is False


@integration
async def test_projet_lire_et_verrouiller(depots, monde):
    ligne = await depots.projets.lire(monde["projet"])
    assert ligne is not None
    assert ligne["id_responsable"] == monde["responsable"]
    assert ligne["type_base"] == "generic"
    assert ligne["numero_sequence"] == 0
    assert await depots.projets.lire(monde["projet"], verrouiller=True) == ligne
    assert await depots.projets.lire(uuid4()) is None


@integration
async def test_projet_creer_renvoie_les_valeurs_de_la_base(depots, monde):
    assert await depots.projets.nom_pris("Nouveau") is False
    projet = await depots.projets.creer("Nouveau", None, monde["responsable"])

    assert projet["nom"] == "Nouveau"
    assert projet["description"] is None
    assert (projet["type_base"], projet["numero_sequence"]) == ("generic", 0)
    assert await depots.projets.nom_pris("Nouveau") is True


@integration
async def test_participation_et_roles(depots, monde):
    p = monde["projet"]
    assert await depots.projets.est_participant(monde["relecteur"], p) is True
    assert await depots.projets.est_participant(monde["etranger"], p) is False
    assert await depots.projets.est_concepteur(monde["responsable"], p) is True
    assert await depots.projets.est_concepteur(monde["relecteur"], p) is False  # participe, mais n'est que relecteur
    assert await depots.projets.est_concepteur(monde["etranger"], p) is False  # ne participe pas

    await depots.projets.ajouter_participation(monde["etranger"], p, est_concepteur=True, est_relecteur=False)
    assert await depots.projets.est_concepteur(monde["etranger"], p) is True


@integration
async def test_remplacer_apres_import(depots, monde, db_session):
    await depots.projets.remplacer_apres_import(
        monde["projet"],
        annexes={"notes": [1]},
        type_base="postgresql",
        numero_sequence=3,
    )
    ligne = await depots.projets.lire(monde["projet"])
    assert (ligne["annexes"], ligne["type_base"], ligne["numero_sequence"]) == ({"notes": [1]}, "postgresql", 3)


# --- Historique, versions, imports ---------------------------------------------------------------------------------


@integration
async def test_evenement_du_journal(depots, monde, db_session):
    await depots.historique.inscrire_evenement("CONSULTATION", {"a": 1}, monde["responsable"], monde["projet"])
    nb = (
        await db_session.execute(
            text("SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'CONSULTATION'"),
            {"p": monde["projet"]},
        )
    ).scalar_one()
    assert nb == 1


@integration
async def test_versions_creer_lister_lire(depots, monde):
    p, auteur = monde["projet"], monde["responsable"]
    assert await depots.versions.dernier_numero_nomme(p) is None
    assert await depots.versions.nom_pris(p, "V1") is False

    id_version, date = await depots.versions.creer_nommee(
        id_projet=p,
        id_auteur=auteur,
        numero=1,
        nom="V1",
        description="première version",
        numero_sequence=0,
        instantane={"tables": []},
    )

    assert date is not None
    assert await depots.versions.nom_pris(p, "V1") is True
    assert await depots.versions.dernier_numero_nomme(p) == 1
    resume = await depots.versions.lister(p)
    assert [v["id_version"] for v in resume] == [id_version]
    assert "instantane" not in resume[0]  # jamais lu pour la liste (environ 1 Mo par version)
    assert (await depots.versions.lire(p, id_version))["instantane"] == {"tables": []}
    assert (
        await depots.versions.lire(uuid4(), id_version) is None
    )  # chercher la version d'un autre projet : introuvable


@integration
async def test_import_enregistre_le_rapport_sans_le_dump(depots, monde):
    id_import = await depots.imports.enregistrer(
        id_projet=monde["projet"],
        id_auteur=monde["responsable"],
        nom_fichier="dump.sql",
        dialecte="postgresql",
        taille_octets=10,
        nb_elements_crees=2,
        rapport={"non_repris": []},
    )
    assert id_import is not None


# --- Schéma : tables, colonnes, index, relations ------------------------------------------------------------------


@integration
async def test_inserer_puis_lire_le_schema(depots, monde, schema):
    p = monde["projet"]
    assert {t["id_element"] for t in await depots.schema.lire_tables(p)} == {i("t_client"), i("t_commande")}
    assert len(await depots.schema.lire_colonnes(p)) == 4
    assert [x["id_index"] for x in await depots.schema.lire_index(p)] == [i("i_client_pk")]
    assert [x["id_colonne"] for x in await depots.schema.lire_colonnes_index(p)] == [i("c_client_id")]
    assert await depots.schema.compter_tables_actives(p) == 2
    assert [r["id_relation"] for r in await depots.relations.visibles(id_projet=p)] == [i("r_cmd_client")]


@integration
async def test_nom_de_table_sans_tenir_compte_de_la_casse(depots, monde, schema):
    p = monde["projet"]
    assert await depots.schema.nom_table_pris(p, "CLIENT", None) is True  # RG-10
    assert await depots.schema.nom_table_pris(p, "client", "autre_schema") is False
    assert await depots.schema.nom_table_pris(p, "client", None, sauf=i("t_client")) is False  # on la renomme elle-même


@integration
async def test_suppression_logique_d_une_table(depots, monde, schema):
    p = monde["projet"]
    assert await depots.schema.table_active(p, i("t_client")) is True

    await depots.schema.supprimer_logiquement_table(i("t_client"))

    assert await depots.schema.table_active(p, i("t_client")) is False
    assert await depots.schema.compter_tables_actives(p) == 1
    assert await depots.relations.visibles(id_projet=p) == []  # RG-15 : la relation disparaît avec sa table
    ancien = (await depots.schema.elements_existants([i("t_client")]))[i("t_client")]
    assert ancien["date_suppression"] is not None  # P4 : rien n'est effacé


@integration
async def test_table_active_refuse_un_identifiant_que_la_base_rejette(depots, monde):
    assert await depots.schema.table_active(monde["projet"], "a\x00b") is False


@integration
async def test_liens_et_index_d_une_table(depots, monde, schema):
    assert [x["id_index"] for x in await depots.schema.index_de_la_table(i("t_client"))] == [i("i_client_pk")]
    assert (
        await depots.schema.index_de_la_table(i("t_client"), i("c_client_nom")) == []
    )  # aucun index sur cette colonne
    assert [r["id_relation"] for r in await depots.relations.visibles(id_table=i("t_client"))] == [i("r_cmd_client")]
    assert await depots.schema.index_masques(i("t_client")) == set()

    await depots.colonnes.supprimer_logiquement(i("c_client_id"))
    assert await depots.schema.index_masques(i("t_client")) == {i("i_client_pk")}  # RG-15


@integration
async def test_colonnes_lire_modifier_supprimer(depots, monde, schema):
    t = i("t_client")
    assert (await depots.colonnes.colonne_active(t, i("c_client_nom")))["nom"] == "nom"
    assert await depots.colonnes.colonne_active(i("t_commande"), i("c_client_nom")) is None  # autre table
    assert await depots.colonnes.nom_colonne_pris(t, i("c_client_id"), "NOM") is True
    assert await depots.colonnes.element_existe(i("c_client_nom")) is True
    assert await depots.colonnes.prochain_rang(t) == 3

    await depots.colonnes.renommer(i("c_client_nom"), "libelle")
    await depots.colonnes.modifier(i("c_client_nom"), {"unique": True, "comments": "ok"})
    colonne = await depots.colonnes.colonne_active(t, i("c_client_nom"))
    assert (colonne["nom"], colonne["est_unique"], colonne["commentaire"]) == ("libelle", True, "ok")

    await depots.colonnes.definir_cle_primaire(t, [i("c_client_nom")])
    assert (await depots.colonnes.colonne_active(t, i("c_client_id")))["cle_primaire"] is False
    assert (await depots.colonnes.colonne_active(t, i("c_client_nom")))["cle_primaire"] is True

    await depots.colonnes.supprimer_logiquement(i("c_client_nom"))
    assert await depots.colonnes.colonne_active(t, i("c_client_nom")) is None


@integration
async def test_seules_les_proprietes_de_la_liste_fermee_sont_modifiables(depots, monde, schema):
    assert "nom" not in PROPRIETES_MODIFIABLES  # le renommage a sa propre méthode
    with pytest.raises(KeyError):
        await depots.colonnes.modifier(i("c_client_nom"), {"id_table": "x"})  # jamais de nom venu de la requête


@integration
async def test_relations_controles_et_suppression(depots, monde, schema):
    p = monde["projet"]
    assert await depots.relations.existe(i("r_cmd_client")) is True
    assert await depots.relations.nom_pris(p, "FK_COMMANDE_CLIENT") is True
    assert await depots.relations.en_double(i("c_cmd_client"), i("c_client_id")) is True
    assert await depots.relations.en_double(i("c_client_id"), i("c_cmd_client")) is False  # l'autre sens
    assert await depots.relations.tables_actives(p, [i("t_client"), "inconnue"]) == {i("t_client")}
    colonnes = await depots.relations.colonnes_pour_relation(p, [i("c_client_id")])
    assert colonnes[i("c_client_id")]["nom_table"] == "client"
    assert colonnes[i("c_client_id")]["nb_cles"] == 1
    assert (await depots.relations.visible(p, i("r_cmd_client")))["id_table_source"] == i("t_commande")

    await depots.relations.supprimer(i("r_cmd_client"))
    assert await depots.relations.visible(p, i("r_cmd_client")) is None
    assert await depots.relations.existe(i("r_cmd_client")) is False


# --- Fin de requête : transaction_de_requete (app/database.py) -----------------------------------------------------


class _SessionEspion:
    def __init__(self):
        self.appels = []

    async def commit(self):
        self.appels.append("commit")

    async def rollback(self):
        self.appels.append("rollback")


async def test_la_requete_qui_reussit_est_validee_une_seule_fois():
    session = _SessionEspion()

    async with transaction_de_requete(session):
        pass

    assert session.appels == ["commit"]


async def test_la_requete_qui_echoue_est_annulee_sans_validation():
    session = _SessionEspion()

    with pytest.raises(HTTPException):
        async with transaction_de_requete(session):
            raise HTTPException(status_code=422)  # un refus de la route annule tout, comme une erreur technique

    assert session.appels == ["rollback"]
