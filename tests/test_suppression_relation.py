"""Tests de la suppression d'une relation (suite du CU 2.4) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import en_tete, i

pytestmark = pytest.mark.integration

MOTIF_404 = "Relation introuvable dans ce projet."


def _tables():
    """client (id PK, email unique), commande (id PK, client_id, libelle)."""
    return [
        {
            "id": i("t_client"),
            "name": "client",
            "fields": [
                {"id": i("c_cl_id"), "name": "id", "type": {"id": "integer"}, "primaryKey": True, "nullable": False},
                {"id": i("c_cl_email"), "name": "email", "type": {"id": "varchar"}, "unique": True},
            ],
        },
        {
            "id": i("t_cmd"),
            "name": "commande",
            "fields": [
                {"id": i("c_cmd_id"), "name": "id", "type": {"id": "integer"}, "primaryKey": True, "nullable": False},
                {"id": i("c_cmd_client"), "name": "client_id", "type": {"id": "integer"}},
                {"id": i("c_cmd_lib"), "name": "libelle", "type": {"id": "varchar"}},
            ],
        },
    ]


def _relation(**remplacements) -> dict:
    """commande.client_id (many) -> client.id (one)."""
    r = {
        "id": i("r_cmd_client"),
        "name": "fk_commande_client",
        "sourceTableId": i("t_cmd"),
        "sourceFieldId": i("c_cmd_client"),
        "targetTableId": i("t_client"),
        "targetFieldId": i("c_cl_id"),
        "sourceCardinality": "many",
        "targetCardinality": "one",
    }
    r.update(remplacements)
    return r


async def _poster_relation(client, monde, corps, projet=None):
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/relations", json=corps, headers=en_tete(monde["responsable"])
    )


@pytest.fixture
async def schema(client_db, monde):
    """Les deux tables et la relation commande -> client, ajoutées par les routes."""
    for table in _tables():
        r = await client_db.post(
            f"/api/projets/{monde['projet']}/tables", json=table, headers=en_tete(monde["responsable"])
        )
        assert r.status_code == 201, r.text
    assert (await _poster_relation(client_db, monde, _relation())).status_code == 201
    return monde


async def _supprimer(client, monde, id_relation=None, utilisateur="responsable", projet=None, en_tetes=None):
    return await client.delete(
        f"/api/projets/{projet or monde['projet']}/relations/{id_relation or i('r_cmd_client')}",
        headers=en_tete(monde[utilisateur]) if en_tetes is None else en_tetes,
    )


async def _un(db, sql, **p):
    return (await db.execute(text(sql), p)).scalar_one()


async def _sequence(db, monde):
    return await _un(db, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=monde["projet"])


async def _existe(db, id_relation=None):
    return (
        await _un(db, "SELECT count(*) FROM relation WHERE id_relation = :i", i=id_relation or i("r_cmd_client")) == 1
    )


async def _nb_suppressions(db, monde):
    return await _un(
        db,
        """SELECT count(*) FROM operation
                      WHERE id_projet = :p AND cible = 'relation' AND action = 'suppression'""",
        p=monde["projet"],
    )


async def _rien_ecrit(db, monde, sequence_avant):
    assert await _existe(db)
    assert await _nb_suppressions(db, monde) == 0
    assert await _sequence(db, monde) == sequence_avant


async def test_suppression_nominale(client_db, schema, db_session):
    """200 {id_relation, numero_sequence} ; la ligne relation est retirée, le numéro de séquence avance de 1 (RG-16)."""
    avant = await _sequence(db_session, schema)
    r = await _supprimer(client_db, schema)
    assert r.status_code == 200, r.text
    assert r.json() == {"id_relation": i("r_cmd_client"), "numero_sequence": avant + 1}
    assert not await _existe(db_session)
    assert await _sequence(db_session, schema) == avant + 1


async def test_operation_inscrite_avec_l_etat_avant(client_db, schema, db_session):
    """Une opération « suppression », cible « relation », garde la relation au format ChartDB dans donnees_avant (P4)."""
    avant = await _sequence(db_session, schema)
    assert (await _supprimer(client_db, schema)).status_code == 200
    op = (
        (
            await db_session.execute(
                text(
                    """SELECT * FROM operation WHERE id_projet = :p AND cible = 'relation' AND action = 'suppression'"""
                ),
                {"p": schema["projet"]},
            )
        )
        .mappings()
        .one()
    )
    assert (op["numero_sequence"], op["id_entite"], op["id_auteur"]) == (
        avant + 1,
        i("r_cmd_client"),
        schema["responsable"],
    )
    assert op["donnees_apres"] is None
    assert op["donnees_avant"] == _relation()  # même format que donnees_apres à l'ajout (P1)


async def test_la_relation_disparait_a_l_ouverture(client_db, schema):
    """Après la suppression, la relation n'est plus dans relationships quand on rouvre le projet."""
    assert (await _supprimer(client_db, schema)).status_code == 200
    d = (await client_db.get(f"/api/projets/{schema['projet']}", headers=en_tete(schema["responsable"]))).json()
    assert d["diagramme"]["relationships"] == []


