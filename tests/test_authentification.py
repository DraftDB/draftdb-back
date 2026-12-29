"""Connexion, rafraîchissement, déconnexion et changement de mot de passe (CU 0.2 et CU 0.3) sur la vraie base."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.jetons import empreinte_refresh_token, lire_jwt, signer_jwt
from app.mots_de_passe import hacher_mot_de_passe
from tests.conftest import en_tete

pytestmark = pytest.mark.integration

COOKIE = "draftdb_refresh"
MDP = "un-mot-de-passe-solide"
NOUVEAU = "un-nouveau-mot-de-passe"
FAUX = "pas-le-bon-mot-de-passe"


@pytest.fixture
async def compte(db_session) -> dict:
    """Un compte avec une vraie empreinte Argon2, sans connexion ouverte."""
    login = f"compte-{uuid4().hex[:12]}"
    ligne = await db_session.execute(
        text("INSERT INTO utilisateur (login, empreinte_mdp) VALUES (:l, :e) RETURNING id_utilisateur"),
        {"l": login, "e": hacher_mot_de_passe(MDP)},
    )
    return {"id": ligne.scalar_one(), "login": login}


async def _connecter(client, login, mot_de_passe=MDP):
    client.cookies.clear()  # chaque connexion simule un appareil neuf
    return await client.post("/api/auth/connexion", json={"login": login, "mot_de_passe": mot_de_passe})


async def _rafraichir(client, jeton=None):
    client.cookies.clear()
    entetes = {} if jeton is None else {"Cookie": f"{COOKIE}={jeton}"}
    return await client.post("/api/auth/rafraichir", headers=entetes)


async def _changer(client, bearer, actuel=MDP, nouveau=NOUVEAU):
    return await client.put(
        "/api/auth/mot-de-passe",
        json={"mot_de_passe_actuel": actuel, "nouveau_mot_de_passe": nouveau},
        headers={"Authorization": f"Bearer {bearer}"},
    )


async def _utilisateur(db, compte):
    r = await db.execute(text("SELECT * FROM utilisateur WHERE id_utilisateur = :u"), {"u": compte["id"]})
    return r.mappings().one()


async def _sessions(db, compte):
    r = await db.execute(
        text("SELECT * FROM session WHERE id_utilisateur = :u ORDER BY date_ouverture"), {"u": compte["id"]}
    )
    return r.mappings().all()


async def _evenements(db, login):
    r = await db.execute(
        text("SELECT * FROM evenement_journal WHERE details->>'login' = :l ORDER BY horodatage"), {"l": login}
    )
    return r.mappings().all()


# --- Connexion -------------------------------------------------------------------------------------------------------


async def test_connexion_nominale(client_db, db_session, compte):
    r = await _connecter(client_db, compte["login"])
    assert r.status_code == 200
    corps = r.json()
    assert set(corps) == {"utilisateur", "jeton_acces", "jeton_acces_expire_le"}
    assert corps["utilisateur"] == {"id_utilisateur": str(compte["id"]), "login": compte["login"]}

    (connexion,) = await _sessions(db_session, compte)
    assert connexion["empreinte_jeton"] == empreinte_refresh_token(r.cookies[COOKIE])
    identite = lire_jwt(get_settings(), corps["jeton_acces"])
    assert (identite.id_utilisateur, identite.id_session) == (compte["id"], connexion["id_session"])
    (evenement,) = await _evenements(db_session, compte["login"])
    assert evenement["nature"] == "CONNEXION_REUSSIE" and evenement["id_utilisateur"] == compte["id"]


async def test_le_cookie_est_protege_et_absent_du_corps(client_db, compte):
    r = await _connecter(client_db, compte["login"])
    pose = r.headers["set-cookie"].lower()
    for attribut in ("httponly", "samesite=strict", "path=/api/auth", "max-age=7200", "secure"):
        assert attribut in pose
    assert r.cookies[COOKIE] not in r.text
    assert r.headers["cache-control"] == "no-store"


async def test_meme_401_pour_un_login_inconnu_et_un_mot_de_passe_faux(client_db, db_session, compte):
    inconnu = f"inconnu-{uuid4().hex[:8]}"
    a = await _connecter(client_db, inconnu)
    b = await _connecter(client_db, compte["login"], FAUX)
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() == {"detail": "Login ou mot de passe incorrect."}
    assert "set-cookie" not in a.headers and "set-cookie" not in b.headers
    (evenement,) = await _evenements(db_session, inconnu)
    assert evenement["nature"] == "CONNEXION_ECHOUEE" and evenement["id_utilisateur"] is None
    (evenement,) = await _evenements(db_session, compte["login"])
    assert evenement["nature"] == "CONNEXION_ECHOUEE" and evenement["id_utilisateur"] == compte["id"]
    assert (await _utilisateur(db_session, compte))["nb_echecs_connexion"] == 1  # l'échec survit à la réponse 401


async def test_blocage_au_cinquieme_echec_puis_deblocage(client_db, db_session, compte):
    for _ in range(5):
        assert (await _connecter(client_db, compte["login"], FAUX)).status_code == 401
    ligne = await _utilisateur(db_session, compte)
    assert ligne["nb_echecs_connexion"] == 0
    assert timedelta(minutes=4) < ligne["bloque_jusqu_au"] - datetime.now(UTC) <= timedelta(minutes=5)

    r = await _connecter(client_db, compte["login"])  # même le bon mot de passe est refusé
    assert r.status_code == 429 and 0 < int(r.headers["retry-after"]) <= 300
    detail = r.json()["detail"]
    assert detail["code"] == "COMPTE_BLOQUE" and datetime.fromisoformat(detail["bloque_jusqu_au"]).tzinfo
    assert len(await _evenements(db_session, compte["login"])) == 5  # le refus 429 n'écrit rien

    await db_session.execute(
        text("UPDATE utilisateur SET bloque_jusqu_au = now() - interval '1 second' WHERE id_utilisateur = :u"),
        {"u": compte["id"]},
    )
    assert (await _connecter(client_db, compte["login"])).status_code == 200
    assert (await _utilisateur(db_session, compte))["bloque_jusqu_au"] is None


async def test_une_connexion_reussie_remet_le_compteur_a_zero(client_db, db_session, compte):
    for _ in range(4):
        await _connecter(client_db, compte["login"], FAUX)
    assert (await _connecter(client_db, compte["login"])).status_code == 200
    assert (await _utilisateur(db_session, compte))["nb_echecs_connexion"] == 0


async def test_empreinte_factice_401_sans_erreur(client_db, db_session, compte):
    await db_session.execute(
        text("UPDATE utilisateur SET empreinte_mdp = 'pas-un-vrai-hash' WHERE id_utilisateur = :u"), {"u": compte["id"]}
    )
    assert (await _connecter(client_db, compte["login"])).status_code == 401


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"login": "a"},
        {"mot_de_passe": MDP},
        {"login": "", "mot_de_passe": MDP},
        {"login": "a", "mot_de_passe": ""},
        {"login": "a", "mot_de_passe": "x" * 129},
        {"login": "a\x00", "mot_de_passe": MDP},
    ],
)
async def test_connexion_corps_invalide(client_db, corps):
    r = await client_db.post("/api/auth/connexion", json=corps)
    assert r.status_code == 422


async def test_une_erreur_de_validation_ne_renvoie_pas_le_mot_de_passe(client_db):
    r = await client_db.post("/api/auth/inscription", json={"login": "", "mot_de_passe": "secret-tres-long-1"})
    assert r.status_code == 422 and "secret-tres-long-1" not in r.text
    r = await client_db.post("/api/auth/inscription", json={"login": "a", "mot_de_passe": "court"})
    assert r.status_code == 422 and "court" not in r.text


async def test_texte_unicode_invalide_422(client_db):
    corps = b'{"login": "a", "mot_de_passe": "\\ud800aaaaaaaaaaaa"}'
    r = await client_db.post("/api/auth/connexion", content=corps, headers={"Content-Type": "application/json"})
    assert r.status_code == 422


# --- Rafraîchissement ------------------------------------------------------------------------------------------------


async def test_rafraichir_remplace_le_jeton_et_repousse_l_expiration(client_db, db_session, compte):
    ancien = (await _connecter(client_db, compte["login"])).cookies[COOKIE]
    await db_session.execute(
        text("UPDATE session SET date_expiration = now() + interval '1 minute' WHERE id_utilisateur = :u"),
        {"u": compte["id"]},
    )
    r = await _rafraichir(client_db, ancien)
    assert r.status_code == 200 and r.json()["utilisateur"]["login"] == compte["login"]
    nouveau = r.cookies[COOKIE]
    assert nouveau != ancien
    (connexion,) = await _sessions(db_session, compte)  # même ligne : pas de nouvelle connexion
    assert connexion["empreinte_jeton"] == empreinte_refresh_token(nouveau)
    assert connexion["date_expiration"] - datetime.now(UTC) > timedelta(minutes=119)
    assert (await _rafraichir(client_db, ancien)).status_code == 401  # usage unique
    assert (await _rafraichir(client_db, nouveau)).status_code == 200


@pytest.mark.parametrize("jeton", [None, "inconnu", "\u00e9".encode().decode("latin-1")])
async def test_rafraichir_sans_jeton_valable(client_db, jeton):
    client_db.cookies.clear()
    entetes = [] if jeton is None else [(b"cookie", f"{COOKIE}={jeton}".encode("latin-1"))]
    assert (await client_db.post("/api/auth/rafraichir", headers=entetes)).status_code == 401


@pytest.mark.parametrize("colonne", ["date_expiration", "date_fermeture"])
async def test_rafraichir_une_connexion_expiree_ou_fermee(client_db, db_session, compte, colonne):
    jeton = (await _connecter(client_db, compte["login"])).cookies[COOKIE]
    requete = {
        "date_expiration": "UPDATE session SET date_expiration = now() - interval '1 second' WHERE id_utilisateur = :u",
        "date_fermeture": "UPDATE session SET date_fermeture = now() WHERE id_utilisateur = :u",
    }[colonne]
    await db_session.execute(text(requete), {"u": compte["id"]})
    assert (await _rafraichir(client_db, jeton)).status_code == 401


# --- Déconnexion -----------------------------------------------------------------------------------------------------


async def test_deconnexion_ferme_la_seule_connexion_courante(client_db, db_session, compte):
    autre = (await _connecter(client_db, compte["login"])).cookies[COOKIE]
    courant = (await _connecter(client_db, compte["login"])).cookies[COOKIE]
    client_db.cookies.clear()
    r = await client_db.post("/api/auth/deconnexion", headers={"Cookie": f"{COOKIE}={courant}"})
    assert r.status_code == 204
    efface = r.headers["set-cookie"].lower()
    assert "max-age=0" in efface and "path=/api/auth" in efface
    assert (await _rafraichir(client_db, courant)).status_code == 401
    assert (await _rafraichir(client_db, autre)).status_code == 200
    assert (await _evenements(db_session, compte["login"]))[-1]["nature"] == "DECONNEXION"
    assert len(await _sessions(db_session, compte)) == 2  # P4 : la ligne fermée est conservée


async def test_deconnexion_sans_cookie(client_db):
    assert (await client_db.post("/api/auth/deconnexion")).status_code == 204


# --- Changement de mot de passe --------------------------------------------------------------------------------------


async def test_changement_nominal(client_db, db_session, compte):
    autre = (await _connecter(client_db, compte["login"])).cookies[COOKIE]
    r = await _connecter(client_db, compte["login"])
    courant, bearer = r.cookies[COOKIE], r.json()["jeton_acces"]

    r = await _changer(client_db, bearer)
    assert r.status_code == 204 and r.content == b""
    assert (await _rafraichir(client_db, autre)).status_code == 401  # les autres appareils sont fermés (RG-03)
    assert (await _rafraichir(client_db, courant)).status_code == 200  # l'appareil courant reste connecté
    assert (await _connecter(client_db, compte["login"])).status_code == 401
    assert (await _connecter(client_db, compte["login"], NOUVEAU)).status_code == 200
    natures = [e["nature"] for e in await _evenements(db_session, compte["login"])]
    assert natures.count("CHANGEMENT_MDP") == 1


async def test_changement_actuel_faux_compte_comme_un_echec(client_db, db_session, compte):
    bearer = (await _connecter(client_db, compte["login"])).json()["jeton_acces"]
    avant = (await _utilisateur(db_session, compte))["empreinte_mdp"]
    for _ in range(5):
        r = await _changer(client_db, bearer, actuel=FAUX)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "MOT_DE_PASSE_ACTUEL_FAUX"
    r = await _changer(client_db, bearer)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "COMPTE_BLOQUE"
    assert (await _utilisateur(db_session, compte))["empreinte_mdp"] == avant
    echec = (await _evenements(db_session, compte["login"]))[-1]
    assert echec["nature"] == "CONNEXION_ECHOUEE"
    assert echec["details"] == {"login": compte["login"], "contexte": "changement_mot_de_passe"}


@pytest.mark.parametrize("nouveau", ["court", "x" * 129, MDP, None])
async def test_changement_nouveau_invalide(client_db, db_session, compte, nouveau):
    bearer = (await _connecter(client_db, compte["login"])).json()["jeton_acces"]
    r = await _changer(client_db, bearer, nouveau=nouveau)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list) and MDP not in r.text
    assert (await _utilisateur(db_session, compte))["nb_echecs_connexion"] == 0


async def test_changement_401_prioritaire_sur_422(client_db):
    r = await client_db.put("/api/auth/mot-de-passe", json={})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


# --- JWT sur les routes protégées, et liste des projets --------------------------------------------------------------


async def test_jwt_expire_401(client_db):
    passe = datetime.now(UTC) - timedelta(minutes=10)
    jeton = signer_jwt(get_settings(), uuid4(), uuid4(), passe, passe + timedelta(minutes=5))
    r = await client_db.get("/api/projets", headers={"Authorization": f"Bearer {jeton}"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


async def test_x_user_id_ne_sert_plus_a_rien(client_db, monde):
    r = await client_db.get(f"/api/projets/{monde['projet']}", headers={"X-User-Id": str(monde["responsable"])})
    assert r.status_code == 401


async def test_mes_projets(client_db, monde):
    async def lister(qui):
        r = await client_db.get("/api/projets", headers=en_tete(monde[qui]))
        assert r.status_code == 200
        return r.json()

    (projet,) = await lister("responsable")
    assert UUID(projet["id_projet"]) == monde["projet"]
    assert set(projet) == {
        "id_projet", "nom", "description", "type_base", "date_creation",
        "est_responsable", "est_concepteur", "est_relecteur",
    }  # fmt: skip
    assert (projet["est_responsable"], projet["est_concepteur"], projet["est_relecteur"]) == (True, True, False)
    (projet,) = await lister("relecteur")
    assert (projet["est_responsable"], projet["est_concepteur"], projet["est_relecteur"]) == (False, False, True)
    assert await lister("etranger") == []


async def test_mes_projets_du_plus_recent_au_plus_ancien(client_db, db_session, monde):
    await db_session.execute(
        text("INSERT INTO projet (nom, id_responsable, date_creation) VALUES (:n, :r, now() + interval '1 hour')"),
        {"n": f"recent-{uuid4().hex[:8]}", "r": monde["responsable"]},
    )  # responsable sans ligne de participation : le projet est listé quand même (RG-05)
    noms = [p["nom"] for p in (await client_db.get("/api/projets", headers=en_tete(monde["responsable"]))).json()]
    assert noms[0].startswith("recent-") and noms[1] == "Projet"
