"""Tests de l'ajout d'une relation (CU 2.4) : unitaires sans base, puis intégration contre PostgreSQL."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.schemas.avertissements import avertissements_relation
from app.schemas.regles import compatibilite_types
from tests.conftest import en_tete, i

# --------------------------------------------------------------------------------------------------
# Unitaires (sans base) : table de compatibilité de types et avertissements (RG-13, EX-05)
# --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "a, b, attendu",
    [
        ("int", "int", "identique"),
        ("UUID", " uuid ", "identique"),
        ("json", "json", "identique"),
        ("int", "bigint", "compatible"),
        ("integer", "smallint", "compatible"),
        ("serial", "int4", "compatible"),
        ("varchar", "text", "compatible"),
        ("Character Varying", "char", "compatible"),
        ("decimal", "numeric", "compatible"),
        ("timestamp", "timestamptz", "compatible"),
        ("int", "varchar", "incompatible"),
        ("uuid", "varchar", "incompatible"),
        ("int", "decimal", "incompatible"),
        ("uuid", "bigint", "incompatible"),
        ("json", "text", "incompatible"),
        ("mon_type", "int", "incompatible"),
    ],
)
def test_compatibilite_types(a, b, attendu):
    """Table de compatibilité des types (RG-13) : identique, même famille ou incompatible, casse et espaces ignorés, et
    le résultat est le même dans les deux sens.
    """
    assert compatibilite_types(a, b) == attendu
    assert compatibilite_types(b, a) == attendu  # symétrique


def _rel(table_source="t1", table_cible="t2"):
    return SimpleNamespace(id="r1", source_table_id=table_source, target_table_id=table_cible)


def _codes(relation, type_source="int", type_cible="int", en_double=False):
    return [
        a.code
        for a in avertissements_relation(
            relation, type_source, type_cible, nom_source="a.x", nom_cible="b.y", en_double=en_double
        )
    ]


def test_avertissements_aucun():
    """Deux colonnes de même type, entre deux tables différentes, sans doublon : aucun avertissement."""
    assert _codes(_rel()) == []


def test_avertissement_type_incompatible_dit_que_la_cle_etrangere_ne_fonctionnera_pas():
    """int vers varchar : un seul avertissement TYPE_INCOMPATIBLE, rattaché à la relation, qui dit que la clé étrangère
    ne fonctionnera pas.
    """
    (a,) = avertissements_relation(_rel(), "int", "varchar", nom_source="a.x", nom_cible="b.y", en_double=False)
    assert a.code == "TYPE_INCOMPATIBLE" and a.id_element == "r1" and "ne fonctionnera pas" in a.message


def test_avertissement_type_different_mais_compatible():
    """bigint vers int (même famille) : avertissement TYPE_DIFFERENT seulement."""
    assert _codes(_rel(), "bigint", "int") == ["TYPE_DIFFERENT"]


def test_avertissement_en_double_et_reflexive():
    """Relation en double : RELATION_EN_DOUBLE ; table source = table cible : RELATION_REFLEXIVE."""
    assert _codes(_rel(), en_double=True) == ["RELATION_EN_DOUBLE"]
    assert _codes(_rel("t1", "t1")) == ["RELATION_REFLEXIVE"]


def test_avertissements_cumules_dans_l_ordre():
    """Plusieurs cas à la fois : les avertissements se cumulent dans l'ordre type, doublon, réflexive."""
    assert _codes(_rel("t1", "t1"), "int", "uuid", en_double=True) == [
        "TYPE_INCOMPATIBLE",
        "RELATION_EN_DOUBLE",
        "RELATION_REFLEXIVE",
    ]


# --------------------------------------------------------------------------------------------------
# Intégration
# --------------------------------------------------------------------------------------------------

integration = pytest.mark.integration


def _champ(base, nom, type_id, **extra):
    return {"id": i(base), "name": nom, "type": {"id": type_id}, **extra}


