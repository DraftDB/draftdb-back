"""Tests des discussions (CU 2.8 à 2.11, RG-25 à RG-27, EX-10 à EX-13) contre la vraie base PostgreSQL."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.schemas.discussions import Cloture, DiscussionOuverture, Reouverture, Reponse
from app.services.temps_reel import GestionnaireSeances
from tests.conftest import EN_TETES_REFUSES, corps_import, diagramme_autre, en_tete, i
from tests.test_consultation_version import _version_auto
from tests.test_retrait import _autre_projet
from tests.test_roles import _lire

integration = pytest.mark.integration


@pytest.fixture
async def atelier(client_db, monde):
    """Le projet du monde avec les tables « client » et « commande »."""
    await _importer(client_db, monde)
    return monde


@pytest.fixture
def annonces(monkeypatch):
    recues = []

    async def noter(_self, _id_projet, message):
        recues.append(message.model_dump(mode="json"))

    monkeypatch.setattr(GestionnaireSeances, "notifier", noter)
    return recues


async def _importer(client, monde, diagramme=None, **options):
    url = f"/api/projets/{monde['projet']}/import"
    r = await client.post(url, json=corps_import(diagramme, **options), headers=en_tete(monde["responsable"]))
    assert r.status_code == 201, r.text


async def _appeler(client, monde, methode, chemin="", qui="relecteur", corps=None):
    url = f"/api/projets/{monde['projet']}/discussions{chemin}"
    return await client.request(methode, url, json=corps, headers=en_tete(monde[qui]))


async def _ouvrir(client, monde, element="t_client", contenu="Pourquoi ?", qui="relecteur"):
    r = await _appeler(client, monde, "POST", "", qui, {"id_element": i(element), "contenu": contenu})
    assert r.status_code == 201, r.text
    return r.json()


async def _agir(client, monde, discussion, action, corps, qui="responsable"):
    return await _appeler(client, monde, "POST", f"/{discussion['id_discussion']}/{action}", qui, corps)


async def _lister(client, monde, suffixe=""):
    r = await _appeler(client, monde, "GET", suffixe)
    assert r.status_code == 200, r.text
    return r.json()


def _login(monde, nom):
    return f"{nom}-{monde[nom]}"[:50]


def _refus(reponse):
    return reponse.status_code, reponse.json()["detail"]["code"]


async def _nb_messages(db_session, monde):
    return await _lire(
        db_session,
        "SELECT count(*) FROM message JOIN discussion USING (id_discussion) JOIN element_schema USING (id_element) "
        "WHERE id_projet = :p",
        p=monde["projet"],
    )


# --- Forme des textes (sans base) ------------------------------------------------------------------


def test_contenu_epure_et_borne():
    assert DiscussionOuverture(id_element="t", contenu="  a\n b \n").contenu == "a\n b"
    assert len(DiscussionOuverture(id_element="t", contenu=" " + "x" * 2000 + " ").contenu) == 2000
    for contenu in ("", " \n\t ", "x" * 2001, None, 3):
        with pytest.raises(ValidationError):
            DiscussionOuverture(id_element="t", contenu=contenu)
        with pytest.raises(ValidationError):
            Reponse(contenu=contenu)


@pytest.mark.parametrize(("modele", "champ"), [(Cloture, "decision"), (Reouverture, "raison")])
def test_decision_et_raison_facultatives(modele, champ):
    for vide in ({}, {champ: None}, {champ: ""}, {champ: " \n "}):
        assert getattr(modele(**vide), champ) is None
    assert getattr(modele(**{champ: " On garde. "}), champ) == "On garde."
    for texte in ("x" * 2001, 3):
        with pytest.raises(ValidationError):
            modele(**{champ: texte})


# --- Ouvrir et lister (CU 2.8) ---------------------------------------------------------------------


@integration
@pytest.mark.parametrize(
    ("element", "attendu"),
    [
        ("t_client", {"nature": "TABLE", "nom": "client", "nom_table": None, "supprime": False}),
        ("c_client_nom", {"nature": "COLONNE", "nom": "nom", "nom_table": "client", "supprime": False}),
    ],
)
async def test_ouvrir(client_db, atelier, annonces, element, attendu):
    annonces.clear()
    discussion = await _ouvrir(client_db, atelier, element, "  Pourquoi ?  ")
    (message,) = discussion.pop("messages")
    assert message.pop("id_message") and message.pop("date_envoi") == discussion.pop("date_ouverture")
    assert message == {
        "nature": "MESSAGE",
        "contenu": "Pourquoi ?",
        "id_auteur": str(atelier["relecteur"]),
        "auteur": _login(atelier, "relecteur"),
    }
    id_discussion = discussion.pop("id_discussion")
    assert discussion == {
        "id_projet": str(atelier["projet"]),
        "id_element": i(element),
        "element": attendu,
        "statut": "OUVERTE",
    }
    (annonce,) = annonces
    assert annonce["type"] == "discussion"
    assert [annonce["discussion"]] == await _lister(client_db, atelier)
    assert annonce["discussion"]["id_discussion"] == id_discussion


@integration
async def test_ouvrir_n_est_pas_une_operation(client_db, atelier, db_session):
    sequence = "SELECT numero_sequence FROM projet WHERE id_projet = :p"
    avant = await _lire(db_session, sequence, p=atelier["projet"])
    await _ouvrir(client_db, atelier)
    assert await _lire(db_session, sequence, p=atelier["projet"]) == avant


@integration
async def test_ouvrir_pendant_une_prise_de_main(client_db, atelier):
    r = await client_db.post(f"/api/projets/{atelier['projet']}/main/demandes", headers=en_tete(atelier["responsable"]))
    assert r.json()["detenteur"] is not None
    await _ouvrir(client_db, atelier)  # RG-29 ne vaut que pour le schéma


@integration
async def test_plusieurs_fils_sur_un_element(client_db, atelier):
    ouvertes = {(await _ouvrir(client_db, atelier))["id_discussion"] for _ in range(3)}
    assert {d["id_discussion"] for d in await _lister(client_db, atelier)} == ouvertes
    assert len(ouvertes) == 3


@integration
async def test_liste_vide(client_db, atelier):
    assert await _lister(client_db, atelier) == []


@integration
async def test_renommage_et_suppression_de_la_table(client_db, atelier):
    """RG-25, EX-12 : le fil suit l'identifiant, et reste quand la table est supprimée."""
    for element in ("t_client", "c_client_nom"):
        await _ouvrir(client_db, atelier, element)
    url = f"/api/projets/{atelier['projet']}/tables/{i('t_client')}"
    entete = en_tete(atelier["responsable"])
    r = await client_db.patch(url, json={"nature": "renommer_table", "name": "acheteur"}, headers=entete)
    assert r.status_code == 200, r.text
    r = await client_db.delete(url, params={"confirme_suppression": True}, headers=entete)
    assert r.status_code == 200, r.text
    elements = {d["id_element"]: d["element"] for d in await _lister(client_db, atelier)}
    assert elements == {
        i("t_client"): {"nature": "TABLE", "nom": "acheteur", "nom_table": None, "supprime": True},
        i("c_client_nom"): {"nature": "COLONNE", "nom": "nom", "nom_table": "acheteur", "supprime": True},
    }


