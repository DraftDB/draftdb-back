"""Tests de la vérification de cohérence du schéma (CU 2.5, DRAFTDB-18) : règles sans base, puis route."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.services.coherence import verifier_schema
from tests.conftest import EN_TETES_REFUSES, corps_import, en_tete, i

# --------------------------------------------------------------------------------------------------
# Règles (sans base)
# --------------------------------------------------------------------------------------------------


def _colonne(id_, nom, type_="integer", **extra):
    return {"id": id_, "name": nom, "type": {"id": type_, "name": type_}, "primaryKey": False, "unique": False, **extra}


def _cle(id_, nom="id", type_="integer"):
    return _colonne(id_, nom, type_, primaryKey=True)


def _table(id_, nom, *colonnes, **extra):
    return {"id": id_, "name": nom, "isView": False, "fields": list(colonnes), **extra}


def _relation(id_, source, cible, nom=None, cardinalites=("many", "one")):
    """`source` et `cible` : (table, colonne)."""
    return {
        "id": id_,
        "name": nom or f"fk_{id_}",
        "sourceTableId": source[0],
        "sourceFieldId": source[1],
        "targetTableId": cible[0],
        "targetFieldId": cible[1],
        "sourceCardinality": cardinalites[0],
        "targetCardinality": cardinalites[1],
    }


def _verifier(tables, relations=()):
    """(erreurs, avertissements), chacun en couples (code, élément)."""
    rapport = verifier_schema({"tables": list(tables), "relationships": list(relations)})
    return tuple([(a.code, a.id_element) for a in liste] for liste in (rapport.erreurs, rapport.avertissements))


CLIENT = _table("cl", "facture_client", _cle("cl_id"), _colonne("cl_nom", "nom", "varchar"))
ACHAT = _table("ac", "achat", _cle("ac_id"), _colonne("ac_cl", "acheteur"))
FK = _relation("r1", ("ac", "ac_cl"), ("cl", "cl_id"))


def test_aucun_probleme():
    assert _verifier([CLIENT, ACHAT], [FK]) == ([], [])


def test_schema_vide():
    assert _verifier([]) == ([], [])


def test_noms_en_double_sans_tenir_compte_de_la_casse():
    """RG-10 : tables d'un même schéma SQL, colonnes d'une même table, relations du projet."""
    tables = [
        _table("t1", "achat", _cle("a")),
        _table("t2", "Achat", _cle("b")),
        _table("t3", "achat", _cle("c"), schema="archive"),
        _table("t4", "produit", _cle("d"), _colonne("e", "nom"), _colonne("f", "NOM")),
    ]
    assert _verifier(tables)[0] == [("NOM_EN_DOUBLE", "t2"), ("NOM_EN_DOUBLE", "f")]
    relations = [FK, {**_relation("r2", ("ac", "ac_id"), ("cl", "cl_id")), "name": "FK_R1"}]
    assert _verifier([CLIENT, ACHAT], relations)[0] == [("NOM_EN_DOUBLE", "r2")]


def test_table_sans_cle_primaire_sauf_une_vue():
    """RG-12 : un avertissement. Une vue ne peut pas avoir de clé primaire : elle n'est pas signalée."""
    tables = [_table("t1", "journal", _colonne("a", "texte")), _table("v1", "resume", _colonne("b", "ca"), isView=True)]
    assert _verifier(tables) == ([], [("TABLE_SANS_CLE_PRIMAIRE", "t1")])


def test_mots_reserves_et_noms_a_proteger():
    tables = [_table("t1", "order", _cle("a"), _colonne("b", "prénom"))]
    assert _verifier(tables) == ([], [("NOM_RESERVE", "t1"), ("NOM_A_PROTEGER", "b")])


@pytest.mark.parametrize(
    "type_, erreurs, avertissements",
    [("uuid", ["TYPE_INCOMPATIBLE"], []), ("bigint", [], ["TYPE_DIFFERENT"]), ("integer", [], [])],
)
def test_types_d_une_cle_etrangere(type_, erreurs, avertissements):
    """RG-13 : incompatibles, le script SQL échouera (erreur) ; de la même famille, un avertissement."""
    achat = _table("ac", "achat", _cle("ac_id"), _colonne("ac_cl", "acheteur", type_))
    assert _verifier([CLIENT, achat], [FK]) == ([(c, "r1") for c in erreurs], [(c, "r1") for c in avertissements])


def test_cible_ni_cle_primaire_simple_ni_unique():
    """RG-13 : l'import ne contrôle pas la cible, c'est ici qu'elle l'est."""
    composite = _table("co", "ligne", _cle("co_a", "a"), _cle("co_b", "b"), _colonne("co_u", "u", unique=True))
    relations = [
        _relation("r1", ("ac", "ac_cl"), ("co", "co_a")),
        _relation("r2", ("ac", "ac_cl"), ("cl", "cl_nom")),
        _relation("r3", ("ac", "ac_cl"), ("co", "co_u")),
    ]
    client = _table("cl", "facture_client", _cle("cl_id"), _colonne("cl_nom", "nom"))
    assert _verifier([client, ACHAT, composite], relations)[0] == [("CIBLE_NON_UNIQUE", "r1"), ("CIBLE_NON_UNIQUE", "r2")]


def test_relation_importee_dans_l_autre_sens():
    """one → many : la clé étrangère est du côté de la cible, c'est donc la source qui doit être unique."""
    assert _verifier([CLIENT, ACHAT], [_relation("r1", ("cl", "cl_id"), ("ac", "ac_cl"), None, ("one", "many"))]) == (
        [],
        [],
    )