def _pk(base, nom="id", type_id="integer"):
    return _champ(base, nom, type_id, primaryKey=True, nullable=False)


def _tables_exemple():
    """client (id PK int, email varchar unique, code int, ref bigint), commande (id PK, client_id int, libelle varchar),
    ligne (PK composite a + b)."""
    return [
        {
            "id": i("t_client"),
            "name": "client",
            "fields": [
                _pk("c_cl_id"),
                _champ("c_cl_email", "email", "varchar", unique=True),
                _champ("c_cl_code", "code", "integer"),
                _champ("c_cl_ref", "ref", "bigint", unique=True),
            ],
        },
        {
            "id": i("t_cmd"),
            "name": "commande",
            "fields": [
                _pk("c_cmd_id"),
                _champ("c_cmd_client", "client_id", "integer"),
                _champ("c_cmd_lib", "libelle", "varchar"),
            ],
        },
        {"id": i("t_ligne"), "name": "ligne", "fields": [_pk("c_li_a", "a"), _pk("c_li_b", "b")]},
    ]


@pytest.fixture
async def schema(client_db, monde):
    for table in _tables_exemple():
        r = await client_db.post(
            f"/api/projets/{monde['projet']}/tables", json=table, headers=en_tete(monde["responsable"])
        )
        assert r.status_code == 201, r.text
    return monde


def _corps(**remplacements) -> dict:
    """Commande.client_id (many) -> client.id (one) : le cas nominal."""
    c = {
        "id": i("r_cmd_client"),
        "name": "fk_commande_client",
        "sourceTableId": i("t_cmd"),
        "sourceFieldId": i("c_cmd_client"),
        "targetTableId": i("t_client"),
        "targetFieldId": i("c_cl_id"),
        "sourceCardinality": "many",
        "targetCardinality": "one",
    }
    c.update(remplacements)
    return c


async def _poster(client, monde, corps, utilisateur="responsable", projet=None):
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/relations", json=corps, headers=en_tete(monde[utilisateur])
    )


async def _un(db, sql, **p):
    return (await db.execute(text(sql), p)).scalar_one()


async def _sequence(db, monde):
    return await _un(db, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=monde["projet"])


async def _nb_operations_relation(db, monde):
    return await _un(
        db, "SELECT count(*) FROM operation WHERE id_projet = :p AND cible = 'relation'", p=monde["projet"]
    )


async def _rien_ecrit(db, monde, sequence_avant, id_relation=None):
    """Aucune relation de ce test, aucune opération « relation », numéro de séquence inchangé (filtre sur nos
    identifiants).
    """
    assert (
        await _un(db, "SELECT count(*) FROM relation WHERE id_relation = :i", i=id_relation or i("r_cmd_client")) == 0
    )
    assert await _nb_operations_relation(db, monde) == 0
    assert await _sequence(db, monde) == sequence_avant


@integration
async def test_ajout_nominal(client_db, schema, db_session):
    """Cas nominal : 201 avec la relation telle qu'envoyée (P1) et aucun avertissement ; la ligne relation, le numéro
    de séquence (+1) et l'opération « ajout » sont bien écrits en base.
    """
    avant = await _sequence(db_session, schema)
    r = await _poster(client_db, schema, _corps())
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["numero_sequence"] == avant + 1 and c["avertissements"] == []
    assert c["relation"] == {**_corps()}  # format ChartDB conservé (P1)

    ligne = (
        (await db_session.execute(text("SELECT * FROM relation WHERE id_relation = :i"), {"i": i("r_cmd_client")}))
        .mappings()
        .one()
    )
    assert (ligne["nom"], ligne["cardinalite_source"], ligne["cardinalite_cible"]) == (
        "fk_commande_client",
        "many",
        "one",
    )
    assert (ligne["id_colonne_source"], ligne["id_colonne_cible"]) == (i("c_cmd_client"), i("c_cl_id"))
    assert await _sequence(db_session, schema) == avant + 1
    op = (
        (
            await db_session.execute(
                text("SELECT * FROM operation WHERE id_projet = :p AND cible = 'relation'"), {"p": schema["projet"]}
            )
        )
        .mappings()
        .one()
    )
    assert (op["numero_sequence"], op["action"], op["id_entite"]) == (avant + 1, "ajout", i("r_cmd_client"))
    assert (
        op["donnees_avant"] is None
        and op["donnees_apres"] == c["relation"]
        and op["id_auteur"] == schema["responsable"]
    )


