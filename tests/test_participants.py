"""Tests de l'invitation et de la liste des participants (CU 1.2) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import en_tete

pytestmark = pytest.mark.integration


async def _creer_compte(db, login=None) -> tuple:
    id_compte = uuid4()
    login = login or f"invite-{id_compte.hex[:12]}"
    await db.execute(
        text("INSERT INTO utilisateur (id_utilisateur, login, empreinte_mdp) VALUES (:id, :login, 'x')"),
        {"id": id_compte, "login": login},
    )
    await db.flush()
    return id_compte, login


def _corps(login, concepteur=True, relecteur=False):
    return {"login": login, "est_concepteur": concepteur, "est_relecteur": relecteur}


async def _inviter(client, monde, corps, utilisateur="responsable", id_projet=None):
    url = f"/api/projets/{id_projet or monde['projet']}/participants"
    return await client.post(url, json=corps, headers=en_tete(monde[utilisateur]))


async def _lister(client, monde, utilisateur="responsable", id_projet=None):
    url = f"/api/projets/{id_projet or monde['projet']}/participants"
    return await client.get(url, headers=en_tete(monde[utilisateur]))


async def _ecrit(db, id_projet) -> tuple:
    """(participations, événements INVITATION) du projet du test."""
    p = {"p": id_projet}
    return (
        await db.scalar(text("SELECT count(*) FROM participation WHERE id_projet = :p"), p),
        await db.scalar(
            text("SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'INVITATION'"), p
        ),
    )


# --- Cas nominaux ------------------------------------------------------------------------------


async def test_invitation_nominale(client_db, monde, db_session):
    id_invite, login = await _creer_compte(db_session)
    r = await _inviter(client_db, monde, _corps(login, relecteur=True))
    assert r.status_code == 201
    corps = r.json()
    date = corps.pop("date_invitation")
    assert corps == {
        "id_utilisateur": str(id_invite),
        "login": login,
        "est_concepteur": True,
        "est_relecteur": True,
        "est_responsable": False,
    }
    assert date.endswith(("Z", "+00:00"))
    assert await _ecrit(db_session, monde["projet"]) == (3, 1)

    evenement = (
        await db_session.execute(
            text("SELECT * FROM evenement_journal WHERE id_projet = :p AND nature = 'INVITATION'"),
            {"p": monde["projet"]},
        )
    ).mappings().one()
    assert evenement["id_utilisateur"] == monde["responsable"]
    assert evenement["details"] == {"id_utilisateur_invite": str(id_invite), **_corps(login, relecteur=True)}
    # RG-16 : le schéma n'est pas modifié, aucune opération
    sequence = text("SELECT numero_sequence FROM projet WHERE id_projet = :p")
    assert await db_session.scalar(sequence, {"p": monde["projet"]}) == 0


async def test_invite_accede_au_projet(client_db, monde, db_session):
    id_invite, login = await _creer_compte(db_session)
    url = f"/api/projets/{monde['projet']}"
    assert (await client_db.get(url, headers=en_tete(id_invite))).status_code == 403
    assert (await _inviter(client_db, monde, _corps(login))).status_code == 201
    assert (await client_db.get(url, headers=en_tete(id_invite))).status_code == 200


async def test_login_de_50_caracteres(client_db, monde, db_session):
    _, login = await _creer_compte(db_session, f"{uuid4().hex}{uuid4().hex}"[:50])
    assert (await _inviter(client_db, monde, _corps(login))).status_code == 201


async def test_liste_triee_responsable_en_premier(client_db, monde, db_session):
    suffixe = uuid4().hex[:8]
    # Créés et invités dans le désordre ; « aaa » passe devant le responsable à l'ordre alphabétique.
    for prefixe in ("zoe", "aaa"):
        _, login = await _creer_compte(db_session, f"{prefixe}-{suffixe}")
        assert (await _inviter(client_db, monde, _corps(login))).status_code == 201
    r = await _lister(client_db, monde)
    assert r.status_code == 200
    assert r.json()["id_responsable"] == str(monde["responsable"])
    participants = r.json()["participants"]
    assert participants[0]["id_utilisateur"] == str(monde["responsable"])
    assert [p["est_responsable"] for p in participants] == [True, False, False, False]
    logins = [p["login"] for p in participants[1:]]
    assert logins[0] == f"aaa-{suffixe}" and logins[-1] == f"zoe-{suffixe}"
    assert set(participants[0]) == {
        "id_utilisateur",
        "login",
        "est_concepteur",
        "est_relecteur",
        "est_responsable",
        "date_invitation",
    }


async def test_liste_ouverte_a_tout_participant(client_db, monde):
    assert (await _lister(client_db, monde, "relecteur")).status_code == 200


# --- Erreurs, dans l'ordre des contrôles --------------------------------------------------------


async def test_401_avant_404(client_db):
    url = f"/api/projets/{uuid4()}/participants"
    assert (await client_db.post(url, json={})).status_code == 401
    assert (await client_db.get(url)).status_code == 401


async def test_404_projet_avant_403_et_422(client_db, monde):
    r = await _inviter(client_db, monde, {}, "etranger", id_projet=uuid4())
    assert r.status_code == 404 and r.json()["detail"] == "Projet introuvable."
    assert (await _lister(client_db, monde, id_projet=uuid4())).status_code == 404


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_403_avant_422(client_db, monde, db_session, utilisateur):
    r = await _inviter(client_db, monde, {}, utilisateur)
    assert r.status_code == 403 and isinstance(r.json()["detail"], str)
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


async def test_403_concepteur_non_responsable(client_db, monde, db_session):
    id_invite, login = await _creer_compte(db_session)
    assert (await _inviter(client_db, monde, _corps(login))).status_code == 201
    url = f"/api/projets/{monde['projet']}/participants"
    r = await client_db.post(url, json=_corps(login), headers=en_tete(id_invite))
    assert r.status_code == 403


async def test_403_liste_pour_un_etranger(client_db, monde):
    assert (await _lister(client_db, monde, "etranger")).status_code == 403


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"est_concepteur": True, "est_relecteur": False},
        {"login": "", "est_concepteur": True, "est_relecteur": False},
        {"login": "x" * 51, "est_concepteur": True, "est_relecteur": False},
        {"login": 12, "est_concepteur": True, "est_relecteur": False},
        {"login": "x", "est_relecteur": False},
        {"login": "x", "est_concepteur": True},
        {"login": "x", "est_concepteur": "true", "est_relecteur": False},
        {"login": "x", "est_concepteur": True, "est_relecteur": 0},
        {"login": "x", "est_concepteur": None, "est_relecteur": False},
        # La validation du corps précède la règle « au moins un rôle »
        {"login": "", "est_concepteur": False, "est_relecteur": False},
    ],
)
async def test_422_validation_du_corps(client_db, monde, db_session, corps):
    r = await _inviter(client_db, monde, corps)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


@pytest.mark.parametrize("login", ["inconnu", "a\x00b"])
async def test_422_aucun_role_avant_la_recherche_du_compte(client_db, monde, db_session, login):
    r = await _inviter(client_db, monde, _corps(login, concepteur=False))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "AUCUN_ROLE"
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


async def test_422_caractere_nul(client_db, monde, db_session):
    r = await _inviter(client_db, monde, _corps("a\x00b"))
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


@pytest.mark.parametrize("variante", [str.upper, lambda s: f" {s}", lambda s: f"{s} "])
async def test_422_login_compare_exactement(client_db, monde, db_session, variante):
    _, login = await _creer_compte(db_session)
    r = await _inviter(client_db, monde, _corps(variante(login)))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UTILISATEUR_INCONNU"
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


@pytest.mark.parametrize("nom", ["relecteur", "responsable"])
async def test_409_deja_participant(client_db, monde, db_session, nom):
    login = await db_session.scalar(
        text("SELECT login FROM utilisateur WHERE id_utilisateur = :u"), {"u": monde[nom]}
    )
    r = await _inviter(client_db, monde, _corps(login))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DEJA_PARTICIPANT"
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


# --- Transactions et concurrence ----------------------------------------------------------------


async def test_409_par_la_contrainte_seule(client_db, monde, db_session, monkeypatch):
    """Si le contrôle préalable ne voit rien, la clé primaire de participation donne le même 409."""
    from app.repositories.projets import ProjetRepository

    async def jamais(*_args):
        return False

    login = await db_session.scalar(
        text("SELECT login FROM utilisateur WHERE id_utilisateur = :u"), {"u": monde["relecteur"]}
    )
    monkeypatch.setattr(ProjetRepository, "est_participant", jamais)
    r = await _inviter(client_db, monde, _corps(login))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DEJA_PARTICIPANT"
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


async def test_atomicite_si_le_journal_echoue(client_db, monde, db_session, monkeypatch):
    from app.repositories import historique

    _, login = await _creer_compte(db_session)
    # Événement que PostgreSQL refuse (nature de 41 caractères pour un VARCHAR(40)) : vraie DataError de la base.
    reel = historique.EvenementJournal
    monkeypatch.setattr(historique, "EvenementJournal", lambda **k: reel(**{**k, "nature": "X" * 41}))
    assert (await _inviter(client_db, monde, _corps(login))).status_code == 422
    assert await _ecrit(db_session, monde["projet"]) == (2, 0)


async def test_projet_verrouille(client_db, monde, db_session, monkeypatch):
    from app.repositories.projets import ProjetRepository

    verrous = []
    lire = ProjetRepository.lire

    async def espion(self, id_projet, *, verrouiller=False):
        verrous.append(verrouiller)
        return await lire(self, id_projet, verrouiller=verrouiller)

    monkeypatch.setattr(ProjetRepository, "lire", espion)
    _, login = await _creer_compte(db_session)
    assert (await _inviter(client_db, monde, _corps(login))).status_code == 201
    assert verrous == [True]


# --- Annonce à la séance ------------------------------------------------------------------------


@pytest.fixture
def annonces(monkeypatch):
    """Messages confiés aux séances par les routes."""
    from app.services.temps_reel import GestionnaireSeances

    recues = []

    async def noter(_self, id_projet, message):
        recues.append((id_projet, message.model_dump(mode="json")))

    monkeypatch.setattr(GestionnaireSeances, "notifier", noter)
    return recues


async def test_invitation_annoncee_a_la_seance(client_db, monde, db_session, annonces):
    _, login = await _creer_compte(db_session)
    r = await _inviter(client_db, monde, _corps(login))
    assert annonces == [(monde["projet"], {"type": "participant_ajoute", "participant": r.json()})]


@pytest.mark.parametrize("corps", [_corps("inconnu-xyz"), _corps("x", concepteur=False), {}])
async def test_refus_non_annonce(client_db, monde, annonces, corps):
    assert (await _inviter(client_db, monde, corps)).status_code >= 400
    assert annonces == []


async def test_rien_annonce_si_la_validation_echoue(client_db, monde, db_session, annonces, monkeypatch):
    _, login = await _creer_compte(db_session)

    async def echec(_self):
        raise RuntimeError("commit impossible")

    monkeypatch.setattr(AsyncSession, "commit", echec)
    with pytest.raises(RuntimeError):
        await _inviter(client_db, monde, _corps(login))
    assert annonces == []
