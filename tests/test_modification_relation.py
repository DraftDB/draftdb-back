"""Tests de la modification d'une relation (suite du CU 2.4, DRAFTDB-84) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import EN_TETES_REFUSES, corps_import, en_tete, i

pytestmark = pytest.mark.integration

MOTIF_404 = "Relation introuvable dans ce projet."


def _colonne(base, nom, type_id="integer", **extra):
    return {"id": i(base), "name": nom, "type": {"id": type_id, "name": type_id}, **extra}


def _table(base, nom, *colonnes):
    cle = _colonne(f"c_{base}", "id", primaryKey=True, nullable=False)
    return {"id": i(f"t_{base}"), "name": nom, "x": 0, "y": 0, "fields": [cle, *colonnes], "indexes": []}


def _relation(**remplacements) -> dict:
    """commande.client_id (many) -> client.id (one) : la clé étrangère est en source, le sens du serveur."""
    return {
        "id": i("r_1"),
        "name": "fk_commande_client",
        "sourceTableId": i("t_cmd"),
        "targetTableId": i("t_cl"),
        "sourceFieldId": i("c_cmd_client"),
        "targetFieldId": i("c_cl"),
        "sourceCardinality": "many",
        "targetCardinality": "one",
        **remplacements,
    }


def _a_l_envers(relation: dict) -> dict:
    """La même relation, décrite depuis l'autre côté : c'est ainsi que l'import de l'éditeur l'enregistre."""
    return {
        **relation,
        **{f"source{champ}": relation[f"target{champ}"] for champ in ("TableId", "FieldId", "Cardinality")},
        **{f"target{champ}": relation[f"source{champ}"] for champ in ("TableId", "FieldId", "Cardinality")},
    }


async def _importer(client, monde, *relations):
    """client (id, code), commande (id, client_id, ref varchar) et ces relations, par l'import (sans contrôle RG-13)."""
    diagramme = {
        "id": "d1",
        "name": "D1",
        "databaseType": "postgresql",
        "tables": [
            _table("cl", "client", _colonne("c_cl_code", "code")),
            _table("cmd", "commande", _colonne("c_cmd_client", "client_id"), _colonne("c_cmd_ref", "ref", "varchar")),
        ],
        "relationships": list(relations),
    }
    r = await client.post(
        f"/api/projets/{monde['projet']}/import", json=corps_import(diagramme), headers=en_tete(monde["responsable"])
    )
    assert r.status_code == 201, r.text


@pytest.fixture
async def schema(client_db, monde):
    await _importer(client_db, monde, _relation())
    return monde


async def _modifier(client, monde, corps, id_relation=None, *, utilisateur="responsable", projet=None, en_tetes=None):
    return await client.put(
        f"/api/projets/{projet or monde['projet']}/relations/{id_relation or i('r_1')}",
        json=corps,
        headers=en_tete(monde[utilisateur]) if en_tetes is None else en_tetes,
    )


async def _relations(client, monde):
    r = await client.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))
    champs = _relation().keys()
    return [{c: relation[c] for c in champs} for relation in r.json()["diagramme"]["relationships"]]


async def _sequence(db, monde):
    requete = text("SELECT numero_sequence FROM projet WHERE id_projet = :p")
    return (await db.execute(requete, {"p": monde["projet"]})).scalar_one()


async def _operations(db, monde):
    requete = text("SELECT * FROM operation WHERE id_projet = :p AND cible = 'relation' ORDER BY numero_sequence")
    return (await db.execute(requete, {"p": monde["projet"]})).mappings().all()


async def _rien_ecrit(client, db, monde, *relations):
    assert await _relations(client, monde) == list(relations or [_relation()])
    assert await _operations(db, monde) == []
    assert await _sequence(db, monde) == 1  # l'import


def _codes(reponse):
    assert reponse.status_code == 200, reponse.text
    return [a["code"] for a in reponse.json()["avertissements"]]


async def test_renommer(client_db, schema, db_session):
    """200 avec la relation enregistrée ; une opération garde l'état avant et après (RG-16)."""
    apres = _relation(name="fk_nouveau")
    r = await _modifier(client_db, schema, apres)
    assert r.status_code == 200, r.text
    assert r.json() == {"relation": apres, "numero_sequence": 2, "avertissements": []}
    assert await _relations(client_db, schema) == [apres]
    assert await _sequence(db_session, schema) == 2
    (op,) = await _operations(db_session, schema)
    assert (op["action"], op["id_entite"], op["numero_sequence"], op["id_auteur"]) == (
        "modification",
        i("r_1"),
        2,
        schema["responsable"],
    )
    assert (op["donnees_avant"], op["donnees_apres"]) == (_relation(), apres)