@integration
async def test_la_relation_apparait_a_l_ouverture_du_projet(client_db, schema):
    """Après l'ajout, la relation figure dans relationships quand on rouvre le projet (GET /projets/{id})."""
    await _poster(client_db, schema, _corps())
    d = (await client_db.get(f"/api/projets/{schema['projet']}", headers=en_tete(schema["responsable"]))).json()
    (rel,) = d["diagramme"]["relationships"]
    assert (
        rel["id"] == i("r_cmd_client")
        and rel["sourceFieldId"] == i("c_cmd_client")
        and rel["targetFieldId"] == i("c_cl_id")
    )


@integration
async def test_deux_ajouts_successifs_donnent_n_plus_1_puis_n_plus_2(client_db, schema, db_session):
    """Deux relations ajoutées l'une après l'autre reçoivent des numéros de séquence consécutifs (RG-16)."""
    avant = await _sequence(db_session, schema)
    a = await _poster(client_db, schema, _corps())
    b = await _poster(
        client_db,
        schema,
        _corps(id=i("r_2"), name="fk_autre", sourceFieldId=i("c_cmd_lib"), targetFieldId=i("c_cl_email")),
    )
    assert (a.json()["numero_sequence"], b.json()["numero_sequence"]) == (avant + 1, avant + 2)


@pytest.mark.parametrize("en_tetes", [{}, {"X-User-Id": "pas-un-uuid"}, {"X-User-Id": str(uuid4())}])
@integration
async def test_401(client_db, monde, en_tetes):
    """Sans en-tête X-User-Id, avec un UUID invalide ou avec un utilisateur inconnu : 401."""
    assert (
        await client_db.post(f"/api/projets/{monde['projet']}/relations", json=_corps(), headers=en_tetes)
    ).status_code == 401


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])  # participant non concepteur, non participant
@integration
async def test_403_et_rien_ecrit(client_db, schema, db_session, utilisateur):
    """Un relecteur (participant non concepteur) ou un étranger au projet reçoit 403, et rien n'est écrit."""
    avant = await _sequence(db_session, schema)
    assert (await _poster(client_db, schema, _corps(), utilisateur=utilisateur)).status_code == 403
    await _rien_ecrit(db_session, schema, avant)


@integration
async def test_404_projet_inconnu(client_db, monde):
    """Projet inexistant : 404."""
    assert (await _poster(client_db, monde, _corps(), projet=uuid4())).status_code == 404


@integration
async def test_ordre_403_avant_422(client_db, schema):
    """Un corps invalide envoyé par un non-concepteur donne 403, pas 422 : les droits passent avant la validation du
    corps.
    """
    invalide = {"id": "x"}
    assert (await _poster(client_db, schema, invalide, utilisateur="relecteur")).status_code == 403
    assert (await _poster(client_db, schema, invalide, utilisateur="etranger")).status_code == 403
    assert (await _poster(client_db, schema, invalide)).status_code == 422


def _sans(cle):
    c = _corps()
    del c[cle]
    return c