@integration
async def test_import_qui_remplace_le_schema(client_db, atelier):
    ouverte = await _ouvrir(client_db, atelier)
    await _importer(client_db, atelier, diagramme_autre(), confirme_remplacement=True)
    (discussion,) = await _lister(client_db, atelier)
    assert discussion["element"].pop("supprime") is True
    ouverte["element"].pop("supprime")
    assert discussion == ouverte


@integration
async def test_auteur_retire_du_projet(client_db, atelier):
    ouverte = await _ouvrir(client_db, atelier)
    url = f"/api/projets/{atelier['projet']}/participants/{atelier['relecteur']}"
    assert (await client_db.delete(url, headers=en_tete(atelier["responsable"]))).status_code == 200
    r = await _appeler(client_db, atelier, "GET", "", "responsable")
    assert r.json() == [ouverte]  # login compris


@integration
async def test_ouvrir_sur_un_element_introuvable(client_db, atelier, db_session, annonces):
    ailleurs = await _autre_projet(db_session, atelier)
    corps = {"id_element": i("t_client"), "contenu": "x"}
    r = await _appeler(client_db, {**atelier, "projet": ailleurs}, "POST", "", "responsable", corps)
    assert _refus(r) == (404, "ELEMENT_INTROUVABLE")  # élément d'un autre projet
    r = await _appeler(client_db, atelier, "POST", "", corps={"id_element": "inconnu", "contenu": "x"})
    assert _refus(r) == (404, "ELEMENT_INTROUVABLE")
    await _importer(client_db, atelier, diagramme_autre(), confirme_remplacement=True)
    r = await _appeler(client_db, atelier, "POST", "", corps=corps)
    assert _refus(r) == (404, "ELEMENT_INTROUVABLE")  # supprimé
    assert await _nb_messages(db_session, atelier) == [(0,)]
    assert annonces == []


