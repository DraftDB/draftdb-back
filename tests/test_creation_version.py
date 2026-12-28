"""Tests de la création d'une version nommée (CU 3.1) contre la vraie base PostgreSQL.

app/main.py n'inclut pas encore le routeur des versions : ce fichier monte sa propre application
(routeurs versions, tables et ouverture) pour ne modifier aucun fichier existant.
"""

from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter, FastAPI
from pydantic import ValidationError
from sqlalchemy import text

from app.config import API_PREFIX
from app.database import get_session_async
from app.routers import ouverture, tables, versions
from app.schemas.versions import VersionCreation
from app.services.temps_reel import GestionnaireSeances
from tests.conftest import en_tete, i, session_de_la_requete

integration = pytest.mark.integration


@pytest_asyncio.fixture
async def client_v(db_session):
    application = FastAPI()
    application.state.seances = GestionnaireSeances()  # les routes d'écriture diffusent (create_app)
    api = APIRouter(prefix=API_PREFIX)
    for module in (versions, tables, ouverture):
        api.include_router(module.router)
    application.include_router(api)
    application.dependency_overrides[get_session_async] = session_de_la_requete(db_session)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _poster(client, monde, corps=None, utilisateur="responsable", projet=None):
    corps = {"nom": "V1", "description": "Première version"} if corps is None else corps
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/versions", json=corps, headers=en_tete(monde[utilisateur])
    )


async def _un(db, sql, **p):
    return (await db.execute(text(sql), p)).scalar_one()


def _table(suffixe="a", nom="client"):
    return {
        "id": i(f"t_{suffixe}"),
        "name": nom,
        "fields": [
            {"id": i(f"c_{suffixe}"), "name": "id", "type": {"id": "integer"}, "primaryKey": True, "nullable": False}
        ],
    }


async def _ajouter_table(client, monde, suffixe="a", nom="client"):
    r = await client.post(
        f"/api/projets/{monde['projet']}/tables", json=_table(suffixe, nom), headers=en_tete(monde["responsable"])
    )
    assert r.status_code == 201, r.text


async def _ecrit(db, projet):
    """(versions, événements VERSION, opérations, éléments, numéro de séquence) du projet.

    Le rollback de la route annule aussi la fixture (même session) : après une erreur, le projet n'existe plus
    et le numéro de séquence vaut None. Ces cas ne comparent que les deux premiers compteurs.
    """
    return (
        await _un(db, "SELECT count(*) FROM version WHERE id_projet = :p", p=projet),
        await _un(db, "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'VERSION'", p=projet),
        await _un(db, "SELECT count(*) FROM operation WHERE id_projet = :p", p=projet),
        await _un(db, "SELECT count(*) FROM element_schema WHERE id_projet = :p", p=projet),
        (await db.execute(text("SELECT numero_sequence FROM projet WHERE id_projet = :p"), {"p": projet})).scalar(),
    )


# --- Corps de la requête (sans base) -------------------------------------------------------------------


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"nom": "V1"},
        {"description": "d"},
        {"nom": "", "description": "d"},
        {"nom": "   ", "description": "d"},
        {"nom": "V1", "description": ""},
        {"nom": "V1", "description": "   "},
        {"nom": "x" * 101, "description": "d"},
        {"nom": "V1", "description": "x" * 501},
    ],
)
def test_corps_invalide(corps):
    with pytest.raises(ValidationError):
        VersionCreation(**corps)


def test_corps_nettoye_et_limites_acceptees():
    v = VersionCreation(nom="  V1  ", description="  d  ")
    assert (v.nom, v.description) == ("V1", "d")
    VersionCreation(nom="x" * 100, description="y" * 500)


# --- Route ---------------------------------------------------------------------------------------------