@pytest.mark.parametrize(
    "corps",
    [
        pytest.param(_sans("name"), id="name absent"),
        pytest.param(_sans("sourceTableId"), id="table source absente"),
        pytest.param(_corps(sourceCardinality="beaucoup"), id="cardinalité source invalide"),
        pytest.param(_corps(targetCardinality="zero"), id="cardinalité cible invalide"),
        pytest.param(_corps(id="x" * 26), id="identifiant de plus de 25 caractères"),
        pytest.param(_corps(sourceFieldId="y" * 26), id="identifiant de colonne de plus de 25 caractères"),
    ],
)
@integration
async def test_422_forme_et_rien_ecrit(client_db, schema, db_session, corps):
    """Corps mal formé (champ absent dont name, cardinalité invalide, identifiant trop long) : 422 Pydantic (detail en
    liste), rien n'est écrit.
    """
    avant = await _sequence(db_session, schema)
    r = await _poster(client_db, schema, corps)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    await _rien_ecrit(db_session, schema, avant)


@pytest.mark.parametrize(
    "remplacements, extrait",
    [
        pytest.param(
            lambda: {"sourceTableId": "inconnue_t"}, "Table source introuvable", id="table source introuvable"
        ),
        pytest.param(lambda: {"targetTableId": "inconnue_t"}, "Table cible introuvable", id="table cible introuvable"),
        pytest.param(
            lambda: {"sourceFieldId": "inconnue_c"}, "Colonne source introuvable", id="colonne source introuvable"
        ),
        pytest.param(
            lambda: {"targetFieldId": "inconnue_c"}, "Colonne cible introuvable", id="colonne cible introuvable"
        ),
        pytest.param(
            lambda: {"sourceFieldId": i("c_cl_code")}, "n'appartient pas à la table", id="colonne source hors table"
        ),
        pytest.param(
            lambda: {"targetFieldId": i("c_cmd_id")}, "n'appartient pas à la table", id="colonne cible hors table"
        ),
        pytest.param(
            lambda: {"targetFieldId": i("c_cl_code"), "targetTableId": i("t_client")},
            "ni clé primaire ni unique",
            id="cible ni PK ni unique",
        ),
        pytest.param(
            lambda: {"targetTableId": i("t_ligne"), "targetFieldId": i("c_li_a")},
            "clé primaire composite",
            id="cible d'une PK composite",
        ),
        pytest.param(lambda: {"id": "x\x00y"}, "caractère NUL", id="caractère NUL"),
    ],
)
@integration
async def test_422_metier_et_rien_ecrit(client_db, schema, db_session, remplacements, extrait):
    """Règles lues en base (table ou colonne introuvable, colonne hors table, cible non unique, clé primaire composite,
    caractère NUL) : 422 avec un message texte précis, rien n'est écrit.
    """
    avant = await _sequence(db_session, schema)
    corps = _corps(**remplacements())
    r = await _poster(client_db, schema, corps)
    assert r.status_code == 422, r.text
    assert isinstance(r.json()["detail"], str) and extrait in r.json()["detail"]
    await _rien_ecrit(
        db_session, schema, avant
    )  # l'identifiant du corps est i("r_cmd_client"), sauf pour le cas NUL (jamais écrit)


@integration
async def test_422_source_egale_cible_rg13(client_db, schema, db_session):
    """Une relation d'une colonne vers elle-même est refusée (RG-13), rien n'est écrit."""
    avant = await _sequence(db_session, schema)
    r = await _poster(client_db, schema, _corps(sourceTableId=i("t_client"), sourceFieldId=i("c_cl_id")))
    assert r.status_code == 422 and "relie une colonne à elle-même" in r.json()["detail"]
    await _rien_ecrit(db_session, schema, avant)


@integration
async def test_422_element_supprime_rg15(client_db, schema, db_session):
    """La table cible a été supprimée (CU 2.3) : la relation est refusée car l'élément n'est plus actif (RG-15)."""
    await client_db.delete(
        f"/api/projets/{schema['projet']}/tables/{i('t_client')}?confirme_suppression=true",
        headers=en_tete(schema["responsable"]),
    )
    avant = await _sequence(db_session, schema)
    r = await _poster(client_db, schema, _corps())
    assert r.status_code == 422 and "supprimée" in r.json()["detail"]
    await _rien_ecrit(db_session, schema, avant)