async def test_changer_les_cardinalites(client_db, schema):
    apres = _relation(sourceCardinality="one")
    assert _codes(await _modifier(client_db, schema, apres)) == []
    assert await _relations(client_db, schema) == [apres]


async def test_plusieurs_a_plusieurs_retire_la_cle_etrangere_puis_la_remet(client_db, schema):
    """many → many n'a pas de clé étrangère : l'éditeur prévient quand elle disparaît, puis quand elle revient."""
    plusieurs = _relation(targetCardinality="many")
    assert _codes(await _modifier(client_db, schema, plusieurs)) == ["CLE_ETRANGERE_RETIREE"]
    assert _codes(await _modifier(client_db, schema, {**plusieurs, "name": "autre"})) == []
    assert _codes(await _modifier(client_db, schema, _relation())) == ["CLE_ETRANGERE_AJOUTEE"]


async def test_relation_importee_dans_l_autre_sens(client_db, monde, db_session):
    """L'import de l'éditeur enregistre client (one) → commande (many). L'éditeur envoie ensuite la clé étrangère en
    source : c'est la même relation, pas un changement de tables. Elle est enregistrée dans le sens du serveur.
    """
    importee = _a_l_envers(_relation())
    await _importer(client_db, monde, importee)
    apres = _relation(name="fk_nouveau")
    assert _codes(await _modifier(client_db, monde, apres)) == []
    assert await _relations(client_db, monde) == [apres]
    (op,) = await _operations(db_session, monde)
    assert (op["donnees_avant"], op["donnees_apres"]) == (importee, apres)


async def test_corps_dans_l_autre_sens(client_db, schema):
    """La même relation envoyée depuis l'autre côté (one → many) est acceptée et remise dans le sens du serveur."""
    apres = _relation(name="fk_nouveau")
    r = await _modifier(client_db, schema, _a_l_envers(apres))
    assert r.status_code == 200, r.text
    assert r.json()["relation"] == apres


@pytest.mark.parametrize(
    "remplacements",
    [
        {"sourceFieldId": i("c_cmd")},
        {"targetFieldId": i("c_cl_code")},
        {"sourceTableId": i("t_cl"), "sourceFieldId": i("c_cl_code")},
        {"targetTableId": "inconnue"},
    ],
)
async def test_422_changer_de_colonne(client_db, schema, db_session, remplacements):
    """Relier d'autres colonnes, c'est une autre relation : supprimer puis créer."""
    r = await _modifier(client_db, schema, _relation(**remplacements))
    assert r.status_code == 422 and "ne peuvent pas changer" in r.json()["detail"]
    await _rien_ecrit(client_db, db_session, schema)


async def test_422_changer_la_cle_etrangere_de_cote(client_db, schema, db_session):
    """client (many) → commande (one) : la clé étrangère passerait dans l'autre table."""
    inverse = {**_a_l_envers(_relation()), "sourceCardinality": "many", "targetCardinality": "one"}
    r = await _modifier(client_db, schema, inverse)
    assert r.status_code == 422 and "ne peuvent pas changer" in r.json()["detail"]
    await _rien_ecrit(client_db, db_session, schema)


async def test_422_identifiant_du_corps_different(client_db, schema, db_session):
    r = await _modifier(client_db, schema, _relation(id=i("r_2")))
    assert r.status_code == 422 and "identifiant" in r.json()["detail"].lower()
    await _rien_ecrit(client_db, db_session, schema)


async def test_nom_deja_pris_422_mais_changer_la_casse_du_sien_est_permis(client_db, monde, db_session):
    """RG-10 : le nom est unique dans le projet, casse ignorée ; la relation modifiée ne se gêne pas elle-même."""
    autre = _relation(id=i("r_2"), name="fk_autre", sourceFieldId=i("c_cmd_ref"))
    await _importer(client_db, monde, _relation(), autre)
    r = await _modifier(client_db, monde, _relation(name="FK_Autre"))
    assert r.status_code == 422 and "RG-10" in r.json()["detail"]
    await _rien_ecrit(client_db, db_session, monde, *sorted([_relation(), autre], key=lambda x: x["id"]))
    assert (await _modifier(client_db, monde, _relation(name="FK_Commande_Client"))).status_code == 200


