"""Tests de l'export du schéma en SQL (CU 3.7, DRAFTDB-31) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import EN_TETES_REFUSES, corps_import, diagramme_exemple, en_tete, i
from tests.generation import base_vide

pytestmark = pytest.mark.integration


async def _importer(client, monde, diagramme=None):
    r = await client.post(
        f"/api/projets/{monde['projet']}/import", json=corps_import(diagramme), headers=en_tete(monde["responsable"])
    )
    assert r.status_code == 201, r.text


@pytest.fixture
async def schema(client_db, monde):
    await _importer(client_db, monde)
    return monde


async def _version(client, monde, nom="V1"):
    r = await client.post(
        f"/api/projets/{monde['projet']}/versions",
        json={"nom": nom, "description": "Essai"},
        headers=en_tete(monde["responsable"]),
    )
    assert r.status_code == 201, r.text
    return r.json()["id_version"]


async def _exporter(client, monde, utilisateur="responsable", projet=None, en_tetes=None, **corps):
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/scripts/creation",
        json={"dialecte": "postgresql", **corps},
        headers=en_tete(monde[utilisateur]) if en_tetes is None else en_tetes,
    )


async def _lignes(db, monde, table):
    requete = {
        "version": "SELECT * FROM version WHERE id_projet = :p",
        "script_sql": "SELECT s.* FROM script_sql s JOIN version v ON v.id_version = s.id_version_arrivee"
        " WHERE v.id_projet = :p",
        "journal": "SELECT * FROM evenement_journal WHERE id_projet = :p AND nature = 'EXPORT'",
        "operation": "SELECT * FROM operation WHERE id_projet = :p",
    }[table]
    return (await db.execute(text(requete), {"p": monde["projet"]})).mappings().all()


async def test_exporter_l_etat_courant(client_db, schema, db_session):
    """RG-22 : une version automatique est d'abord créée ; le script est conservé et inscrit au journal (RG-30)."""
    r = await _exporter(client_db, schema)

    assert r.status_code == 201, r.text
    corps = r.json()
    (version,) = await _lignes(db_session, schema, "version")
    assert (version["nature"], version["numero_sequence"], version["id_auteur"]) == (
        "AUTOMATIQUE",
        1,
        schema["responsable"],
    )
    (script,) = await _lignes(db_session, schema, "script_sql")
    assert corps == {
        "id_script": str(script["id_script"]),
        "nature": "CREATION",
        "dialecte": "postgresql",
        "nom_fichier": script["nom_fichier"],
        "contenu": script["contenu"],
        "date_generation": corps["date_generation"],
        "id_version_depart": None,
        "id_version_arrivee": str(version["id_version"]),
        "pertes": [],
        "avertissements": [],
    }
    assert corps["nom_fichier"].startswith("projet_etat-1_postgresql_") and corps["nom_fichier"].endswith(".sql")
    (evenement,) = await _lignes(db_session, schema, "journal")
    assert evenement["id_utilisateur"] == schema["responsable"]
    assert evenement["details"]["id_script"] == corps["id_script"]
    assert len(await _lignes(db_session, schema, "operation")) == 1  # l'import : l'export n'est pas une opération
    with base_vide() as base:
        base.execute(corps["contenu"])


async def test_meme_etat_meme_version_automatique(client_db, schema, db_session):
    """Deux exports du même état : une seule version automatique, et le même contenu dans deux scripts."""
    premier, second = await _exporter(client_db, schema), await _exporter(client_db, schema)
    assert premier.json()["contenu"] == second.json()["contenu"]
    assert premier.json()["id_version_arrivee"] == second.json()["id_version_arrivee"]
    assert len(await _lignes(db_session, schema, "version")) == 1
    assert len(await _lignes(db_session, schema, "script_sql")) == 2