@integration
async def test_creation_nominale(client_v, monde, db_session):
    await _ajouter_table(client_v, monde)
    avant = await _ecrit(db_session, monde["projet"])
    r = await _poster(client_v, monde)
    assert r.status_code == 201, r.text
    corps = r.json()
    assert "instantane" not in corps
    assert (corps["nature"], corps["numero"], corps["statut"], corps["nom"], corps["description"]) == (
        "NOMMEE",
        1,
        "BROUILLON",
        "V1",
        "Première version",
    )
    assert corps["id_auteur"] == str(monde["responsable"]) and corps["id_projet"] == str(monde["projet"])
    assert corps["numero_sequence"] == 1
    apres = await _ecrit(db_session, monde["projet"])
    assert (apres[0], apres[1]) == (avant[0] + 1, avant[1] + 1)
    details = await _un(
        db_session,
        "SELECT details FROM evenement_journal WHERE id_projet = :p AND nature = 'VERSION'",
        p=monde["projet"],
    )
    assert details == {"id_version": corps["id_version"], "numero": 1, "nom": "V1"}
    ligne = (
        await db_session.execute(
            text("SELECT nature, statut, numero, numero_sequence, id_auteur FROM version WHERE id_version = :v"),
            {"v": corps["id_version"]},
        )
    ).one()
    assert tuple(ligne) == ("NOMMEE", "BROUILLON", 1, 1, monde["responsable"])


@integration
@pytest.mark.parametrize("en_tetes", [{}, {"X-User-Id": "pas-un-uuid"}, {"X-User-Id": str(uuid4())}])
async def test_401_et_rien_ecrit(client_v, monde, db_session, en_tetes):
    r = await client_v.post(
        f"/api/projets/{monde['projet']}/versions", json={"nom": "V1", "description": "d"}, headers=en_tetes
    )
    assert r.status_code == 401
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (0, 0)


@integration
async def test_403_etranger_au_projet(client_v, monde, db_session):
    r = await _poster(client_v, monde, utilisateur="etranger")
    assert r.status_code == 403 and "ne participez pas" in r.json()["detail"]
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (0, 0)


@integration
async def test_403_participant_non_responsable(client_v, monde, db_session):
    r = await _poster(client_v, monde, utilisateur="relecteur")
    assert r.status_code == 403 and "responsable" in r.json()["detail"]
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (0, 0)


@integration
async def test_404_projet_inconnu(client_v, monde):
    assert (await _poster(client_v, monde, projet=uuid4())).status_code == 404


@integration
async def test_ordre_403_avant_422(client_v, monde):
    assert (await _poster(client_v, monde, corps={}, utilisateur="etranger")).status_code == 403
    assert (await _poster(client_v, monde, corps={}, utilisateur="relecteur")).status_code == 403


@integration
@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"nom": "V1"},
        {"description": "d"},
        {"nom": "", "description": "d"},
        {"nom": "V1", "description": "  "},
        {"nom": "x" * 101, "description": "d"},
        {"nom": "V1", "description": "x" * 501},
    ],
)
async def test_422_champ_absent_ou_invalide(client_v, monde, db_session, corps):
    assert (await _poster(client_v, monde, corps=corps)).status_code == 422
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (0, 0)


@integration
async def test_422_nom_deja_pris_et_autre_projet_accepte(client_v, monde, db_session):
    assert (await _poster(client_v, monde)).status_code == 201
    r = await _poster(client_v, monde, corps={"nom": "V1", "description": "autre"})
    assert r.status_code == 422 and "déjà le nom" in r.json()["detail"]
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (1, 1)

    autre = uuid4()
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Autre', :r)"),
        {"p": autre, "r": monde["responsable"]},
    )
    assert (await _poster(client_v, monde, projet=autre)).status_code == 201


@integration
@pytest.mark.parametrize("corps", [{"nom": "a\x00b", "description": "d"}, {"nom": "ok", "description": "a\x00b"}])
async def test_nul_422_et_rollback(client_v, monde, db_session, corps):
    assert (await _poster(client_v, monde, corps=corps)).status_code == 422
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (0, 0)


