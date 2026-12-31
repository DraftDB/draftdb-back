"""Approuver ou refuser une version (CU 3.5, RG-20) : POST …/versions/{id_version}/decision."""

from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.schemas.versions import DecisionVersion
from tests.conftest import EN_TETES_REFUSES, en_tete
from tests.test_consultation_version import CHAMPS_LISTE, _get, _version_auto, _version_nommee
from tests.test_retrait import _autre_projet
from tests.test_roles import _donner_roles, _evenements
from tests.test_soumission_version import _code, _soumettre, annonces  # noqa: F401 : fixture partagée

integration = pytest.mark.integration

APPROUVEE = {"verdict": "APPROUVEE"}
REFUSEE = {"verdict": "REFUSEE", "motif": "Clé primaire absente."}


async def _decider(client, monde, id_version, corps=None, qui="relecteur", projet=None):
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/versions/{id_version}/decision",
        json=APPROUVEE if corps is None else corps,
        headers=en_tete(monde[qui]),
    )


async def _etat(db, id_version) -> tuple[str | None, list]:
    """Statut de la version et ses décisions."""
    statut = await db.execute(text("SELECT statut FROM version WHERE id_version = :v"), {"v": id_version})
    decisions = await db.execute(
        text("SELECT verdict, motif, id_relecteur FROM decision WHERE id_version = :v"), {"v": id_version}
    )
    return statut.scalar_one(), [tuple(d) for d in decisions]


async def _decisions_au_journal(db, projet) -> list:
    return [tuple(e) for e in await _evenements(db, projet) if tuple(e)[0] == "DECISION"]


@pytest.fixture
async def en_attente(client_db, monde, annonces):  # noqa: F811
    """Version soumise par le responsable ; les annonces de la préparation sont oubliées."""
    version = await _version_nommee(client_db, monde)
    r = await _soumettre(client_db, monde, version["id_version"])
    assert r.status_code == 200, r.text
    annonces.clear()
    return r.json()


# --- Corps de la requête (sans base) -------------------------------------------------------------------


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"motif": "x"},
        {"verdict": "EN_ATTENTE"},
        {"verdict": "REFUSEE"},
        {"verdict": "REFUSEE", "motif": None},
        {"verdict": "REFUSEE", "motif": "  \n "},
        {"verdict": "REFUSEE", "motif": "x" * 1001},
        {"verdict": "APPROUVEE", "motif": "x" * 1001},
    ],
)
def test_corps_invalide(corps):
    with pytest.raises(ValidationError):
        DecisionVersion(**corps)


def test_motif_epure_et_facultatif_pour_une_approbation():
    assert DecisionVersion(verdict="REFUSEE", motif=f"  {'x' * 1000}  ").motif == "x" * 1000
    assert DecisionVersion(verdict="APPROUVEE").motif is None
    assert DecisionVersion(verdict="APPROUVEE", motif="   ").motif is None
    assert DecisionVersion(verdict="APPROUVEE", motif=" Bien ").motif == "Bien"


# --- Cas nominaux --------------------------------------------------------------------------------------


@integration
@pytest.mark.parametrize("corps", [APPROUVEE, {"verdict": "APPROUVEE", "motif": "Très bien."}, REFUSEE])
async def test_decision_nominale(client_db, monde, db_session, annonces, en_attente, corps):  # noqa: F811
    r = await _decider(client_db, monde, en_attente["id_version"], corps)

    assert r.status_code == 201, r.text
    version = r.json()
    assert set(version) == CHAMPS_LISTE  # jamais l'instantané
    decision = version["decision"]
    assert decision.pop("date_decision") is not None
    assert decision == {
        "verdict": corps["verdict"],
        "motif": corps.get("motif"),
        "id_relecteur": str(monde["relecteur"]),
        "relecteur": f"relecteur-{monde['relecteur']}"[:50],
    }
    assert version == {**en_attente, "statut": corps["verdict"], "decision": decision}  # le reste ne change pas
    assert await _etat(db_session, en_attente["id_version"]) == (
        corps["verdict"],
        [(corps["verdict"], corps.get("motif"), monde["relecteur"])],
    )
    details = {"id_version": en_attente["id_version"], "numero": 1, "nom": "V1", "verdict": corps["verdict"]}
    assert await _decisions_au_journal(db_session, monde["projet"]) == [("DECISION", monde["relecteur"], details)]
    assert annonces == [(monde["projet"], {"type": "version", "version": r.json()})]


@integration
async def test_liste_et_consultation_donnent_la_decision(client_db, monde, en_attente):
    assert en_attente["decision"] is None
    decidee = (await _decider(client_db, monde, en_attente["id_version"], REFUSEE)).json()
    assert (await _get(client_db, monde)).json() == [decidee]
    consultee = (await _get(client_db, monde, en_attente["id_version"])).json()
    assert {k: consultee[k] for k in CHAMPS_LISTE} == decidee