@integration
async def test_liste_propre_au_projet(client_db, atelier, db_session):
    await _ouvrir(client_db, atelier)
    ailleurs = await _autre_projet(db_session, atelier)
    r = await _appeler(client_db, {**atelier, "projet": ailleurs}, "GET", "", "responsable")
    assert (r.status_code, r.json()) == (200, [])


@integration
@pytest.mark.parametrize(
    "corps",
    [
        {"contenu": "x"},
        {"id_element": "t"},
        {"id_element": "t", "contenu": "  "},
        {"id_element": "t", "contenu": "x" * 2001},
        {"id_element": "x" * 26, "contenu": "x"},
    ],
)
async def test_ouvrir_corps_invalide(client_db, atelier, corps):
    assert (await _appeler(client_db, atelier, "POST", "", corps=corps)).status_code == 422
    assert (await _appeler(client_db, atelier, "POST", "", "etranger", corps)).status_code == 403  # les droits d'abord


@integration
async def test_ouvrir_caractere_nul(client_db, atelier, db_session, annonces):
    annonces.clear()
    for corps in ({"id_element": i("t_client"), "contenu": "a\0b"}, {"id_element": "a\0b", "contenu": "x"}):
        assert (await _appeler(client_db, atelier, "POST", "", corps=corps)).status_code == 422
    assert await _nb_messages(db_session, atelier) == [(0,)]
    assert annonces == []


# --- Répondre (CU 2.9) -----------------------------------------------------------------------------


@integration
async def test_repondre(client_db, atelier, annonces):
    ouverte, autre = [await _ouvrir(client_db, atelier) for _ in range(2)]
    annonces.clear()
    r = await _agir(client_db, atelier, ouverte, "messages", {"contenu": " Parce que. "})
    assert r.status_code == 201, r.text
    fil = r.json()
    premier, reponse = fil["messages"]
    assert {**fil, "messages": [premier]} == ouverte
    assert reponse["date_envoi"] > premier["date_envoi"]
    assert {k: reponse[k] for k in ("nature", "contenu", "id_auteur", "auteur")} == {
        "nature": "MESSAGE",
        "contenu": "Parce que.",
        "id_auteur": str(atelier["responsable"]),
        "auteur": _login(atelier, "responsable"),
    }
    assert annonces == [{"type": "discussion", "discussion": fil}]
    assert {d["id_discussion"]: d for d in await _lister(client_db, atelier)} == {
        d["id_discussion"]: d for d in (fil, autre)
    }


@integration
async def test_messages_dans_l_ordre_d_envoi(client_db, atelier):
    ouverte = await _ouvrir(client_db, atelier, contenu="0")
    for n in range(1, 6):
        r = await _agir(client_db, atelier, ouverte, "messages", {"contenu": str(n)})
    assert [m["contenu"] for m in r.json()["messages"]] == list("012345")


@integration
async def test_repondre_sur_un_element_supprime(client_db, atelier):
    ouverte = await _ouvrir(client_db, atelier)
    await _importer(client_db, atelier, diagramme_autre(), confirme_remplacement=True)
    r = await _agir(client_db, atelier, ouverte, "messages", {"contenu": "Remplacée"})
    assert r.status_code == 201
    assert r.json()["element"]["supprime"] is True


@integration
async def test_repondre_dans_une_discussion_reglee(client_db, atelier, db_session, annonces):
    ouverte = await _ouvrir(client_db, atelier)
    annonces.clear()
    reglee = text("UPDATE discussion SET statut = 'REGLEE' WHERE id_discussion = :d")
    await db_session.execute(reglee, {"d": ouverte["id_discussion"]})
    r = await _agir(client_db, atelier, ouverte, "messages", {"contenu": "Trop tard"})
    assert _refus(r) == (409, "DISCUSSION_REGLEE")
    assert await _nb_messages(db_session, atelier) == [(1,)]
    assert annonces == []


@integration
@pytest.mark.parametrize("contenu", ["", "  ", "x" * 2001, "a\0b", None])
async def test_repondre_contenu_invalide(client_db, atelier, db_session, contenu):
    ouverte = await _ouvrir(client_db, atelier)
    r = await _agir(client_db, atelier, ouverte, "messages", {"contenu": contenu})
    assert r.status_code == 422
    assert await _nb_messages(db_session, atelier) == [(1,)]