@integration
async def test_422_identifiant_deja_utilise_p3(client_db, schema, db_session):
    """Un identifiant de relation déjà utilisé est refusé (P3), même avec un autre nom ; le numéro de séquence ne bouge
    pas.
    """
    assert (await _poster(client_db, schema, _corps())).status_code == 201
    avant = await _sequence(db_session, schema)
    r = await _poster(client_db, schema, _corps(name="fk_autre_nom"))
    assert r.status_code == 422 and "P3" in r.json()["detail"]
    assert await _sequence(db_session, schema) == avant
    assert await _un(db_session, "SELECT count(*) FROM relation WHERE nom = 'fk_autre_nom'") == 0


@pytest.mark.parametrize("nom_pris, nom_nouveau", [("fk_pris", "fk_pris"), ("FK_Pris", "fk_pris")])
@integration
async def test_422_nom_deja_utilise_sans_tenir_compte_de_la_casse(client_db, schema, db_session, nom_pris, nom_nouveau):
    """Un nom de relation déjà pris dans le projet est refusé, y compris avec une autre casse (RG-10)."""
    assert (await _poster(client_db, schema, _corps(id=i("r_pris"), name=nom_pris))).status_code == 201
    avant = await _sequence(db_session, schema)
    r = await _poster(
        client_db, schema, _corps(name=nom_nouveau, sourceFieldId=i("c_cmd_lib"), targetFieldId=i("c_cl_email"))
    )
    assert r.status_code == 422 and "RG-10" in r.json()["detail"]
    assert await _sequence(db_session, schema) == avant
    assert await _un(db_session, "SELECT count(*) FROM relation WHERE id_relation = :i", i=i("r_cmd_client")) == 0


@integration
async def test_nom_reserve_par_une_relation_masquee(client_db, schema, db_session):
    """Choix à valider : une relation masquée par la suppression de sa table réserve son nom (elle peut réapparaître)."""
    assert (await _poster(client_db, schema, _corps(name="fk_masquee"))).status_code == 201
    await client_db.delete(
        f"/api/projets/{schema['projet']}/tables/{i('t_cmd')}?confirme_suppression=true",
        headers=en_tete(schema["responsable"]),
    )
    r = await _poster(
        client_db,
        schema,
        _corps(
            id=i("r_n"),
            name="fk_masquee",
            sourceTableId=i("t_ligne"),
            sourceFieldId=i("c_li_b"),
            targetTableId=i("t_client"),
            targetFieldId=i("c_cl_id"),
        ),
    )
    assert r.status_code == 422 and "RG-10" in r.json()["detail"]


@integration
async def test_cible_unique_hors_cle_primaire_acceptee(client_db, schema):
    """Une cible unique qui n'est pas clé primaire est acceptée (RG-13)."""
    r = await _poster(client_db, schema, _corps(sourceFieldId=i("c_cmd_lib"), targetFieldId=i("c_cl_email")))
    assert r.status_code == 201 and r.json()["avertissements"] == []  # varchar -> varchar


@integration
async def test_cible_cle_primaire_simple_acceptee(client_db, schema):
    """Une cible clé primaire simple (une seule colonne) est acceptée (RG-13)."""
    assert (await _poster(client_db, schema, _corps())).status_code == 201


@integration
async def test_many_to_many_part_telle_quelle(client_db, schema, db_session):
    """Une relation many → many est enregistrée telle quelle, sans inversion."""
    r = await _poster(client_db, schema, _corps(sourceCardinality="many", targetCardinality="many"))
    assert r.status_code == 201
    ligne = (
        await db_session.execute(
            text("SELECT cardinalite_source, cardinalite_cible FROM relation WHERE id_relation = :i"),
            {"i": i("r_cmd_client")},
        )
    ).one()
    assert tuple(ligne) == ("many", "many")