@integration
async def test_le_soumetteur_decide_sil_est_relecteur(client_db, monde, db_session, en_attente):
    await _donner_roles(db_session, monde, "responsable", True, True)
    assert (await _decider(client_db, monde, en_attente["id_version"], qui="responsable")).status_code == 201


# --- Refus : rien n'est écrit ni annoncé ---------------------------------------------------------------


@integration
@pytest.mark.parametrize(("premiere", "seconde"), [(APPROUVEE, REFUSEE), (REFUSEE, APPROUVEE)])
async def test_409_deja_decidee(client_db, monde, db_session, annonces, en_attente, premiere, seconde):  # noqa: F811
    assert (await _decider(client_db, monde, en_attente["id_version"], premiere)).status_code == 201
    avant = await _etat(db_session, en_attente["id_version"])
    assert _code(await _decider(client_db, monde, en_attente["id_version"], seconde)) == (409, "STATUT_INVALIDE")
    assert await _etat(db_session, en_attente["id_version"]) == avant
    assert len(await _decisions_au_journal(db_session, monde["projet"])) == len(annonces) == 1


@integration
async def test_409_brouillon_ou_automatique(client_db, monde, db_session, annonces):  # noqa: F811
    brouillon = (await _version_nommee(client_db, monde))["id_version"]
    automatique = await _version_auto(db_session, monde)
    for id_version in (brouillon, automatique):
        assert _code(await _decider(client_db, monde, id_version)) == (409, "STATUT_INVALIDE")
        assert (await _etat(db_session, id_version))[1] == []
    assert annonces == []


@integration
async def test_409_garanti_aussi_par_la_base(client_db, monde, db_session, annonces, en_attente):  # noqa: F811
    """Le contrôle du statut a été dépassé : uq_decision_version refuse la seconde décision (RG-20)."""
    await db_session.execute(
        text("INSERT INTO decision (verdict, id_version, id_relecteur) VALUES ('APPROUVEE', :v, :u)"),
        {"v": en_attente["id_version"], "u": monde["relecteur"]},
    )
    assert _code(await _decider(client_db, monde, en_attente["id_version"], REFUSEE)) == (409, "STATUT_INVALIDE")
    assert await _etat(db_session, en_attente["id_version"]) == ("EN_ATTENTE", [("APPROUVEE", None, monde["relecteur"])])
    assert annonces == []


@integration
@pytest.mark.parametrize("corps", [{"verdict": "REFUSEE"}, {"verdict": "REFUSEE", "motif": "a\x00b"}])
async def test_422_rien_ecrit(client_db, monde, db_session, annonces, en_attente, corps):  # noqa: F811
    assert (await _decider(client_db, monde, en_attente["id_version"], corps)).status_code == 422
    assert await _etat(db_session, en_attente["id_version"]) == ("EN_ATTENTE", [])
    assert await _decisions_au_journal(db_session, monde["projet"]) == [] and annonces == []


@integration
async def test_ordre_des_controles(client_db, monde, db_session, annonces, en_attente):  # noqa: F811
    url = f"/api/projets/{monde['projet']}/versions/{en_attente['id_version']}/decision"
    for en_tetes in EN_TETES_REFUSES:
        assert (await client_db.post(url, json={}, headers=en_tetes)).status_code == 401
    assert (await _decider(client_db, monde, uuid4(), {}, projet=uuid4())).status_code == 404
    for qui in ("etranger", "responsable"):  # le responsable n'est pas relecteur : 403 avant la validation du corps
        assert (await _decider(client_db, monde, uuid4(), {}, qui)).status_code == 403
    assert (await _decider(client_db, monde, uuid4(), {})).status_code == 422
    ailleurs = await _version_auto(db_session, monde, projet=await _autre_projet(db_session, monde))
    reponses = [await _decider(client_db, monde, v) for v in (uuid4(), ailleurs)]
    assert [r.status_code for r in reponses] == [404, 404] and reponses[0].json() == reponses[1].json()
    assert await _etat(db_session, en_attente["id_version"]) == ("EN_ATTENTE", []) and annonces == []


@integration
async def test_le_projet_est_verrouille(client_db, monde, monkeypatch, en_attente):
    from app.routers import versions

    appels = []
    reel = versions.charger_projet
    monkeypatch.setattr(versions, "charger_projet", lambda *a, **k: (appels.append(k), reel(*a, **k))[1])
    assert (await _decider(client_db, monde, en_attente["id_version"])).status_code == 201
    assert appels == [{"verrouiller": True}]
