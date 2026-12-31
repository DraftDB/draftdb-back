"""Tests du script de migration (CU 3.6, DRAFTDB-30) contre la vraie base PostgreSQL."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import EN_TETES_REFUSES, corps_import, en_tete
from tests.generation import base_vide

pytestmark = pytest.mark.integration


async def _donner_statut(db, id_version, statut):
    await db.execute(text("UPDATE version SET statut = :s WHERE id_version = :v"), {"s": statut, "v": id_version})
    await db.commit()


async def _version(client, monde, nom):
    r = await client.post(
        f"/api/projets/{monde['projet']}/versions",
        json={"nom": nom, "description": "Essai"},
        headers=en_tete(monde["responsable"]),
    )
    assert r.status_code == 201, r.text
    return r.json()["id_version"]


@pytest.fixture
async def versions(client_db, monde, db_session):
    """V1, puis V2 approuvée où une colonne est renommée et une table supprimée."""
    en_tetes = en_tete(monde["responsable"])
    r = await client_db.post(f"/api/projets/{monde['projet']}/import", json=corps_import(), headers=en_tetes)
    assert r.status_code == 201, r.text
    monde["v1"] = await _version(client_db, monde, "V1")
    monde["v2"] = await _version(client_db, monde, "V2")

    v2 = await db_session.scalar(text("SELECT instantane FROM version WHERE id_version = :v"), {"v": monde["v2"]})
    v2["tables"][0]["fields"][-1]["name"] = "renommee"
    monde["perdue"] = v2["tables"].pop()["id"]
    v2["relationships"] = [
        r for r in v2["relationships"] if monde["perdue"] not in {r["sourceTableId"], r["targetTableId"]}
    ]
    await db_session.execute(
        text("UPDATE version SET instantane = CAST(:i AS jsonb), statut = 'APPROUVEE' WHERE id_version = :v"),
        {"i": json.dumps(v2), "v": monde["v2"]},
    )
    await db_session.commit()
    return monde


async def _migrer(client, monde, utilisateur="responsable", projet=None, en_tetes=None, **corps):
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/scripts/migration",
        json={
            "dialecte": "postgresql",
            "id_version_depart": monde.get("v1", str(uuid4())),
            "id_version_arrivee": monde.get("v2", str(uuid4())),
            **corps,
        },
        headers=en_tete(monde[utilisateur]) if en_tetes is None else en_tetes,
    )


async def _ecrits(db, monde):
    """Scripts et événements de migration, versions : ce que la route peut écrire."""
    requete = """SELECT (SELECT count(*) FROM script_sql s JOIN version v ON v.id_version = s.id_version_arrivee
        WHERE v.id_projet = :p) AS scripts,
        (SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'EXPORT') AS evenements,
        (SELECT count(*) FROM version WHERE id_projet = :p) AS versions"""
    return tuple((await db.execute(text(requete), {"p": monde["projet"]})).one())


async def test_pertes_a_confirmer(client_db, versions, db_session):
    """EX-04, RG-23 : les pertes sont listées et rien n'est écrit tant qu'elles ne sont pas confirmées."""
    r = await _migrer(client_db, versions)

    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "PERTES_A_CONFIRMER"
    assert [(p["code"], p["id_element"]) for p in detail["pertes"]] == [("TABLE_SUPPRIMEE", versions["perdue"])]
    assert await _ecrits(db_session, versions) == (0, 0, 2)


async def test_migrer(client_db, versions, db_session):
    """RG-21, RG-22, RG-30 : le script est conservé avec ses deux versions et ses pertes, et inscrit au journal."""
    r = await _migrer(client_db, versions, pertes_confirmees=True)

    assert r.status_code == 201, r.text
    corps = r.json()
    ligne = (
        (await db_session.execute(text("SELECT * FROM script_sql WHERE id_script = :s"), {"s": corps["id_script"]}))
        .mappings()
        .one()
    )
    assert (ligne["nature"], ligne["dialecte"], ligne["id_auteur"]) == (
        "MIGRATION",
        "postgresql",
        versions["responsable"],
    )
    assert (str(ligne["id_version_depart"]), str(ligne["id_version_arrivee"])) == (versions["v1"], versions["v2"])
    assert ligne["contenu"] == corps["contenu"]
    assert ligne["pertes_signalees"] == corps["pertes"] != []
    assert "RENAME COLUMN" in corps["contenu"]
    assert "_v1-v2_postgresql_" in corps["nom_fichier"]
    details = await db_session.scalar(
        text("SELECT details FROM evenement_journal WHERE id_projet = :p AND nature = 'EXPORT'"),
        {"p": versions["projet"]},
    )
    assert details == {
        "id_script": corps["id_script"],
        "id_version": versions["v2"],
        "id_version_depart": versions["v1"],
        "dialecte": "postgresql",
        "nom_fichier": corps["nom_fichier"],
    }
    assert await _ecrits(db_session, versions) == (1, 1, 2)


async def test_le_script_s_execute(client_db, versions):
    """Exécuté sur la base créée par l'export de V1, le script passe."""
    base = f"/api/projets/{versions['projet']}/scripts/creation"
    creation = await client_db.post(
        base, json={"dialecte": "postgresql", "id_version": versions["v1"]}, headers=en_tete(versions["responsable"])
    )
    migration = await _migrer(client_db, versions, pertes_confirmees=True)
    with base_vide() as pg:
        pg.execute(creation.json()["contenu"])
        pg.execute(migration.json()["contenu"])


