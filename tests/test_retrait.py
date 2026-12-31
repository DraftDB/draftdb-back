"""Tests du retrait d'un participant (CU 1.4) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.repositories import Depots
from app.services.acces import charger_projet
from app.services.participants import retirer_participant
from app.services.temps_reel import GestionnaireSeances
from tests.conftest import EN_TETES_REFUSES, corps_import, en_tete, i
from tests.test_roles import _donner_roles, _evenements, _lire, _participations, _prise, _prises

pytestmark = pytest.mark.integration


@pytest.fixture
def annonces(monkeypatch):
    """Messages confiés aux séances par les routes."""
    recues = []

    async def noter(_self, id_projet, message):
        recues.append((id_projet, message.model_dump(mode="json")))

    monkeypatch.setattr(GestionnaireSeances, "notifier", noter)
    return recues


async def _retirer(client, monde, cible="relecteur", utilisateur="responsable", id_projet=None):
    """`cible` : nom dans le monde, ou identifiant tel quel."""
    url = f"/api/projets/{id_projet or monde['projet']}/participants/{monde.get(cible, cible)}"
    return await client.delete(url, headers=en_tete(monde[utilisateur]))


async def _transmettre(client, monde):
    return await client.put(
        f"/api/projets/{monde['projet']}/responsable",
        json={"id_utilisateur": str(monde["relecteur"]), "confirme_transmission": True},
        headers=en_tete(monde["responsable"]),
    )


async def _rien_retire(db, monde, annonces):
    assert await _participations(db, monde["projet"]) == {
        monde["responsable"]: (True, False),
        monde["relecteur"]: (False, True),
    }
    assert await _evenements(db, monde["projet"]) == []
    assert annonces == []


async def _autre_projet(db, monde):
    """Second projet du même responsable."""
    autre = uuid4()
    await db.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, :n, :r)"),
        {"p": autre, "n": f"Autre {autre.hex}", "r": monde["responsable"]},
    )
    return autre


# --- Cas nominaux ------------------------------------------------------------------------------


async def test_retrait_reponse_ligne_et_journal_exacts(client_db, monde, db_session):
    r = await _retirer(client_db, monde)

    assert r.status_code == 200
    assert r.json() == {"id_utilisateur": str(monde["relecteur"]), "main_liberee": False}
    assert await _participations(db_session, monde["projet"]) == {monde["responsable"]: (True, False)}
    assert await _evenements(db_session, monde["projet"]) == [
        (
            "RETRAIT",
            monde["responsable"],
            {
                "id_utilisateur_concerne": str(monde["relecteur"]),
                "login": f"relecteur-{monde['relecteur']}"[:50],
                "avant": {"est_concepteur": False, "est_relecteur": True},
            },
        ),
    ]


async def test_retrait_contributions_et_sequence_intactes(client_db, monde, db_session):
    ids = {"p": monde["projet"], "u": monde["relecteur"], "v": uuid4(), "d": uuid4(), "e": i("t_retrait")}
    for sql in (
        "INSERT INTO operation (numero_sequence, cible, action, id_projet, id_auteur) "
        "VALUES (1, 'projet', 'import', :p, :u)",
        "INSERT INTO version (id_version, nature, numero, nom, description, statut, numero_sequence, instantane, "
        "id_projet, id_auteur) VALUES (:v, 'NOMMEE', 1, 'v1', 'd', 'BROUILLON', 1, '{}', :p, :u)",
        "INSERT INTO decision (verdict, id_version, id_relecteur) VALUES ('APPROUVEE', :v, :u)",
        "INSERT INTO element_schema (id_element, nature, id_projet) VALUES (:e, 'TABLE', :p)",
        "INSERT INTO discussion (id_discussion, id_element) VALUES (:d, :e)",
        "INSERT INTO message (nature, contenu, id_discussion, id_auteur) VALUES ('MESSAGE', 'x', :d, :u)",
    ):
        await db_session.execute(text(sql), ids)

    assert (await _retirer(client_db, monde)).status_code == 200

    compte = (
        "SELECT (SELECT count(*) FROM operation WHERE id_auteur = :u), "
        "(SELECT count(*) FROM version WHERE id_auteur = :u), "
        "(SELECT count(*) FROM decision WHERE id_relecteur = :u), "
        "(SELECT count(*) FROM message WHERE id_auteur = :u)"
    )
    assert await _lire(db_session, compte, u=monde["relecteur"]) == [(1, 1, 1, 1)]
    p = monde["projet"]
    assert await _lire(db_session, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=p) == [(0,)]


# --- Refus, dans l'ordre des contrôles : rien d'écrit ni d'annoncé -------------------------------


@pytest.mark.parametrize("en_tetes", EN_TETES_REFUSES)
async def test_retrait_401(client_db, monde, db_session, annonces, en_tetes):
    url = f"/api/projets/{monde['projet']}/participants/{monde['relecteur']}"
    assert (await client_db.delete(url, headers=en_tetes)).status_code == 401
    await _rien_retire(db_session, monde, annonces)


async def test_retrait_404_projet(client_db, monde, db_session, annonces):
    r = await _retirer(client_db, monde, "pas-un-uuid", "etranger", id_projet=uuid4())
    assert r.status_code == 404 and r.json()["detail"] == "Projet introuvable."
    await _rien_retire(db_session, monde, annonces)


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
@pytest.mark.parametrize("cible", ["responsable", "relecteur", "pas-un-uuid"])
async def test_retrait_403_avant_422(client_db, monde, db_session, annonces, utilisateur, cible):
    assert (await _retirer(client_db, monde, cible, utilisateur)).status_code == 403
    await _rien_retire(db_session, monde, annonces)


async def test_retrait_422_identifiant(client_db, monde, db_session, annonces):
    r = await _retirer(client_db, monde, "pas-un-uuid")
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    await _rien_retire(db_session, monde, annonces)


@pytest.mark.parametrize("cible", ["etranger", str(uuid4())])
async def test_retrait_404_participant(client_db, monde, db_session, annonces, cible):
    r = await _retirer(client_db, monde, cible)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "PARTICIPANT_INTROUVABLE"
    await _rien_retire(db_session, monde, annonces)


async def test_retrait_deux_fois(client_db, monde, db_session):
    assert (await _retirer(client_db, monde)).status_code == 200
    r = await _retirer(client_db, monde)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "PARTICIPANT_INTROUVABLE"
    assert len(await _evenements(db_session, monde["projet"])) == 1


# --- Le responsable n'est jamais retiré -----------------------------------------------------------


async def test_retrait_du_responsable_par_lui_meme(client_db, monde, db_session, annonces):
    r = await _retirer(client_db, monde, "responsable")

    assert r.status_code == 409 and r.json()["detail"]["code"] == "RESPONSABLE_NON_RETIRABLE"
    await _rien_retire(db_session, monde, annonces)
    assert (await _transmettre(client_db, monde)).status_code == 200


async def test_retrait_service_refuse_le_responsable(monde, db_session):
    depots = Depots(db_session)
    projet = await charger_projet(depots, monde["projet"], verrouiller=True)

    with pytest.raises(HTTPException) as refus:
        await retirer_participant(depots, projet, monde["responsable"], monde["responsable"])

    assert refus.value.status_code == 409
    assert monde["responsable"] in await _participations(db_session, monde["projet"])


async def test_retrait_apres_transmission(client_db, monde, db_session):
    assert (await _transmettre(client_db, monde)).status_code == 200

    r = await _retirer(client_db, monde, "relecteur", "relecteur")
    assert r.status_code == 409
    assert (await _retirer(client_db, monde, "responsable", "relecteur")).status_code == 200
    assert await _participations(db_session, monde["projet"]) == {monde["relecteur"]: (False, True)}


# --- Prise de main --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statuts, attendu, liberee",
    [
        (["EN_COURS"], [("TERMINEE", "RETRAIT")], True),
        (["DEMANDEE"], [("ANNULEE", None)], False),
        (["EN_COURS", "DEMANDEE"], [("ANNULEE", None), ("TERMINEE", "RETRAIT")], True),
        ([], [], False),
    ],
)
async def test_retrait_et_main(client_db, monde, db_session, annonces, statuts, attendu, liberee):
    await _donner_roles(db_session, monde, "relecteur", True, True)
    for statut in statuts:
        await _prise(db_session, monde["projet"], monde["relecteur"], statut)

    r = await _retirer(client_db, monde)

    assert r.status_code == 200 and r.json()["main_liberee"] is liberee
    assert await _prises(db_session, monde["projet"]) == attendu
    liberation = {"type": "main_liberee", "id_utilisateur": str(monde["relecteur"]), "motif": "RETRAIT"}
    assert [m for _, m in annonces if m["type"] == "main_liberee"] == ([liberation] if liberee else [])


async def test_retrait_autres_prises_intactes(client_db, monde, db_session):
    autre = await _autre_projet(db_session, monde)
    await _prise(db_session, monde["projet"], monde["responsable"], "EN_COURS")
    await _prise(db_session, autre, monde["relecteur"], "EN_COURS")

    r = await _retirer(client_db, monde)

    assert r.json()["main_liberee"] is False
    assert await _prises(db_session, monde["projet"]) == [("EN_COURS", None)]
    assert await _prises(db_session, autre) == [("EN_COURS", None)]


# --- Transaction et annonces ----------------------------------------------------------------------


async def test_retrait_annule_si_le_journal_echoue(client_db, monde, db_session, annonces, monkeypatch):
    from app.repositories import historique

    await _prise(db_session, monde["projet"], monde["relecteur"], "EN_COURS")
    # Événement que PostgreSQL refuse (nature de 41 caractères pour un VARCHAR(40)) : vraie DataError de la base.
    reel = historique.EvenementJournal
    monkeypatch.setattr(historique, "EvenementJournal", lambda **k: reel(**{**k, "nature": "X" * 41}))

    r = await _retirer(client_db, monde)

    assert r.status_code == 422
    await _rien_retire(db_session, monde, annonces)
    assert await _prises(db_session, monde["projet"]) == [("EN_COURS", None)]


async def test_retrait_rien_annonce_si_le_commit_echoue(client_db, monde, annonces, monkeypatch):
    async def echec(_self):
        raise RuntimeError("commit impossible")

    monkeypatch.setattr(AsyncSession, "commit", echec)
    with pytest.raises(RuntimeError):
        await _retirer(client_db, monde)
    assert annonces == []


async def test_retrait_annonces_dans_l_ordre(client_db, monde, db_session, annonces):
    await _prise(db_session, monde["projet"], monde["relecteur"], "EN_COURS")

    await _retirer(client_db, monde)

    cible, projet = str(monde["relecteur"]), str(monde["projet"])
    assert annonces == [
        (monde["projet"], {"type": "acces_retire", "id_projet": projet, "id_utilisateur": cible}),
        (monde["projet"], {"type": "participant_retire", "id_utilisateur": cible}),
        (monde["projet"], {"type": "main_liberee", "id_utilisateur": cible, "motif": "RETRAIT"}),
    ]


# --- Effets du retrait ----------------------------------------------------------------------------


async def test_retrait_acces_refuse_partout(client_db, monde, db_session):
    await _donner_roles(db_session, monde, "relecteur", True, True)
    base = f"/api/projets/{monde['projet']}"
    jeton = en_tete(monde["relecteur"])  # émis avant le retrait : les droits ne sont pas dans le jeton
    assert (await client_db.get(base, headers=jeton)).status_code == 200
    autre = str(uuid4())
    routes = {
        ("get", ""): None,
        ("post", "/import"): corps_import(),
        ("post", "/tables"): {},
        ("patch", "/tables/{id_table}"): {},
        ("delete", "/tables/{id_table}"): None,
        ("post", "/relations"): {},
        ("put", "/relations/{id_relation}"): {},
        ("delete", "/relations/{id_relation}"): None,
        ("get", "/coherence"): None,
        ("patch", "/disposition"): {},
        ("post", "/scripts/creation"): {},
        ("post", "/scripts/migration"): {},
        ("post", "/versions"): {},
        ("get", "/versions"): None,
        ("get", "/versions/{id_version}"): None,
        ("post", "/versions/{id_version}/soumission"): None,
        ("post", "/versions/{id_version}/decision"): {},
        ("post", "/participants"): {},
        ("get", "/participants"): None,
        ("patch", "/participants/{id_utilisateur}"): {},
        ("delete", "/participants/{id_utilisateur}"): None,
        ("put", "/responsable"): {},
        ("post", "/main/demandes"): None,
        ("delete", "/main/demandes/moi"): None,
        ("post", "/main/demandes/{id_prise}/acceptation"): None,
        ("post", "/main/demandes/{id_prise}/refus"): None,
        ("delete", "/main"): None,
        ("get", "/discussions"): None,
        ("post", "/discussions"): {},
        ("post", "/discussions/{id_discussion}/messages"): {},
        ("post", "/discussions/{id_discussion}/cloture"): {},
        ("post", "/discussions/{id_discussion}/reouverture"): {},
    }
    # Garde-fou : une nouvelle route de projet doit être ajoutée à la liste.
    declarees = {
        (methode, chemin.removeprefix("/api/projets/{id_projet}"))
        for chemin, operations in app.openapi()["paths"].items()
        if chemin.startswith("/api/projets/{id_projet}")
        for methode in operations
    }
    assert set(routes) == declarees

    assert (await _retirer(client_db, monde)).status_code == 200

    for (methode, chemin), corps in routes.items():
        ids = dict.fromkeys(("id_version", "id_utilisateur", "id_prise", "id_discussion"), autre)
        url = base + chemin.format(id_table=i("t_x"), id_relation=i("r_x"), **ids)
        options = {} if corps is None else {"json": corps}
        r = await client_db.request(methode.upper(), url, headers=jeton, **options)
        assert r.status_code == 403, (methode, chemin, r.text)
    r = await client_db.get("/api/projets", headers=jeton)
    assert r.status_code == 200 and str(monde["projet"]) not in r.text


async def test_retrait_puis_invitation(client_db, monde, db_session):
    # Dans la transaction du test, now() ne bouge pas : l'ancienne invitation est vieillie pour la distinguer.
    await db_session.execute(
        text("UPDATE participation SET date_invitation = '2020-01-01Z' WHERE id_utilisateur = :u"),
        {"u": monde["relecteur"]},
    )
    assert (await _retirer(client_db, monde)).status_code == 200

    r = await client_db.post(
        f"/api/projets/{monde['projet']}/participants",
        json={"login": f"relecteur-{monde['relecteur']}"[:50], "est_concepteur": True, "est_relecteur": False},
        headers=en_tete(monde["responsable"]),
    )

    assert r.status_code == 201
    assert not r.json()["date_invitation"].startswith("2020")
    assert (await _participations(db_session, monde["projet"]))[monde["relecteur"]] == (True, False)
    r = await client_db.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["relecteur"]))
    assert r.status_code == 200