def test_plusieurs_a_plusieurs_n_a_pas_de_cle_etrangere():
    """Ni les types ni la cible ne comptent."""
    relation = _relation("r1", ("ac", "ac_cl"), ("cl", "cl_nom"), None, ("many", "many"))
    assert _verifier([CLIENT, ACHAT], [relation]) == ([], [])


def test_relation_en_double_mais_pas_reflexive():
    """Deux relations entre les mêmes colonnes : avertissement. Une hiérarchie est un choix normal : rien."""
    achat = _table("ac", "achat", _cle("ac_id"), _colonne("ac_cl", "acheteur"), _colonne("ac_p", "precedent"))
    inverse = _relation("r2", ("cl", "cl_id"), ("ac", "ac_cl"), None, ("one", "many"))
    hierarchie = _relation("r3", ("ac", "ac_p"), ("ac", "ac_id"))
    assert _verifier([CLIENT, achat], [FK, inverse, hierarchie]) == ([], [("RELATION_EN_DOUBLE", "r2")])


@pytest.mark.parametrize(
    "table, cle, colonne",
    [
        ("clients", "id", "client_id"),
        ("client", "id", "client_id"),
        ("Clients", "id", "ID_Client"),
        ("clients", "id_client", "id_client"),
        ("clients", "code", "client_code"),
    ],
)
def test_colonne_orpheline(table, cle, colonne):
    """La colonne porte le nom de la clé d'une autre table, mais aucune relation ne la relie."""
    tables = [_table("cl", table, _cle("cl_id", cle)), _table("ac", "achat", _cle("ac_id"), _colonne("ac_cl", colonne))]
    assert _verifier(tables) == ([], [("COLONNE_ORPHELINE", "ac_cl")])
    assert _verifier(tables, [FK]) == ([], [])


@pytest.mark.parametrize("colonne", ["id", "nom", "stripe_id", "client", "achat_id"])
def test_colonne_ordinaire_pas_orpheline(colonne):
    """Pas de fausse alerte : clé de sa propre table, identifiant externe, nom sans rapport."""
    achat = _table("ac", "achat", _cle("ac_id", "numero"), _colonne("ac_x", colonne))
    assert _verifier([_table("cl", "clients", _cle("cl_id")), achat]) == ([], [])


# --------------------------------------------------------------------------------------------------
# Route
# --------------------------------------------------------------------------------------------------

integration = pytest.mark.integration


async def _demander(client, monde, utilisateur="responsable", projet=None, en_tetes=None):
    return await client.get(
        f"/api/projets/{projet or monde['projet']}/coherence",
        headers=en_tete(monde[utilisateur]) if en_tetes is None else en_tetes,
    )


async def _importer(client, monde):
    """client (id uuid) et achat (id, client_id integer, relié ; « order », sans rapport)."""
    diagramme = {
        "id": "d1",
        "name": "D1",
        "databaseType": "postgresql",
        "tables": [
            _table(i("cl"), "client", {**_cle(i("cl_id"), type_="uuid"), "nullable": False}),
            _table(
                i("ac"),
                "achat",
                {**_cle(i("ac_id")), "nullable": False},
                _colonne(i("ac_cl"), "client_id"),
                _colonne(i("ac_o"), "order"),
            ),
        ],
        "relationships": [_relation(i("r1"), (i("ac"), i("ac_cl")), (i("cl"), i("cl_id")))],
    }
    r = await client.post(
        f"/api/projets/{monde['projet']}/import", json=corps_import(diagramme), headers=en_tete(monde["responsable"])
    )
    assert r.status_code == 201, r.text


@integration
@pytest.mark.parametrize("utilisateur", ["responsable", "relecteur"])
async def test_route_nominale_et_lecture_seule(client_db, monde, db_session, utilisateur):
    """Tout participant peut lancer la vérification ; elle ne modifie jamais le schéma."""
    await _importer(client_db, monde)
    r = await _demander(client_db, monde, utilisateur)
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["numero_sequence"] == 1
    assert [(a["code"], a["id_element"]) for a in corps["erreurs"]] == [("TYPE_INCOMPATIBLE", i("r1"))]
    assert [(a["code"], a["id_element"]) for a in corps["avertissements"]] == [("NOM_RESERVE", i("ac_o"))]
    assert all(a["message"] for a in corps["erreurs"] + corps["avertissements"])
    requete = text("SELECT count(*), max(numero_sequence) FROM operation WHERE id_projet = :p")
    assert (await db_session.execute(requete, {"p": monde["projet"]})).one() == (1, 1)


@integration
async def test_route_projet_vide(client_db, monde):
    assert (await _demander(client_db, monde)).json() == {"numero_sequence": 0, "erreurs": [], "avertissements": []}


@integration
async def test_route_elements_supprimes_ignores(client_db, monde):
    """RG-15 : une table supprimée et ses relations ne font plus partie du schéma vérifié."""
    await _importer(client_db, monde)
    url = f"/api/projets/{monde['projet']}/tables/{i('cl')}?confirme_suppression=true"
    assert (await client_db.delete(url, headers=en_tete(monde["responsable"]))).status_code == 200
    corps = (await _demander(client_db, monde)).json()
    assert corps["erreurs"] == [] and [a["code"] for a in corps["avertissements"]] == ["NOM_RESERVE"]


@integration
async def test_route_401_403_404(client_db, monde):
    for en_tetes in EN_TETES_REFUSES:
        assert (await _demander(client_db, monde, en_tetes=en_tetes)).status_code == 401
    assert (await _demander(client_db, monde, "etranger")).status_code == 403
    assert (await _demander(client_db, monde, projet=uuid4())).status_code == 404
