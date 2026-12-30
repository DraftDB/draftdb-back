"""Diffusion des opérations (CU 1.2) : quelles requêtes confient une opération aux séances, et lesquelles non.

La réception par un client connecté est testée de bout en bout : e2e/test_cu_1_2_diffusion.py.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.diffusion import diffuser_operations
from app.routers import disposition, imports, relations, tables
from app.services import acces
from app.services.temps_reel import GestionnaireSeances
from tests.conftest import corps_import, diagramme_exemple, en_tete, i


def test_toute_route_qui_modifie_le_schema_diffuse():
    routes = [
        route
        for module in (tables, relations, imports, disposition)
        for route in module.router.routes
        if route.methods & {"POST", "PATCH", "DELETE"}
    ]
    assert len(routes) == 7
    for route in routes:
        assert any(d.dependency is diffuser_operations for d in route.dependencies), (route.path, route.methods)


@pytest.fixture
def diffusions(monkeypatch):
    recues = []

    async def noter(_self, id_projet, operations):
        if operations:
            recues.append((id_projet, list(operations)))

    monkeypatch.setattr(GestionnaireSeances, "diffuser", noter)
    return recues


def _url(monde, suite):
    return f"/api/projets/{monde['projet']}/{suite}"


def _table(nom="produit", base="t_prod"):
    return {
        "id": i(base),
        "name": nom,
        "fields": [{"id": i(f"c_{base}"), "name": "id", "type": {"id": "integer"}, "primaryKey": True, "nullable": False}],
    }


def _relation():
    return {**diagramme_exemple()["relationships"][0]}


async def _importer(client, monde):
    r = await client.post(_url(monde, "import"), json=corps_import(), headers=en_tete(monde["responsable"]))
    assert r.status_code == 201, r.text
    return r.json()


@pytest.mark.integration
async def test_une_diffusion_par_ecriture(client_db, monde, diffusions):
    h = en_tete(monde["responsable"])
    reponses = [await client_db.post(_url(monde, "import"), json=corps_import(), headers=h)]
    reponses.append(await client_db.post(_url(monde, "tables"), json=_table(), headers=h))
    reponses.append(
        await client_db.patch(
            _url(monde, f"tables/{i('t_prod')}"), json={"nature": "renommer_table", "name": "article"}, headers=h
        )
    )
    renommee = {**_relation(), "name": "fk_renommee"}
    reponses.append(await client_db.put(_url(monde, f"relations/{renommee['id']}"), json=renommee, headers=h))
    reponses.append(await client_db.delete(_url(monde, f"relations/{i('r_cmd_client')}"), headers=h))
    reponses.append(await client_db.post(_url(monde, "relations"), json=_relation(), headers=h))
    reponses.append(await client_db.delete(_url(monde, f"tables/{i('t_prod')}?confirme_suppression=true"), headers=h))
    assert all(r.status_code < 300 for r in reponses), [r.text for r in reponses]

    assert [(p, len(ops)) for p, ops in diffusions] == [(monde["projet"], 1)] * 7
    operations = [ops[0] for _, ops in diffusions]
    assert [o["numero_sequence"] for o in operations] == [r.json()["numero_sequence"] for r in reponses]
    assert [(o["cible"], o["action"], o["recharger"]) for o in operations] == [
        ("projet", "import", True),
        ("table", "ajout", False),
        ("table", "modification", False),
        ("relation", "modification", False),
        ("relation", "suppression", False),
        ("relation", "ajout", False),
        ("table", "suppression", False),
    ]
    assert {o["id_auteur"] for o in operations} == {monde["responsable"]}
    assert operations[0]["id_entite"] is None and operations[0]["apres"]["tables"] == 2
    assert operations[2]["apres"]["name"] == "article"
    assert operations[3]["apres"]["name"] == "fk_renommee"
    assert operations[4]["apres"] is None and operations[6]["apres"] is None


@pytest.mark.integration
async def test_restauration_a_recharger(client_db, monde, diffusions):
    h = en_tete(monde["responsable"])
    await client_db.post(_url(monde, "tables"), json=_table(), headers=h)
    await client_db.delete(_url(monde, f"tables/{i('t_prod')}?confirme_suppression=true"), headers=h)
    r = await client_db.post(_url(monde, "tables"), json=_table(), headers=h)
    assert r.json()["restauree"] is True
    assert [ops[0]["recharger"] for _, ops in diffusions] == [False, False, True]


@pytest.mark.integration
async def test_aucune_diffusion_sur_un_refus(client_db, monde, diffusions):
    await _importer(client_db, monde)
    diffusions.clear()
    h = en_tete(monde["responsable"])
    tables_url = _url(monde, "tables")
    attendus = [
        (403, await client_db.post(tables_url, json=_table(), headers=en_tete(monde["relecteur"]))),
        (404, await client_db.delete(_url(monde, "tables/inconnue"), headers=h)),
        (409, await client_db.delete(_url(monde, f"tables/{i('t_client')}"), headers=h)),
        (409, await client_db.post(_url(monde, "import"), json=corps_import(), headers=h)),
        (422, await client_db.post(tables_url, json={}, headers=h)),
        (422, await client_db.post(tables_url, json=_table("client"), headers=h)),
    ]
    assert [r.status_code for _, r in attendus] == [code for code, _ in attendus]
    assert diffusions == []


@pytest.mark.integration
async def test_aucune_diffusion_si_la_validation_echoue(client_db, monde, diffusions, monkeypatch):
    async def echec(_self):
        raise RuntimeError("commit impossible")

    monkeypatch.setattr(AsyncSession, "commit", echec)
    with pytest.raises(RuntimeError):
        await client_db.post(_url(monde, "tables"), json=_table(), headers=en_tete(monde["responsable"]))
    assert diffusions == []


@pytest.mark.integration
async def test_panne_de_diffusion_sans_effet_sur_la_reponse(client_db, monde, db_session, monkeypatch):
    def panne(*_args, **_kwargs):
        raise RuntimeError("panne")

    monkeypatch.setattr(GestionnaireSeances, "_deposer", panne)
    r = await client_db.post(_url(monde, "tables"), json=_table(), headers=en_tete(monde["responsable"]))
    assert r.status_code == 201
    sequence = text("SELECT numero_sequence FROM projet WHERE id_projet = :p")
    assert await db_session.scalar(sequence, {"p": monde["projet"]}) == 1


@pytest.mark.integration
async def test_ouverture_lit_le_numero_avant_le_contenu(client_db, monde, monkeypatch):
    """Le client s'appuie sur cet ordre : le contenu reçu est au moins aussi récent que le numéro."""
    from app.repositories.projets import ProjetRepository

    ordre = []
    lire, reconstituer = ProjetRepository.lire, acces.reconstituer_diagramme

    async def lire_numero(self, *args, **kwargs):
        ordre.append("numero")
        return await lire(self, *args, **kwargs)

    async def lire_contenu(*args, **kwargs):
        ordre.append("contenu")
        return await reconstituer(*args, **kwargs)

    monkeypatch.setattr(ProjetRepository, "lire", lire_numero)
    monkeypatch.setattr(acces, "reconstituer_diagramme", lire_contenu)
    r = await client_db.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))
    assert r.status_code == 200 and ordre == ["numero", "contenu"]