@pytest.mark.parametrize("nom", ["fk_commande_client", "FK_Commande_Client"])
async def test_le_nom_redevient_libre(client_db, schema, nom):
    """RG-10 : après la suppression, le nom (quelle que soit la casse) peut resservir pour une nouvelle relation."""
    assert (await _supprimer(client_db, schema)).status_code == 200
    r = await _poster_relation(client_db, schema, _relation(id=i("r_nouvelle"), name=nom))
    assert r.status_code == 201, r.text


async def test_l_identifiant_peut_resservir_pour_annuler_la_suppression(client_db, schema):
    """Choix à valider : la ligne est retirée, l'identifiant redevient libre. Annuler la suppression dans l'éditeur
    (qui renvoie la même relation, même identifiant) recrée donc la relation (201).
    """
    assert (await _supprimer(client_db, schema)).status_code == 200
    r = await _poster_relation(client_db, schema, _relation())
    assert r.status_code == 201, r.text


async def test_deux_suppressions_de_suite_404(client_db, schema, db_session):
    """Une relation déjà supprimée donne 404 avec un motif métier, rien n'est écrit la seconde fois."""
    assert (await _supprimer(client_db, schema)).status_code == 200
    avant = await _sequence(db_session, schema)
    r = await _supprimer(client_db, schema)
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    assert await _sequence(db_session, schema) == avant


async def test_404_relation_inconnue(client_db, schema, db_session):
    """Identifiant inconnu : 404 avec un motif métier (différent du « Not Found » de FastAPI), rien n'est écrit."""
    avant = await _sequence(db_session, schema)
    r = await _supprimer(client_db, schema, id_relation="inconnue")
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    await _rien_ecrit(db_session, schema, avant)


async def test_404_relation_d_un_autre_projet(client_db, schema, db_session):
    """La relation existe mais dans un autre projet : 404, sans le révéler, et elle n'est pas supprimée."""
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
    avant = await _sequence(db_session, schema)
    r = await _supprimer(client_db, schema, projet=autre)
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    await _rien_ecrit(db_session, schema, avant)


@pytest.mark.parametrize("id_table", ["t_cmd", "t_client"])  # table de la source ou de la cible
async def test_404_relation_masquee_par_la_suppression_de_sa_table(client_db, schema, db_session, id_table):
    """RG-15 : une relation masquée par la suppression logique de l'une de ses tables est introuvable (404) ; sa ligne
    reste en base pour réapparaître si la table est restaurée (RG-09).
    """
    r = await client_db.delete(
        f"/api/projets/{schema['projet']}/tables/{i(id_table)}?confirme_suppression=true",
        headers=en_tete(schema["responsable"]),
    )
    assert r.status_code == 200, r.text
    avant = await _sequence(db_session, schema)
    r = await _supprimer(client_db, schema)
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    await _rien_ecrit(db_session, schema, avant)


