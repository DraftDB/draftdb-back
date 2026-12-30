"""Tests de la prise de main (CU 2.6 et 2.7, RG-28, RG-29) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest

from app.services.temps_reel import GestionnaireSeances
from tests.conftest import EN_TETES_REFUSES, corps_import, en_tete, i
from tests.test_retrait import _autre_projet
from tests.test_roles import _donner_roles, _evenements, _lire, _prise, _prises

pytestmark = pytest.mark.integration


@pytest.fixture
async def atelier(monde, db_session):
    """`relecteur` devient concepteur : deux concepteurs, dont le responsable."""
    await _donner_roles(db_session, monde, "relecteur", True, True)
    return monde


@pytest.fixture
def annonces(monkeypatch):
    recues = []

    async def noter(_self, _id_projet, message):
        recues.append(message.model_dump(mode="json"))

    monkeypatch.setattr(GestionnaireSeances, "notifier", noter)
    return recues


async def _appeler(client, monde, methode, chemin, qui):
    return await client.request(methode, f"/api/projets/{monde['projet']}/main{chemin}", headers=en_tete(monde[qui]))


async def _demander(client, monde, qui="relecteur"):
    return await _appeler(client, monde, "POST", "/demandes", qui)


async def _repondre(client, monde, id_prise, reponse="acceptation", qui="responsable"):
    return await _appeler(client, monde, "POST", f"/demandes/{id_prise}/{reponse}", qui)


async def _donner_la_main(client, monde, qui="relecteur"):
    demande = (await _demander(client, monde, qui)).json()["demandes"][0]
    r = await _repondre(client, monde, demande["id_prise"])
    assert r.status_code == 200
    return r.json()


def _login(monde, nom):
    return f"{nom}-{monde[nom]}"[:50]


def _personne(monde, nom):
    return {"id_utilisateur": str(monde[nom]), "login": _login(monde, nom)}


# --- Demander (CU 2.6) ---------------------------------------------------------------------------


async def test_demander_puis_accepter(client_db, atelier, db_session, annonces):
    r = await _demander(client_db, atelier)
    assert r.status_code == 201
    etat = r.json()
    assert etat["detenteur"] is None
    assert [{k: d[k] for k in ("id_utilisateur", "login")} for d in etat["demandes"]] == [
        _personne(atelier, "relecteur")
    ]

    r = await _repondre(client_db, atelier, etat["demandes"][0]["id_prise"])
    assert r.status_code == 200
    assert r.json() == {"detenteur": _personne(atelier, "relecteur"), "demandes": []}
    assert await _lire(
        db_session,
        "SELECT statut, id_arbitre, date_reponse IS NOT NULL, date_debut IS NOT NULL, date_fin "
        "FROM prise_de_main WHERE id_projet = :p",
        p=atelier["projet"],
    ) == [("EN_COURS", atelier["responsable"], True, True, None)]
    assert annonces == []  # personne n'a perdu la main


async def test_refuser(client_db, atelier, db_session, annonces):
    demande = (await _demander(client_db, atelier)).json()["demandes"][0]
    r = await _repondre(client_db, atelier, demande["id_prise"], "refus")
    assert r.status_code == 200
    assert r.json() == {"detenteur": None, "demandes": []}
    assert await _prises(db_session, atelier["projet"]) == [("REFUSEE", None)]
    assert annonces == [{"type": "main_refusee", "id_utilisateur": str(atelier["relecteur"])}]
    assert (await _demander(client_db, atelier)).status_code == 201  # il peut redemander


async def test_le_responsable_obtient_la_main_sans_se_repondre(client_db, atelier, db_session, annonces):
    await _donner_la_main(client_db, atelier)
    r = await _demander(client_db, atelier, "responsable")
    assert r.status_code == 201
    assert r.json() == {"detenteur": _personne(atelier, "responsable"), "demandes": []}
    assert await _prises(db_session, atelier["projet"]) == [("EN_COURS", None), ("TERMINEE", "RETIREE")]
    assert annonces == [{"type": "main_liberee", "id_utilisateur": str(atelier["relecteur"]), "motif": "RETIREE"}]


async def test_accepter_retire_la_main_au_detenteur(client_db, atelier, db_session, annonces):
    await _demander(client_db, atelier, "responsable")
    etat = await _donner_la_main(client_db, atelier)
    assert etat["detenteur"] == _personne(atelier, "relecteur")
    assert await _prises(db_session, atelier["projet"]) == [("EN_COURS", None), ("TERMINEE", "RETIREE")]
    assert annonces == [{"type": "main_liberee", "id_utilisateur": str(atelier["responsable"]), "motif": "RETIREE"}]


async def test_demander_deux_fois_ou_en_ayant_la_main(client_db, atelier, db_session):
    demande = (await _demander(client_db, atelier)).json()["demandes"][0]
    r = await _demander(client_db, atelier)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "DEMANDE_DEJA_FAITE")
    await _repondre(client_db, atelier, demande["id_prise"])
    r = await _demander(client_db, atelier)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "MAIN_DEJA_OBTENUE")
    assert await _prises(db_session, atelier["projet"]) == [("EN_COURS", None)]


async def test_annuler_sa_demande(client_db, atelier, db_session):
    r = await _appeler(client_db, atelier, "DELETE", "/demandes/moi", "relecteur")
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "DEMANDE_INTROUVABLE")
    demande = (await _demander(client_db, atelier)).json()["demandes"][0]
    r = await _appeler(client_db, atelier, "DELETE", "/demandes/moi", "relecteur")
    assert r.status_code == 200 and r.json()["demandes"] == []
    assert await _prises(db_session, atelier["projet"]) == [("ANNULEE", None)]
    r = await _repondre(client_db, atelier, demande["id_prise"])  # le responsable répond trop tard
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "DEMANDE_TRAITEE")


@pytest.mark.parametrize("reponse", ["acceptation", "refus"])
async def test_repondre_a_une_demande_inconnue(client_db, atelier, db_session, reponse):
    r = await _repondre(client_db, atelier, uuid4(), reponse)
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "DEMANDE_INTROUVABLE")


# --- Rendre et retirer (CU 2.7) ------------------------------------------------------------------


@pytest.mark.parametrize(("qui", "motif"), [("relecteur", "RENDUE"), ("responsable", "RETIREE")])
async def test_rendre_ou_retirer(client_db, atelier, db_session, annonces, qui, motif):
    await _donner_la_main(client_db, atelier)
    r = await _appeler(client_db, atelier, "DELETE", "", qui)
    assert r.status_code == 200
    assert r.json() == {"detenteur": None, "demandes": []}
    assert await _prises(db_session, atelier["projet"]) == [("TERMINEE", motif)]
    assert annonces == [{"type": "main_liberee", "id_utilisateur": str(atelier["relecteur"]), "motif": motif}]
    r = await _appeler(client_db, atelier, "DELETE", "", qui)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "MAIN_LIBRE")  # double clic


async def test_un_autre_concepteur_ne_retire_pas_la_main(client_db, atelier, db_session):
    await _demander(client_db, atelier, "responsable")
    r = await _appeler(client_db, atelier, "DELETE", "", "relecteur")
    assert r.status_code == 403
    assert await _prises(db_session, atelier["projet"]) == [("EN_COURS", None)]


async def test_journal(client_db, atelier, db_session):
    await _donner_la_main(client_db, atelier)
    await _appeler(client_db, atelier, "DELETE", "", "relecteur")
    concerne = {"id_utilisateur_concerne": str(atelier["relecteur"])}
    evenements = sorted(await _evenements(db_session, atelier["projet"]), key=lambda e: e[0])
    assert evenements == [
        ("MAIN_ATTRIBUEE", atelier["responsable"], concerne),
        ("MAIN_LIBEREE", atelier["relecteur"], concerne | {"motif": "RENDUE"}),
    ]


# --- Droits --------------------------------------------------------------------------------------

ROUTES = [
    ("POST", "/demandes"),
    ("DELETE", "/demandes/moi"),
    ("POST", f"/demandes/{uuid4()}/acceptation"),
    ("POST", f"/demandes/{uuid4()}/refus"),
    ("DELETE", ""),
]


@pytest.mark.parametrize(("methode", "chemin"), ROUTES)
async def test_401_403_404(client_db, atelier, methode, chemin):
    url = f"/api/projets/{atelier['projet']}/main{chemin}"
    assert (await client_db.request(methode, url, headers=EN_TETES_REFUSES[1])).status_code == 401
    assert (await _appeler(client_db, atelier, methode, chemin, "etranger")).status_code == 403
    inconnu = f"/api/projets/{uuid4()}/main{chemin}"
    assert (
        await client_db.request(methode, inconnu, headers=en_tete(atelier["responsable"]))
    ).status_code == 404


async def test_seul_le_responsable_repond_et_seul_un_concepteur_demande(client_db, atelier, db_session):
    demande = (await _demander(client_db, atelier)).json()["demandes"][0]
    for reponse in ("acceptation", "refus"):
        assert (await _repondre(client_db, atelier, demande["id_prise"], reponse, "relecteur")).status_code == 403
    assert await _prises(db_session, atelier["projet"]) == [("DEMANDEE", None)]
    await _donner_roles(db_session, atelier, "relecteur", False, True)
    assert (await _demander(client_db, atelier)).status_code == 403


# --- Pendant une prise de main, seul le détenteur modifie le schéma (RG-29) ------------------------


def _table():
    colonne = {
        "id": i("c_main"),
        "name": "id",
        "type": {"id": "integer", "name": "integer"},
        "primaryKey": True,
        "unique": True,
        "nullable": False,
    }
    return {"id": i("t_main"), "name": "ajout", "x": 0, "y": 0, "isView": False, "fields": [colonne], "indexes": []}


ECRITURES = [
    ("POST", "/tables", _table()),
    ("PATCH", f"/tables/{i('t_client')}", {"nature": "renommer_table", "name": "autre"}),
    ("DELETE", f"/tables/{i('t_client')}?confirme_suppression=true", None),
    ("PATCH", "/disposition", {"tables": [{"id": i("t_client"), "x": 5, "y": 5}]}),
    ("DELETE", f"/relations/{i('r_cmd_client')}", None),
    ("POST", "/relations", {}),
    ("PUT", f"/relations/{i('r_cmd_client')}", {}),
    ("POST", "/import", corps_import(confirme_remplacement=True)),
]


async def _ecrire(client, monde, ecriture, qui):
    methode, chemin, corps = ecriture
    return await client.request(
        methode, f"/api/projets/{monde['projet']}{chemin}", json=corps, headers=en_tete(monde[qui])
    )


@pytest.mark.parametrize("ecriture", ECRITURES, ids=lambda e: f"{e[0]} {e[1].split('?')[0].split('/')[1]}")
async def test_les_autres_sont_bloques_responsable_compris(client_db, atelier, db_session, ecriture):
    url = f"/api/projets/{atelier['projet']}/import"
    assert (await client_db.post(url, json=corps_import(), headers=en_tete(atelier["responsable"]))).status_code == 201
    await _donner_la_main(client_db, atelier)

    r = await _ecrire(client_db, atelier, ecriture, "responsable")

    assert r.status_code == 409
    assert r.json()["detail"] == {
        "code": "MAIN_DETENUE",
        "message": f"{_login(atelier, 'relecteur')} a la main : le schéma est en lecture seule pour les autres.",
        "detenteur": _personne(atelier, "relecteur"),
    }
    p = atelier["projet"]
    assert await _lire(db_session, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=p) == [(1,)]


async def test_le_detenteur_modifie_puis_tous_une_fois_la_main_rendue(client_db, atelier):
    await _donner_la_main(client_db, atelier)
    assert (await _ecrire(client_db, atelier, ECRITURES[0], "relecteur")).status_code == 201
    await _appeler(client_db, atelier, "DELETE", "", "relecteur")
    deplacement = ("PATCH", "/disposition", {"tables": [{"id": i("t_main"), "x": 5, "y": 5}]})
    assert (await _ecrire(client_db, atelier, deplacement, "responsable")).status_code == 200


async def test_une_simple_demande_ne_bloque_personne(client_db, atelier):
    await _demander(client_db, atelier)
    assert (await _ecrire(client_db, atelier, ECRITURES[0], "responsable")).status_code == 201


async def test_un_non_concepteur_recoit_403_meme_pendant_une_prise(client_db, monde):
    await _demander(client_db, monde, "responsable")
    assert (await _ecrire(client_db, monde, ECRITURES[0], "relecteur")).status_code == 403


async def test_la_main_dun_projet_ne_bloque_pas_un_autre(client_db, atelier, db_session):
    autre = await _autre_projet(db_session, atelier)
    await _prise(db_session, autre, atelier["relecteur"], "EN_COURS")
    assert (await _ecrire(client_db, atelier, ECRITURES[0], "responsable")).status_code == 201