# --- Clôturer (CU 2.10) ----------------------------------------------------------------------------


@integration
@pytest.mark.parametrize(("corps", "decision"), [({"decision": " On garde. "}, "On garde."), ({}, None)])
async def test_cloturer(client_db, atelier, annonces, corps, decision):
    ouverte = await _ouvrir(client_db, atelier)
    annonces.clear()
    r = await _agir(client_db, atelier, ouverte, "cloture", corps)
    assert r.status_code == 200, r.text
    fil = r.json()
    premier, cloture = fil["messages"]
    assert {**fil, "statut": "OUVERTE", "messages": [premier]} == ouverte
    assert fil["statut"] == "REGLEE"
    assert (cloture["nature"], cloture["contenu"]) == ("CLOTURE", decision)
    assert (cloture["id_auteur"], cloture["auteur"]) == (str(atelier["responsable"]), _login(atelier, "responsable"))
    assert annonces == [{"type": "discussion", "discussion": fil}]
    assert await _lister(client_db, atelier) == [fil]  # réglée, elle reste lisible


@integration
async def test_apres_la_cloture(client_db, atelier, db_session, annonces):
    ouverte = await _ouvrir(client_db, atelier)
    await _agir(client_db, atelier, ouverte, "cloture", {})
    annonces.clear()
    for action, corps in (("cloture", {"decision": "Encore"}), ("messages", {"contenu": "Trop tard"})):
        assert _refus(await _agir(client_db, atelier, ouverte, action, corps)) == (409, "DISCUSSION_REGLEE")
    assert await _nb_messages(db_session, atelier) == [(2,)]
    assert annonces == []


@integration
@pytest.mark.parametrize("decision", ["x" * 2001, "a\0b", 3])
async def test_cloturer_decision_invalide(client_db, atelier, decision):
    ouverte = await _ouvrir(client_db, atelier)
    assert (await _agir(client_db, atelier, ouverte, "cloture", {"decision": decision})).status_code == 422
    assert await _lister(client_db, atelier) == [ouverte]


@integration
async def test_cloturer_sur_un_element_supprime(client_db, atelier):
    ouverte = await _ouvrir(client_db, atelier)
    await _importer(client_db, atelier, diagramme_autre(), confirme_remplacement=True)
    assert (await _agir(client_db, atelier, ouverte, "cloture", {})).status_code == 200


# --- Rouvrir (CU 2.11) -----------------------------------------------------------------------------


@integration
@pytest.mark.parametrize(("corps", "raison"), [({"raison": " Nouveau besoin "}, "Nouveau besoin"), ({}, None)])
async def test_rouvrir(client_db, atelier, annonces, corps, raison):
    ouverte = await _ouvrir(client_db, atelier)
    reglee = (await _agir(client_db, atelier, ouverte, "cloture", {"decision": "On garde."})).json()
    annonces.clear()
    r = await _agir(client_db, atelier, ouverte, "reouverture", corps, "relecteur")
    assert r.status_code == 200, r.text
    fil = r.json()
    *avant, reouverture = fil["messages"]
    assert {**fil, "statut": "REGLEE", "messages": avant} == reglee  # la décision reste dans le fil
    assert fil["statut"] == "OUVERTE"
    assert (reouverture["nature"], reouverture["contenu"]) == ("REOUVERTURE", raison)
    assert reouverture["id_auteur"] == str(atelier["relecteur"])
    assert annonces == [{"type": "discussion", "discussion": fil}]
    assert (await _agir(client_db, atelier, ouverte, "messages", {"contenu": "Je reprends"})).status_code == 201
    assert (await _agir(client_db, atelier, ouverte, "cloture", {})).status_code == 200


@integration
async def test_rouvrir_une_discussion_ouverte(client_db, atelier, annonces):
    ouverte = await _ouvrir(client_db, atelier)
    annonces.clear()
    r = await _agir(client_db, atelier, ouverte, "reouverture", {"raison": "x"})
    assert _refus(r) == (409, "DISCUSSION_OUVERTE")
    assert await _lister(client_db, atelier) == [ouverte]
    assert annonces == []


@integration
@pytest.mark.parametrize("raison", ["x" * 2001, "a\0b", 3])
async def test_rouvrir_raison_invalide(client_db, atelier, raison):
    ouverte = await _ouvrir(client_db, atelier)
    reglee = (await _agir(client_db, atelier, ouverte, "cloture", {})).json()
    assert (await _agir(client_db, atelier, ouverte, "reouverture", {"raison": raison})).status_code == 422
    assert await _lister(client_db, atelier) == [reglee]