async def test_cible_non_unique_un_changement_de_cardinalite_est_refuse(client_db, monde, db_session):
    """RG-13 : l'import ne contrôle pas la cible. Une telle relation peut être renommée ou passer à many → many (pas de
    clé étrangère), mais pas recevoir une autre cardinalité avec clé étrangère.
    """
    importee = _relation(targetFieldId=i("c_cl_code"))
    await _importer(client_db, monde, importee)
    r = await _modifier(client_db, monde, {**importee, "sourceCardinality": "one"})
    assert r.status_code == 422 and "RG-13" in r.json()["detail"]
    await _rien_ecrit(client_db, db_session, monde, importee)
    assert _codes(await _modifier(client_db, monde, {**importee, "name": "autre"})) == []
    plusieurs = {**importee, "targetCardinality": "many"}
    assert _codes(await _modifier(client_db, monde, plusieurs)) == ["CLE_ETRANGERE_RETIREE"]
    r = await _modifier(client_db, monde, importee)
    assert r.status_code == 422 and "RG-13" in r.json()["detail"]


async def test_avertissements_de_l_ajout_conserves(client_db, monde):
    """EX-05 : types incompatibles et relation en double préviennent aussi à la modification, sans bloquer."""
    ref = _relation(sourceFieldId=i("c_cmd_ref"))
    await _importer(client_db, monde, ref, {**ref, "id": i("r_2"), "name": "fk_double"})
    r = await _modifier(client_db, monde, {**ref, "name": "autre"})
    assert _codes(r) == ["TYPE_INCOMPATIBLE", "RELATION_EN_DOUBLE"]


async def test_404_relation_inconnue_ou_masquee(client_db, schema, db_session):
    """Inconnue, ou masquée par la suppression de sa table (RG-15) : 404 avec le motif que le front reconnaît."""
    r = await _modifier(client_db, schema, _relation(id="inconnue"), "inconnue")
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    await _rien_ecrit(client_db, db_session, schema)
    url = f"/api/projets/{schema['projet']}/tables/{i('t_cl')}?confirme_suppression=true"
    assert (await client_db.delete(url, headers=en_tete(schema["responsable"]))).status_code == 200
    r = await _modifier(client_db, schema, _relation(name="x"))
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}


async def test_404_relation_d_un_autre_projet(client_db, schema, db_session):
    autre = uuid4()
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Autre', :r)"),
        {"p": autre, "r": schema["responsable"]},
    )
    await db_session.execute(
        text("""INSERT INTO participation (id_utilisateur, id_projet, est_concepteur, est_relecteur)
                VALUES (:u, :p, true, false)"""),
        {"u": schema["responsable"], "p": autre},
    )
    await db_session.flush()
    r = await _modifier(client_db, schema, _relation(name="x"), projet=autre)
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    await _rien_ecrit(client_db, db_session, schema)


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_403_avant_404_et_422(client_db, schema, db_session, utilisateur):
    for corps, id_relation in ((_relation(name="x"), None), (_relation(), "inconnue"), ({}, None)):
        r = await _modifier(client_db, schema, corps, id_relation, utilisateur=utilisateur)
        assert r.status_code == 403
    await _rien_ecrit(client_db, db_session, schema)


@pytest.mark.parametrize("en_tetes", EN_TETES_REFUSES)
async def test_401(client_db, schema, db_session, en_tetes):
    assert (await _modifier(client_db, schema, _relation(name="x"), en_tetes=en_tetes)).status_code == 401
    await _rien_ecrit(client_db, db_session, schema)


@pytest.mark.parametrize("corps", [{}, _relation(name=""), _relation(sourceCardinality="plusieurs")])
async def test_422_corps_mal_forme(client_db, schema, corps):
    r = await _modifier(client_db, schema, corps)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)


async def test_422_valeur_refusee_par_la_base(client_db, schema):
    """Un caractère NUL est refusé par PostgreSQL : 422, jamais 500."""
    assert (await _modifier(client_db, schema, _relation(name="a\x00b"))).status_code == 422


async def test_swagger_expose_la_route(client_db):
    chemins = (await client_db.get("/api/openapi.json")).json()["paths"]
    assert "put" in chemins["/api/projets/{id_projet}/relations/{id_relation}"]


@pytest.mark.parametrize("importee", [False, True])
async def test_relation_inchangee(client_db, monde, db_session, importee):
    """Mêmes valeurs qu'avant : 200, rien n'est écrit et le numéro de séquence n'avance pas (dossier V1.6, § 4.14.7)."""
    enregistree = _a_l_envers(_relation()) if importee else _relation()
    await _importer(client_db, monde, enregistree)
    r = await _modifier(client_db, monde, _relation())
    assert _codes(r) == []
    assert (r.json()["relation"], r.json()["numero_sequence"]) == (_relation(), 1)
    await _rien_ecrit(client_db, db_session, monde, enregistree)