@integration
async def test_schema_vide(client_v, monde, db_session):
    r = await _poster(client_v, monde)
    assert r.status_code == 201 and r.json()["numero_sequence"] == 0
    instantane = await _un(db_session, "SELECT instantane FROM version WHERE id_projet = :p", p=monde["projet"])
    assert instantane["tables"] == [] and instantane["relationships"] == []


@integration
async def test_instantane_correct_et_sans_elements_supprimes(client_v, monde, db_session):
    await _ajouter_table(client_v, monde, "a", "client")
    await _ajouter_table(client_v, monde, "b", "commande")
    r = await client_v.delete(
        f"/api/projets/{monde['projet']}/tables/{i('t_b')}",
        params={"confirme_suppression": True},
        headers=en_tete(monde["responsable"]),
    )
    assert r.status_code == 200, r.text
    assert (await _poster(client_v, monde)).status_code == 201
    instantane = await _un(db_session, "SELECT instantane FROM version WHERE id_projet = :p", p=monde["projet"])
    courant = (await client_v.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))).json()[
        "diagramme"
    ]
    assert instantane == courant
    assert [t["id"] for t in instantane["tables"]] == [i("t_a")]  # RG-15 ; identifiants conservés (P3)


@integration
async def test_numeros_de_version_par_projet(client_v, monde, db_session):
    for n, attendu in (("V1", 1), ("V2", 2), ("V3", 3)):
        r = await _poster(client_v, monde, corps={"nom": n, "description": "d"})
        assert r.json()["numero"] == attendu
    autre = uuid4()
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Autre', :r)"),
        {"p": autre, "r": monde["responsable"]},
    )
    assert (await _poster(client_v, monde, projet=autre)).json()["numero"] == 1


@integration
async def test_aucune_ecriture_sur_projet_operation_element_schema(client_v, monde, db_session):
    await _ajouter_table(client_v, monde)
    avant = await _ecrit(db_session, monde["projet"])
    assert (await _poster(client_v, monde)).status_code == 201
    apres = await _ecrit(db_session, monde["projet"])
    assert apres[2:] == avant[2:]  # opérations, éléments, numéro de séquence inchangés


@integration
async def test_atomicite_si_le_journal_echoue(client_v, monde, db_session, monkeypatch):
    """La version est écrite AVANT l'événement : si l'événement échoue, la version est annulée aussi."""
    from app.repositories import historique

    # Événement que PostgreSQL refuse (nature de 41 caractères pour un VARCHAR(40)) : vraie DataError de la base.
    reel = historique.EvenementJournal
    monkeypatch.setattr(historique, "EvenementJournal", lambda **k: reel(**{**k, "nature": "X" * 41}))
    assert (await _poster(client_v, monde)).status_code == 422
    assert (await _ecrit(db_session, monde["projet"]))[:2] == (0, 0)


@integration
async def test_unicite_garantie_aussi_par_la_base(client_v, monde, db_session, monkeypatch):
    """Création simultanée : le contrôle de l'API a été dépassé, la contrainte uq_version_nom refuse (422, rollback)."""
    from app.services import versions as svc

    assert (await _poster(client_v, monde)).status_code == 201

    async def _nom_toujours_libre(*args, **kwargs):
        return None

    monkeypatch.setattr(svc, "_verifier_nom_libre", _nom_toujours_libre)
    r = await _poster(client_v, monde, corps={"nom": "V1", "description": "bis"})
    assert r.status_code == 422
    assert await _un(db_session, "SELECT count(*) FROM version WHERE id_projet = :p", p=monde["projet"]) in (0, 1)


@integration
async def test_route_verrouille_le_projet(client_v, monde, monkeypatch):
    from app.routers import versions as rt

    appels = []
    reel = rt.charger_projet
    monkeypatch.setattr(rt, "charger_projet", lambda *a, **k: (appels.append(k), reel(*a, **k))[1])
    assert (await _poster(client_v, monde)).status_code == 201
    assert appels == [{"verrouiller": True}]


@integration
async def test_swagger_expose_la_route(client_v):
    assert "post" in (await client_v.get("/openapi.json")).json()["paths"]["/api/projets/{id_projet}/versions"]
