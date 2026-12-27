"""Tests de la création d'un compte (CU 0.1) contre la vraie base PostgreSQL."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from pydantic import SecretStr
from sqlalchemy import text

from app.config import Settings, get_settings
from app.main import app
from app.repositories.utilisateurs import UtilisateurRepository

pytestmark = pytest.mark.integration

SECRET = "secret-de-test-0123456789-0123456789"
MOT_DE_PASSE = "un-mot-de-passe-solide"


@pytest.fixture(autouse=True)
def reglages() -> Settings:
    """Réglages du serveur pour ces tests : un secret JWT connu, sans dépendre du .env."""
    reglages = get_settings().model_copy(update={"jwt_secret": SecretStr(SECRET)})
    app.dependency_overrides[get_settings] = lambda: reglages
    return reglages


def _login() -> str:
    return f"compte-{uuid4().hex[:12]}"


async def _inscrire(client, login, mot_de_passe=MOT_DE_PASSE):
    return await client.post("/api/auth/inscription", json={"login": login, "mot_de_passe": mot_de_passe})


async def _lignes(db, requete, **parametres):
    return (await db.execute(text(requete), parametres)).mappings().all()


async def _ecrit_pour(db, login):
    """Ce que la création a écrit pour ce login : comptes, connexions et événements."""
    comptes = await _lignes(db, "SELECT * FROM utilisateur WHERE login = :l", l=login)
    ids = [c["id_utilisateur"] for c in comptes]
    sessions = await _lignes(db, "SELECT * FROM session WHERE id_utilisateur = ANY(:ids)", ids=ids)
    evenements = await _lignes(db, "SELECT * FROM evenement_journal WHERE id_utilisateur = ANY(:ids)", ids=ids)
    return comptes, sessions, evenements


async def test_creation_nominale(client_db, db_session, reglages):
    login = _login()
    avant = datetime.now(UTC)
    r = await _inscrire(client_db, login)
    assert r.status_code == 201
    c = r.json()
    assert set(c) == {"utilisateur", "jeton_acces", "jeton_acces_expire_le", "refresh_token", "refresh_token_expire_le"}
    assert set(c["utilisateur"]) == {"id_utilisateur", "login"}
    assert c["utilisateur"]["login"] == login

    comptes, sessions, evenements = await _ecrit_pour(db_session, login)
    assert len(comptes) == len(sessions) == len(evenements) == 1
    compte, connexion, evenement = comptes[0], sessions[0], evenements[0]

    # Le compte : empreinte Argon2 (jamais le mot de passe), compteur à 0, pas de blocage (RG-02, RG-03).
    assert str(compte["id_utilisateur"]) == c["utilisateur"]["id_utilisateur"]
    assert compte["empreinte_mdp"].startswith("$argon2id$") and MOT_DE_PASSE not in compte["empreinte_mdp"]
    assert compte["nb_echecs_connexion"] == 0 and compte["bloque_jusqu_au"] is None

    # La connexion : seule l'empreinte SHA-256 du refresh token est en base (P6).
    assert connexion["empreinte_jeton"] == hashlib.sha256(c["refresh_token"].encode()).hexdigest()
    assert c["refresh_token"] not in connexion["empreinte_jeton"]
    assert connexion["date_fermeture"] is None
    attendu = avant + timedelta(minutes=reglages.refresh_inactivite_minutes)
    assert abs(connexion["date_expiration"] - attendu) < timedelta(seconds=30)

    # Le JWT d'accès : sub = utilisateur, sid = connexion, courte durée, signé avec le secret du serveur.
    jeton = jwt.decode(c["jeton_acces"], SECRET, algorithms=["HS256"])
    assert jeton["sub"] == c["utilisateur"]["id_utilisateur"] and jeton["sid"] == str(connexion["id_session"])
    assert set(jeton) == {"sub", "sid", "iat", "exp"}  # ni rôles ni droits : relus en base à chaque action (EX-08)
    duree = datetime.fromtimestamp(jeton["exp"], UTC) - datetime.fromtimestamp(jeton["iat"], UTC)
    assert duree == timedelta(minutes=reglages.jwt_duree_minutes)

    # Le journal : CREATION_COMPTE avec le seul login, sans projet.
    assert evenement["nature"] == "CREATION_COMPTE" and evenement["id_projet"] is None
    assert evenement["details"] == {"login": login}


async def test_rien_de_sensible_en_base_ni_au_journal(client_db, db_session):
    login = _login()
    c = (await _inscrire(client_db, login)).json()
    _, sessions, evenements = await _ecrit_pour(db_session, login)
    ecrit = str([dict(s) for s in sessions] + [dict(e) for e in evenements])
    for secret in (MOT_DE_PASSE, c["refresh_token"], c["jeton_acces"]):
        assert secret not in ecrit


async def test_le_nouveau_compte_ne_participe_a_aucun_projet(client_db, db_session):
    login = _login()
    c = (await _inscrire(client_db, login)).json()
    u = c["utilisateur"]["id_utilisateur"]
    assert await _lignes(db_session, "SELECT 1 FROM participation WHERE id_utilisateur = :u", u=UUID(u)) == []
    assert await _lignes(db_session, "SELECT 1 FROM projet WHERE id_responsable = :u", u=UUID(u)) == []


async def test_deux_comptes_ont_des_jetons_differents(client_db):
    a = (await _inscrire(client_db, _login())).json()
    b = (await _inscrire(client_db, _login())).json()
    assert a["refresh_token"] != b["refresh_token"] and a["jeton_acces"] != b["jeton_acces"]
    assert len(a["refresh_token"]) >= 43  # 256 bits en base 64 : 43 caractères


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"login": "alice"},
        {"mot_de_passe": MOT_DE_PASSE},
        {"login": "", "mot_de_passe": MOT_DE_PASSE},
        {"login": "a" * 51, "mot_de_passe": MOT_DE_PASSE},
        {"login": "alice", "mot_de_passe": ""},
        {"login": "alice", "mot_de_passe": "x" * 11},
        {"login": "alice", "mot_de_passe": "x" * 129},
        {"login": None, "mot_de_passe": MOT_DE_PASSE},
        {"login": 12, "mot_de_passe": MOT_DE_PASSE},
    ],
)
async def test_corps_invalide_422_sans_rien_ecrire(client_db, db_session, corps):
    avant = await _lignes(db_session, "SELECT count(*) AS n FROM utilisateur")
    r = await client_db.post("/api/auth/inscription", json=corps)
    assert r.status_code == 422
    assert await _lignes(db_session, "SELECT count(*) AS n FROM utilisateur") == avant


async def test_bornes_acceptees(client_db):
    assert (await _inscrire(client_db, "a" * 50, "x" * 12)).status_code == 201
    assert (await _inscrire(client_db, "b" * 50, "x" * 128)).status_code == 201


async def test_login_deja_pris(client_db, db_session):
    login = _login()
    assert (await _inscrire(client_db, login)).status_code == 201
    r = await _inscrire(client_db, login, "un-autre-mot-de-passe")
    assert r.status_code == 422 and "déjà pris" in r.json()["detail"]
    comptes, sessions, evenements = await _ecrit_pour(db_session, login)
    assert len(comptes) == len(sessions) == len(evenements) == 1  # rien n'a été ajouté par la seconde demande


async def test_le_login_est_sensible_a_la_casse(client_db):
    """RG-01 : la contrainte uq_utilisateur_login est sensible à la casse (point à valider avec l'équipe)."""
    base = uuid4().hex[:10]
    assert (await _inscrire(client_db, f"Alice-{base}")).status_code == 201
    assert (await _inscrire(client_db, f"alice-{base}")).status_code == 201


async def test_creations_simultanees_la_base_refuse_la_seconde(client_db, db_session, monkeypatch):
    """Le contrôle préalable ne voit pas le doublon (course) : la contrainte d'unicité renvoie 422, tout est annulé."""
    login = _login()
    assert (await _inscrire(client_db, login)).status_code == 201

    async def jamais_pris(_self, _login):
        return False

    monkeypatch.setattr(UtilisateurRepository, "login_pris", jamais_pris)
    r = await _inscrire(client_db, login)
    assert r.status_code == 422 and "déjà pris" in r.json()["detail"]
    comptes, sessions, evenements = await _ecrit_pour(db_session, login)
    assert len(comptes) == len(sessions) == len(evenements) == 1


@pytest.mark.parametrize("corps", [{"login": "alice\x00", "mot_de_passe": MOT_DE_PASSE}])
async def test_valeur_refusee_par_la_base(client_db, corps):
    r = await client_db.post("/api/auth/inscription", json=corps)
    assert r.status_code == 422


async def test_la_route_est_publique(client_db):
    """Pas d'en-tête X-User-Id ni de JWT : le visiteur n'a pas encore de compte."""
    r = await _inscrire(client_db, _login())
    assert r.status_code == 201