async def test_sans_perte_pas_de_confirmation(client_db, versions, db_session):
    """Dans l'autre sens, rien n'est perdu : le script est produit tout de suite, sans perte enregistrée."""
    await _donner_statut(db_session, versions["v1"], "APPROUVEE")

    r = await _migrer(
        client_db, versions, id_version_depart=versions["v2"], id_version_arrivee=versions["v1"], dialecte="mysql"
    )
    assert r.status_code == 201, r.text
    assert r.json()["pertes"] == []
    requete = text("SELECT pertes_signalees FROM script_sql WHERE id_script = :s")
    assert await db_session.scalar(requete, {"s": r.json()["id_script"]}) == []


@pytest.mark.parametrize("statut", ["BROUILLON", "EN_ATTENTE", "REFUSEE"])
async def test_version_non_approuvee(client_db, versions, db_session, statut):
    """EX-15, RG-21 : seule une version approuvée se migre, même pertes confirmées."""
    await _donner_statut(db_session, versions["v2"], statut)
    r = await _migrer(client_db, versions, pertes_confirmees=True)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "VERSION_NON_APPROUVEE")
    assert await _ecrits(db_session, versions) == (0, 0, 2)


async def test_versions_identiques(client_db, versions):
    r = await _migrer(client_db, versions, id_version_depart=versions["v2"])
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "VERSIONS_IDENTIQUES")


@pytest.mark.parametrize("cote", ["id_version_depart", "id_version_arrivee"])
async def test_version_introuvable(client_db, versions, cote):
    assert (await _migrer(client_db, versions, **{cote: str(uuid4())})).status_code == 404


@pytest.mark.parametrize("cote", ["v1", "v2"])
async def test_schema_incoherent(client_db, versions, db_session, cote):
    """Une version dont le script échouerait est refusée, au départ comme à l'arrivée."""
    double = """UPDATE version SET instantane = jsonb_set(instantane, '{tables,0,fields,1,name}',
        instantane #> '{tables,0,fields,0,name}') WHERE id_version = :v"""
    await db_session.execute(text(double), {"v": versions[cote]})  # deux colonnes du même nom
    await db_session.commit()
    r = await _migrer(client_db, versions, pertes_confirmees=True)
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "SCHEMA_INCOHERENT"), r.text
    assert r.json()["detail"]["erreurs"]
    assert await _ecrits(db_session, versions) == (0, 0, 2)


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_reserve_au_responsable(client_db, versions, utilisateur):
    assert (await _migrer(client_db, versions, utilisateur)).status_code == 403


async def test_projet_introuvable(client_db, versions):
    assert (await _migrer(client_db, versions, projet=uuid4())).status_code == 404


@pytest.mark.parametrize("en_tetes", EN_TETES_REFUSES)
async def test_non_identifie(client_db, versions, en_tetes):
    assert (await _migrer(client_db, versions, en_tetes=en_tetes)).status_code == 401


@pytest.mark.parametrize("corps", [{"dialecte": "oracle"}, {"id_version_depart": None}, {"id_version_arrivee": "x"}])
async def test_corps_invalide(client_db, versions, corps):
    assert (await _migrer(client_db, versions, **corps)).status_code == 422
