"""Tests de la disposition des tables (PATCH …/disposition) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import corps_import, en_tete, i

pytestmark = pytest.mark.integration


@pytest.fixture
async def schema(client_db, monde):
    """Projet du test avec les tables « client » (10, 20, #8eb7ff) et « commande » (300, 20, #ffb3ba)."""
    r = await client_db.post(
        f"/api/projets/{monde['projet']}/import", json=corps_import(), headers=en_tete(monde["responsable"])
    )
    assert r.status_code == 201, r.text
    return monde


async def _patch(client, monde, tables, utilisateur="responsable", id_projet=None):
    url = f"/api/projets/{id_projet or monde['projet']}/disposition"
    return await client.patch(url, json={"tables": tables}, headers=en_tete(monde[utilisateur]))


async def _tables(client, monde):
    r = await client.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))
    return {t["id"]: t for t in r.json()["diagramme"]["tables"]}


async def _operations(db, monde):
    requete = text("SELECT * FROM operation WHERE id_projet = :p ORDER BY numero_sequence")
    return (await db.execute(requete, {"p": monde["projet"]})).mappings().all()


async def test_une_operation_pour_plusieurs_tables(client_db, schema, db_session):
    r = await _patch(
        client_db,
        schema,
        [{"id": i("t_client"), "x": 120.456, "y": -40}, {"id": i("t_commande"), "color": "#8EB7FF", "width": 250}],
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "numero_sequence": 2,
        "tables": [
            {"id": i("t_client"), "x": 120.46, "y": -40.0, "width": None, "color": "#8eb7ff"},
            {"id": i("t_commande"), "x": 300.0, "y": 20.0, "width": 250.0, "color": "#8EB7FF"},
        ],
    }
    tables = await _tables(client_db, schema)
    assert (tables[i("t_client")]["x"], tables[i("t_client")]["y"], tables[i("t_client")]["name"]) == (
        120.46,
        -40,
        "client",
    )
    assert tables[i("t_commande")]["width"] == 250 and tables[i("t_commande")]["x"] == 300

    operations = await _operations(db_session, schema)
    assert len(operations) == 2  # l'import, puis le geste
    operation = operations[1]
    assert (operation["cible"], operation["action"], operation["id_entite"]) == ("projet", "modification", None)
    assert operation["donnees_apres"] == {"disposition": r.json()["tables"]}
    assert [(t["x"], t["y"]) for t in operation["donnees_avant"]["disposition"]] == [(10, 20), (300, 20)]


async def test_retirer_la_largeur(client_db, schema):
    await _patch(client_db, schema, [{"id": i("t_client"), "width": 200}])
    r = await _patch(client_db, schema, [{"id": i("t_client"), "width": None}])
    assert r.status_code == 200 and r.json()["tables"][0]["width"] is None


@pytest.mark.parametrize(
    "tables",
    [
        [],
        [{"id": "a"}],
        [{"x": 1}],
        [{"id": "a", "x": None}],
        [{"id": "a", "color": None}],
        [{"id": "a", "color": "red"}],
        [{"id": "a", "color": "#fff"}],
        [{"id": "a", "x": 1000000}],
        [{"id": "a", "x": "abc"}],
        [{"id": "a", "x": 1, "z": 2}],
        [{"id": "a" * 26, "x": 1}],
        [{"id": "a", "x": 1}, {"id": "a", "y": 2}],
        [{"id": f"t{n}", "x": 1} for n in range(501)],
    ],
)
async def test_422_validation(client_db, schema, db_session, tables):
    r = await _patch(client_db, schema, tables)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    assert len(await _operations(db_session, schema)) == 1


@pytest.mark.parametrize("id_inconnu", ["inconnue", "a\x00b"])
async def test_404_rien_n_est_ecrit(client_db, schema, db_session, id_inconnu):
    r = await _patch(client_db, schema, [{"id": i("t_client"), "x": 99}, {"id": id_inconnu, "x": 1}])
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "TABLE_INTROUVABLE" and r.json()["detail"]["ids"] == [id_inconnu]
    assert (await _tables(client_db, schema))[i("t_client")]["x"] == 10
    assert len(await _operations(db_session, schema)) == 1


async def test_404_table_supprimee(client_db, schema):
    h = en_tete(schema["responsable"])
    url = f"/api/projets/{schema['projet']}/tables/{i('t_client')}?confirme_suppression=true"
    assert (await client_db.delete(url, headers=h)).status_code == 200
    assert (await _patch(client_db, schema, [{"id": i("t_client"), "x": 1}])).status_code == 404


async def test_404_table_d_un_autre_projet(client_db, schema):
    h = en_tete(schema["responsable"])
    autre = (await client_db.post("/api/projets", json={"nom": f"Autre {uuid4()}"}, headers=h)).json()["id_projet"]
    r = await _patch(client_db, schema, [{"id": i("t_client"), "x": 1}], id_projet=autre)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "TABLE_INTROUVABLE"


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_403_avant_422(client_db, schema, utilisateur):
    assert (await _patch(client_db, schema, [], utilisateur)).status_code == 403


async def test_401_et_404_projet(client_db, monde):
    assert (await client_db.patch(f"/api/projets/{uuid4()}/disposition", json={})).status_code == 401
    r = await _patch(client_db, monde, [], id_projet=uuid4())
    assert r.status_code == 404 and r.json()["detail"] == "Projet introuvable."