async def _code_et_enregistree(client_db, schema, db_session, corps):
    r = await _poster(client_db, schema, corps)
    assert r.status_code == 201, r.text
    assert (
        await _un(db_session, "SELECT count(*) FROM relation WHERE id_relation = :i", i=corps["id"]) == 1
    )  # enregistrée
    return [a["code"] for a in r.json()["avertissements"]], r.json()["avertissements"]


@integration
async def test_avertissement_type_incompatible(client_db, schema, db_session):
    """varchar vers integer : 201 avec TYPE_INCOMPATIBLE, et la relation est bien enregistrée."""
    corps = _corps(sourceFieldId=i("c_cmd_lib"), targetFieldId=i("c_cl_id"))  # varchar -> integer
    codes, avertissements = await _code_et_enregistree(client_db, schema, db_session, corps)
    assert codes == ["TYPE_INCOMPATIBLE"] and "ne fonctionnera pas" in avertissements[0]["message"]
    assert avertissements[0]["id_element"] == corps["id"]


@integration
async def test_avertissement_type_different_mais_compatible_enregistree(client_db, schema, db_session):
    """integer vers bigint unique : 201 avec TYPE_DIFFERENT (le message cite commande.client_id), et la relation est
    bien enregistrée.
    """
    corps = _corps(targetFieldId=i("c_cl_ref"))  # commande.client_id (integer) -> client.ref (bigint, unique)
    codes, avertissements = await _code_et_enregistree(client_db, schema, db_session, corps)
    assert codes == ["TYPE_DIFFERENT"] and "commande.client_id" in avertissements[0]["message"]


@integration
async def test_avertissement_relation_en_double(client_db, schema, db_session):
    """Deuxième relation entre les deux mêmes colonnes : 201 avec RELATION_EN_DOUBLE, et la relation est bien
    enregistrée.
    """
    assert (await _poster(client_db, schema, _corps())).status_code == 201
    codes, _ = await _code_et_enregistree(client_db, schema, db_session, _corps(id=i("r_double"), name="fk_double"))
    assert codes == ["RELATION_EN_DOUBLE"]


@integration
async def test_avertissement_relation_reflexive(client_db, schema, db_session):
    """Relation d'une table vers elle-même (hiérarchie) : 201 avec RELATION_REFLEXIVE, et la relation est bien
    enregistrée.
    """
    corps = _corps(
        sourceTableId=i("t_client"),
        sourceFieldId=i("c_cl_code"),
        targetTableId=i("t_client"),
        targetFieldId=i("c_cl_id"),
    )  # integer -> integer, même table
    codes, _ = await _code_et_enregistree(client_db, schema, db_session, corps)
    assert codes == ["RELATION_REFLEXIVE"]


@integration
async def test_atomicite_si_l_operation_echoue(client_db, schema, db_session, monkeypatch):
    """La relation est écrite AVANT l'opération : si l'opération échoue, la relation est annulée aussi."""
    from sqlalchemy.exc import DataError

    from app.repositories import historique

    def casse(*a, **k):
        raise DataError("INSERT", {}, Exception("boom"))

    monkeypatch.setattr(historique, "insert", casse)  # écriture de l'opération (RG-16)
    assert (await _poster(client_db, schema, _corps())).status_code == 422
    assert await _un(db_session, "SELECT count(*) FROM relation WHERE id_relation = :i", i=i("r_cmd_client")) == 0
    assert await _nb_operations_relation(db_session, schema) == 0


@integration
async def test_swagger_expose_la_route(client_db):
    """La route POST …/relations figure dans le contrat OpenAPI (Swagger)."""
    assert "post" in (await client_db.get("/api/openapi.json")).json()["paths"]["/api/projets/{id_projet}/relations"]
