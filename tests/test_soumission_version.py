"""Soumettre une version à approbation (CU 3.4, RG-19) : POST …/versions/{id_version}/soumission."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.schemas.temps_reel import VersionModifiee
from app.schemas.versions import VersionResume
from app.services.temps_reel import GestionnaireSeances
from tests.conftest import EN_TETES_REFUSES, en_tete
from tests.test_consultation_version import CHAMPS_LISTE, _get, _version_auto, _version_nommee
from tests.test_retrait import _autre_projet
from tests.test_roles import _donner_roles, _evenements

integration = pytest.mark.integration


@pytest.fixture
def annonces(monkeypatch):
    recues = []

    async def noter(_self, id_projet, message):
        recues.append((id_projet, message.model_dump(mode="json")))

    monkeypatch.setattr(GestionnaireSeances, "notifier", noter)
    return recues


async def _soumettre(client, monde, id_version, qui="responsable", projet=None):
    return await client.post(
        f"/api/projets/{projet or monde['projet']}/versions/{id_version}/soumission", headers=en_tete(monde[qui])
    )


async def _ligne(db, id_version) -> tuple:
    ligne = await db.execute(
        text("SELECT statut, date_soumission, id_soumetteur FROM version WHERE id_version = :v"), {"v": id_version}
    )
    return tuple(ligne.one())


async def _soumissions(db, projet) -> list:
    return [tuple(e) for e in await _evenements(db, projet) if tuple(e)[0] == "SOUMISSION"]


def _code(reponse) -> tuple[int, str]:
    return reponse.status_code, reponse.json()["detail"]["code"]


def test_message_du_canal():
    version = VersionResume(
        id_version=uuid4(),
        id_projet=uuid4(),
        nature="NOMMEE",
        numero=1,
        nom="V1",
        description="d",
        statut="EN_ATTENTE",
        numero_sequence=0,
        date_creation="2026-12-31T10:00:00Z",
        id_auteur=uuid4(),
        date_soumission="2026-12-31T11:00:00Z",
        id_soumetteur=uuid4(),
        soumetteur="sasha",
    )
    message = json.loads(VersionModifiee(version=version).model_dump_json())
    assert message == {"type": "version", "version": version.model_dump(mode="json")}


# --- Cas nominal ---------------------------------------------------------------------------------------


@integration
async def test_soumission_nominale(client_db, monde, db_session, annonces):
    version = await _version_nommee(client_db, monde)
    sequence = version["numero_sequence"]

    r = await _soumettre(client_db, monde, version["id_version"])

    assert r.status_code == 200, r.text
    corps = r.json()
    assert set(corps) == CHAMPS_LISTE  # jamais l'instantané
    assert corps["statut"] == "EN_ATTENTE" and corps["date_soumission"] is not None
    assert corps["id_soumetteur"] == str(monde["responsable"])
    assert corps["soumetteur"] == f"responsable-{monde['responsable']}"[:50]
    inchanges = set(version) - {"statut"}
    assert {k: corps[k] for k in inchanges} == {k: version[k] for k in inchanges}  # RG-18
    statut, date, soumetteur = await _ligne(db_session, version["id_version"])
    assert (statut, soumetteur) == ("EN_ATTENTE", monde["responsable"]) and date is not None
    details = {"id_version": version["id_version"], "numero": 1, "nom": "V1"}
    assert await _soumissions(db_session, monde["projet"]) == [("SOUMISSION", monde["responsable"], details)]
    assert annonces == [(monde["projet"], {"type": "version", "version": corps})]
    projet = await db_session.execute(
        text("SELECT numero_sequence FROM projet WHERE id_projet = :p"), {"p": monde["projet"]}
    )
    assert projet.scalar_one() == sequence  # aucune opération : le schéma n'est pas touché


@integration
async def test_liste_et_consultation_donnent_la_soumission(client_db, monde, annonces):
    version = await _version_nommee(client_db, monde)
    avant = (await _get(client_db, monde)).json()[0]
    assert (avant["date_soumission"], avant["id_soumetteur"], avant["soumetteur"]) == (None, None, None)

    soumise = (await _soumettre(client_db, monde, version["id_version"])).json()

    assert (await _get(client_db, monde, utilisateur="relecteur")).json() == [soumise]
    consultee = (await _get(client_db, monde, version["id_version"])).json()
    assert {k: consultee[k] for k in CHAMPS_LISTE} == soumise


@integration
async def test_soumettre_pendant_la_prise_de_main_dun_autre(client_db, monde, db_session, annonces):
    """RG-29 ne protège que le schéma : une soumission ne le modifie pas."""
    version = await _version_nommee(client_db, monde)
    await db_session.execute(
        text("INSERT INTO prise_de_main (statut, id_projet, id_demandeur, date_debut) VALUES ('EN_COURS', :p, :u, now())"),
        {"p": monde["projet"], "u": monde["relecteur"]},
    )
    assert (await _soumettre(client_db, monde, version["id_version"])).status_code == 200


# --- Refus : rien n'est écrit ni annoncé ---------------------------------------------------------------


@integration
@pytest.mark.parametrize("statut", ["EN_ATTENTE", "APPROUVEE", "REFUSEE"])
async def test_409_version_deja_soumise(client_db, monde, db_session, annonces, statut):
    version = await _version_nommee(client_db, monde)
    await db_session.execute(
        text("UPDATE version SET statut = :s WHERE id_version = :v"), {"s": statut, "v": version["id_version"]}
    )
    avant = await _ligne(db_session, version["id_version"])
    assert _code(await _soumettre(client_db, monde, version["id_version"])) == (409, "STATUT_INVALIDE")
    assert await _ligne(db_session, version["id_version"]) == avant
    assert await _soumissions(db_session, monde["projet"]) == [] and annonces == []


@integration
async def test_409_version_automatique(client_db, monde, db_session, annonces):
    id_version = await _version_auto(db_session, monde)
    assert _code(await _soumettre(client_db, monde, id_version)) == (409, "STATUT_INVALIDE")
    assert await _ligne(db_session, id_version) == (None, None, None) and annonces == []


@integration
async def test_409_aucun_relecteur(client_db, monde, db_session, annonces):
    version = await _version_nommee(client_db, monde)
    await _donner_roles(db_session, monde, "relecteur", True, False)
    assert _code(await _soumettre(client_db, monde, version["id_version"])) == (409, "AUCUN_RELECTEUR")
    assert await _ligne(db_session, version["id_version"]) == ("BROUILLON", None, None)
    assert await _soumissions(db_session, monde["projet"]) == [] and annonces == []


@integration
async def test_401_403_404_dans_cet_ordre(client_db, monde, db_session, annonces):
    version = await _version_nommee(client_db, monde)
    url = f"/api/projets/{monde['projet']}/versions/{version['id_version']}/soumission"
    for en_tetes in EN_TETES_REFUSES:
        assert (await client_db.post(url, headers=en_tetes)).status_code == 401
    assert (await _soumettre(client_db, monde, version["id_version"], projet=uuid4())).status_code == 404
    for qui in ("etranger", "relecteur"):  # pas concepteur : 403, même pour une version inconnue
        assert (await _soumettre(client_db, monde, version["id_version"], qui)).status_code == 403
        assert (await _soumettre(client_db, monde, uuid4(), qui)).status_code == 403
    assert (await _soumettre(client_db, monde, "pas-un-uuid")).status_code == 422
    assert await _ligne(db_session, version["id_version"]) == ("BROUILLON", None, None) and annonces == []


@integration
async def test_404_version_inconnue_ou_dun_autre_projet(client_db, monde, db_session, annonces):
    ailleurs = await _version_auto(db_session, monde, projet=await _autre_projet(db_session, monde))
    reponses = [await _soumettre(client_db, monde, v) for v in (uuid4(), ailleurs)]
    assert [r.status_code for r in reponses] == [404, 404]
    assert reponses[0].json() == reponses[1].json()  # l'existence n'est pas révélée
    assert annonces == []


@integration
async def test_le_projet_est_verrouille(client_db, monde, monkeypatch, annonces):
    from app.routers import tables

    version = await _version_nommee(client_db, monde)
    appels = []
    reel = tables.charger_projet
    monkeypatch.setattr(tables, "charger_projet", lambda *a, **k: (appels.append(k), reel(*a, **k))[1])
    assert (await _soumettre(client_db, monde, version["id_version"])).status_code == 200
    assert appels == [{"verrouiller": True}]