async def test_404_projet_inconnu(client_db, schema):
    """Projet inexistant : 404 (motif du projet)."""
    r = await _supprimer(client_db, schema, projet=uuid4())
    assert r.status_code == 404 and r.json()["detail"] != "Not Found"


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_403_et_rien_ecrit(client_db, schema, db_session, utilisateur):
    """Un relecteur (participant non concepteur) ou un étranger au projet reçoit 403, et rien n'est écrit."""
    avant = await _sequence(db_session, schema)
    assert (await _supprimer(client_db, schema, utilisateur=utilisateur)).status_code == 403
    await _rien_ecrit(db_session, schema, avant)


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_ordre_403_avant_404(client_db, schema, utilisateur):
    """Un non-concepteur reçoit 403 même pour une relation inconnue : il ne peut pas sonder les identifiants."""
    assert (await _supprimer(client_db, schema, id_relation="inconnue", utilisateur=utilisateur)).status_code == 403


@pytest.mark.parametrize("en_tetes", [{}, {"X-User-Id": "pas-un-uuid"}, {"X-User-Id": str(uuid4())}])
async def test_401(client_db, schema, db_session, en_tetes):
    """Sans en-tête X-User-Id, avec un UUID invalide ou avec un utilisateur inconnu : 401, rien n'est écrit."""
    avant = await _sequence(db_session, schema)
    assert (await _supprimer(client_db, schema, en_tetes=en_tetes)).status_code == 401
    await _rien_ecrit(db_session, schema, avant)


async def test_422_identifiant_de_plus_de_25_caracteres(client_db, schema):
    """Identifiant de relation de plus de 25 caractères : 422 de validation (detail en liste)."""
    r = await _supprimer(client_db, schema, id_relation="x" * 26)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)


async def test_les_autres_relations_ne_sont_pas_touchees(client_db, schema, db_session):
    """Seule la relation désignée est retirée."""
    autre = _relation(id=i("r_autre"), name="fk_autre", sourceFieldId=i("c_cmd_lib"), targetFieldId=i("c_cl_email"))
    assert (await _poster_relation(client_db, schema, autre)).status_code == 201
    assert (await _supprimer(client_db, schema)).status_code == 200
    assert await _existe(db_session, i("r_autre"))


async def test_atomicite_si_l_operation_echoue(client_db, schema, db_session, monkeypatch):
    """Si l'inscription de l'opération échoue, tout est annulé : aucune opération de suppression n'est inscrite."""
    from sqlalchemy.exc import DataError

    from app.repositories import historique

    def casse(*a, **k):
        raise DataError("INSERT", {}, Exception("boom"))

    monkeypatch.setattr(historique, "insert", casse)  # écriture de l'opération (RG-16)
    with pytest.raises(DataError):
        await _supprimer(client_db, schema)
    # Le rollback de la route annule aussi les données de la fixture : on vérifie l'absence d'écriture.
    assert await _nb_suppressions(db_session, schema) == 0


async def test_swagger_expose_la_route(client_db):
    """La route DELETE …/relations/{id_relation} figure dans le contrat OpenAPI (Swagger)."""
    chemins = (await client_db.get("/api/openapi.json")).json()["paths"]
    assert "delete" in chemins["/api/projets/{id_projet}/relations/{id_relation}"]


async def test_ordre_403_avant_422(client_db, schema):
    """Un identifiant trop long envoyé par un non-concepteur donne 403, pas 422 : les droits passent avant."""
    assert (await _supprimer(client_db, schema, id_relation="x" * 26, utilisateur="relecteur")).status_code == 403


async def test_404_relation_masquee_par_la_suppression_de_sa_colonne(client_db, schema, db_session):
    """RG-15 : la colonne source a été supprimée (CU 2.2) : la relation est masquée, donc introuvable (404)."""
    r = await client_db.patch(
        f"/api/projets/{schema['projet']}/tables/{i('t_cmd')}?confirme_suppression=true",
        json={"nature": "supprimer_colonne", "id_colonne": i("c_cmd_client")},
        headers=en_tete(schema["responsable"]),
    )
    assert r.status_code == 200, r.text
    avant = await _sequence(db_session, schema)
    r = await _supprimer(client_db, schema)
    assert r.status_code == 404 and r.json() == {"detail": MOTIF_404}
    await _rien_ecrit(db_session, schema, avant)