@integration
async def test_rouvrir_sur_un_element_supprime(client_db, atelier):
    ouverte = await _ouvrir(client_db, atelier)
    await _agir(client_db, atelier, ouverte, "cloture", {})
    await _importer(client_db, atelier, diagramme_autre(), confirme_remplacement=True)
    assert (await _agir(client_db, atelier, ouverte, "reouverture", {})).status_code == 200


# --- Discussions d'une version antérieure (EX-13) --------------------------------------------------


def _date(message, **ecart):
    return datetime.fromisoformat(message["date_envoi"]) + timedelta(**ecart)


async def _a_la_date(client, db, monde, date):
    return await _lister(client, monde, f"?id_version={await _version_auto(db, monde, date=date)}")


@integration
async def test_discussions_d_une_version(client_db, atelier, db_session):
    """Chaque version montre le fil tel qu'il était : messages antérieurs à sa date, et statut d'alors."""
    ouverte = await _ouvrir(client_db, atelier)
    await _agir(client_db, atelier, ouverte, "messages", {"contenu": "Réponse"})
    await _agir(client_db, atelier, ouverte, "cloture", {"decision": "Fini"})
    actuel = (await _agir(client_db, atelier, ouverte, "reouverture", {})).json()
    un_rien = {"microseconds": -1}
    ouverture, reponse, cloture, reouverture = actuel["messages"]

    assert await _a_la_date(client_db, db_session, atelier, _date(ouverture, **un_rien)) == []
    for date, nb, statut in (
        (_date(ouverture), 1, "OUVERTE"),
        (_date(reponse, **un_rien), 1, "OUVERTE"),
        (_date(cloture, **un_rien), 2, "OUVERTE"),
        (_date(reouverture, **un_rien), 3, "REGLEE"),
        (_date(reouverture), 4, "OUVERTE"),
    ):
        attendu = {**actuel, "statut": statut, "messages": actuel["messages"][:nb]}
        assert await _a_la_date(client_db, db_session, atelier, date) == [attendu]


@integration
async def test_discussions_d_une_version_introuvable(client_db, atelier, db_session):
    ailleurs = await _version_auto(db_session, atelier, projet=await _autre_projet(db_session, atelier))
    for id_version in (uuid4(), ailleurs):
        r = await _appeler(client_db, atelier, "GET", f"?id_version={id_version}")
        assert _refus(r) == (404, "VERSION_INTROUVABLE")
    assert (await _appeler(client_db, atelier, "GET", "?id_version=pas-un-uuid")).status_code == 422
    assert (await _appeler(client_db, atelier, "GET", "?id_version=pas-un-uuid", "etranger")).status_code == 403


# --- Agir sur un fil introuvable -------------------------------------------------------------------

ACTIONS = ["messages", "cloture", "reouverture"]


@integration
@pytest.mark.parametrize("action", ACTIONS)
async def test_discussion_introuvable(client_db, atelier, db_session, action):
    ouverte = await _ouvrir(client_db, atelier)
    ailleurs = {**atelier, "projet": await _autre_projet(db_session, atelier)}
    for monde, discussion in ((atelier, {"id_discussion": uuid4()}), (ailleurs, ouverte)):
        r = await _agir(client_db, monde, discussion, action, {"contenu": "x"})
        assert _refus(r) == (404, "DISCUSSION_INTROUVABLE")
    r = await _agir(client_db, atelier, {"id_discussion": "pas-un-uuid"}, action, {"contenu": "x"})
    assert r.status_code == 422
    assert await _nb_messages(db_session, atelier) == [(1,)]


# --- Droits ----------------------------------------------------------------------------------------

ROUTES = [("GET", ""), ("POST", ""), *(("POST", f"/{uuid4()}/{action}") for action in ACTIONS)]


@integration
@pytest.mark.parametrize(("methode", "chemin"), ROUTES)
async def test_401_403_404(client_db, monde, methode, chemin):
    url = f"/api/projets/{monde['projet']}/discussions{chemin}"
    for refuse in EN_TETES_REFUSES:
        assert (await client_db.request(methode, url, headers=refuse)).status_code == 401
    assert (await _appeler(client_db, monde, methode, chemin, "etranger")).status_code == 403
    assert (await _appeler(client_db, {**monde, "projet": uuid4()}, methode, chemin)).status_code == 404