async def test_exporter_une_version(client_db, schema, db_session):
    """L'instantané de la version, pas l'état courant ; aucune version automatique."""
    id_version = await _version(client_db, schema)
    await client_db.delete(
        f"/api/projets/{schema['projet']}/tables/{i('t_commande')}", headers=en_tete(schema["responsable"])
    )
    r = await _exporter(client_db, schema, id_version=id_version, dialecte="mysql")
    assert r.status_code == 201, r.text
    assert "`commande`" in r.json()["contenu"]
    assert r.json()["id_version_arrivee"] == id_version
    assert r.json()["nom_fichier"].startswith("projet_v1_mysql_")
    assert len(await _lignes(db_session, schema, "version")) == 1


async def test_avertissements(client_db, monde):
    diagramme = diagramme_exemple()
    diagramme["tables"][0]["fields"][1]["type"] = {"id": "inet", "name": "inet"}
    await _importer(client_db, monde, diagramme)
    r = await _exporter(client_db, monde, dialecte="mysql")
    assert [(a["code"], a["id_element"]) for a in r.json()["avertissements"]] == [("TYPE_REMPLACE", i("c_client_nom"))]


async def _refuse(client, db, monde, attendu, code=None, **options):
    r = await _exporter(client, monde, **options)
    assert r.status_code == attendu, r.text
    if code:
        assert r.json()["detail"]["code"] == code
    assert await _lignes(db, monde, "script_sql") == [] == await _lignes(db, monde, "version")
    assert await _lignes(db, monde, "journal") == []
    return r


async def test_schema_vide(client_db, monde, db_session):
    await _refuse(client_db, db_session, monde, 422, "SCHEMA_VIDE")


async def test_schema_incoherent(client_db, monde, db_session):
    """Un schéma dont le script échouerait n'est pas exporté : les erreurs de la vérification (CU 2.5) sont rendues."""
    diagramme = diagramme_exemple()
    diagramme["relationships"][0]["targetFieldId"] = i("c_client_nom")
    await _importer(client_db, monde, diagramme)
    r = await _refuse(client_db, db_session, monde, 422, "SCHEMA_INCOHERENT")
    assert {(e["code"], e["id_element"]) for e in r.json()["detail"]["erreurs"]} == {
        ("TYPE_INCOMPATIBLE", i("r_cmd_client")),
        ("CIBLE_NON_UNIQUE", i("r_cmd_client")),
    }


@pytest.mark.parametrize("en_tetes", EN_TETES_REFUSES)
async def test_non_identifie(client_db, schema, db_session, en_tetes):
    await _refuse(client_db, db_session, schema, 401, en_tetes=en_tetes)


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_reserve_au_responsable(client_db, schema, db_session, utilisateur):
    """RG-21. Le droit est contrôlé avant le corps de la requête."""
    await _refuse(client_db, db_session, schema, 403, utilisateur=utilisateur, dialecte="oracle")


async def test_introuvable(client_db, schema, db_session):
    await _refuse(client_db, db_session, schema, 404, projet=uuid4())
    await _refuse(client_db, db_session, schema, 404, id_version=str(uuid4()))


@pytest.mark.parametrize("corps", [{"dialecte": "oracle"}, {"dialecte": None}, {"id_version": "v1"}])
async def test_corps_invalide(client_db, schema, db_session, corps):
    await _refuse(client_db, db_session, schema, 422, **corps)


async def test_version_d_un_autre_projet(client_db, schema, db_session):
    id_version = await _version(client_db, schema)
    autre = uuid4()
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Autre', :r)"),
        {"p": autre, "r": schema["responsable"]},
    )
    r = await _exporter(client_db, schema, projet=autre, id_version=id_version)
    assert r.status_code == 404


async def test_nom_de_projet_quelconque(client_db, schema, db_session):
    """Le nom du fichier est sûr, et un saut de ligne dans le nom du projet ne sort pas du commentaire d'en-tête."""
    nom = "../É cole\nDROP TABLE x;"
    await db_session.execute(text("UPDATE projet SET nom = :n WHERE id_projet = :p"), {"n": nom, "p": schema["projet"]})
    corps = (await _exporter(client_db, schema)).json()
    assert corps["nom_fichier"].startswith("e-cole-drop-table-x_etat-1_")
    assert corps["contenu"].splitlines()[0] == "-- ../É cole DROP TABLE x;, version automatique, état n° 1"
