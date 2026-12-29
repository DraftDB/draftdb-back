"""Tests de la modification des rôles et de la transmission (CU 1.3) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.temps_reel import GestionnaireSeances
from tests.conftest import EN_TETES_REFUSES, en_tete, i

pytestmark = pytest.mark.integration


def _roles(concepteur, relecteur):
    return {"est_concepteur": concepteur, "est_relecteur": relecteur}


async def _patch(client, monde, cible, corps, utilisateur="responsable", id_projet=None):
    """`cible` : nom dans le monde, ou identifiant tel quel."""
    url = f"/api/projets/{id_projet or monde['projet']}/participants/{monde.get(cible, cible)}"
    return await client.patch(url, json=corps, headers=en_tete(monde[utilisateur]))


async def _lire(db, sql, **parametres):
    return [tuple(ligne) for ligne in await db.execute(text(sql), parametres)]


async def _participations(db, id_projet) -> dict:
    lignes = await _lire(
        db,
        "SELECT id_utilisateur, est_concepteur, est_relecteur FROM participation WHERE id_projet = :p",
        p=id_projet,
    )
    return {u: (c, r) for u, c, r in lignes}


async def _evenements(db, id_projet) -> list:
    return await _lire(
        db,
        "SELECT nature, id_utilisateur, details FROM evenement_journal WHERE id_projet = :p",
        p=id_projet,
    )


async def _donner_roles(db, monde, nom, concepteur, relecteur):
    await db.execute(
        text(
            "UPDATE participation SET est_concepteur = :c, est_relecteur = :r "
            "WHERE id_utilisateur = :u AND id_projet = :p"
        ),
        {"c": concepteur, "r": relecteur, "u": monde[nom], "p": monde["projet"]},
    )


async def _prise(db, id_projet, id_demandeur, statut):
    await db.execute(
        text("INSERT INTO prise_de_main (statut, id_projet, id_demandeur) VALUES (:s, :p, :u)"),
        {"s": statut, "p": id_projet, "u": id_demandeur},
    )


async def _prises(db, id_projet) -> list:
    return sorted(
        await _lire(db, "SELECT statut, motif_fin FROM prise_de_main WHERE id_projet = :p", p=id_projet), key=str
    )


async def _rien_ecrit(db, monde):
    assert await _participations(db, monde["projet"]) == {
        monde["responsable"]: (True, False),
        monde["relecteur"]: (False, True),
    }
    assert await _evenements(db, monde["projet"]) == []


@pytest.fixture
def annonces(monkeypatch):
    """Messages confiés aux séances par les routes."""
    recues = []

    async def noter(_self, id_projet, message):
        recues.append((id_projet, message.model_dump(mode="json")))

    monkeypatch.setattr(GestionnaireSeances, "notifier", noter)
    return recues


# --- Cas nominaux ------------------------------------------------------------------------------


async def test_patch_modifie_la_personne_de_l_url_et_non_l_appelant(client_db, monde, db_session):
    r = await _patch(client_db, monde, "relecteur", _roles(True, False))
    assert r.status_code == 200
    assert r.json()["participant"]["id_utilisateur"] == str(monde["relecteur"])
    assert await _participations(db_session, monde["projet"]) == {
        monde["responsable"]: (True, False),
        monde["relecteur"]: (True, False),
    }


async def test_patch_reponse_et_journal_exacts(client_db, monde, db_session):
    login = f"relecteur-{monde['relecteur']}"[:50]
    r = await _patch(client_db, monde, "relecteur", _roles(True, True))
    assert r.status_code == 200
    corps = r.json()
    assert corps["participant"].pop("date_invitation").endswith(("Z", "+00:00"))
    assert corps == {
        "participant": {
            "id_utilisateur": str(monde["relecteur"]),
            "login": login,
            "est_concepteur": True,
            "est_relecteur": True,
            "est_responsable": False,
        },
        "main_liberee": False,
    }
    assert await _evenements(db_session, monde["projet"]) == [
        (
            "CHANGEMENT_ROLES",
            monde["responsable"],
            {
                "id_utilisateur_concerne": str(monde["relecteur"]),
                "avant": _roles(False, True),
                "apres": _roles(True, True),
            },
        )
    ]
    # RG-16 : le schéma n'est pas modifié
    p = monde["projet"]
    assert await _lire(db_session, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=p) == [(0,)]
    assert await _lire(db_session, "SELECT count(*) FROM operation WHERE id_projet = :p", p=p) == [(0,)]


async def test_patch_responsable_modifie_ses_propres_roles(client_db, monde, db_session):
    r = await _patch(client_db, monde, "responsable", _roles(False, True))
    assert r.status_code == 200
    assert r.json()["participant"]["est_responsable"] is True
    assert (await _participations(db_session, monde["projet"]))[monde["responsable"]] == (False, True)
    # Toujours responsable : il peut revenir en arrière.
    assert (await _patch(client_db, monde, "responsable", _roles(True, False))).status_code == 200


async def test_patch_roles_identiques(client_db, monde, db_session):
    r = await _patch(client_db, monde, "relecteur", _roles(False, True))
    assert r.status_code == 200 and r.json()["main_liberee"] is False
    assert (await _participations(db_session, monde["projet"]))[monde["relecteur"]] == (False, True)
    assert len(await _evenements(db_session, monde["projet"])) == 1


async def test_patch_effet_immediat_sur_l_ajout_de_table(client_db, monde):
    jeton = en_tete(monde["relecteur"])  # le même d'un bout à l'autre : les rôles n'y sont pas

    async def ajouter(n):
        table = {
            "id": i(f"t_role{n}"),
            "name": f"table_{n}",
            "fields": [{"id": i(f"c_role{n}"), "name": "f", "type": {"id": "integer"}}],
        }
        return await client_db.post(f"/api/projets/{monde['projet']}/tables", json=table, headers=jeton)

    assert (await _patch(client_db, monde, "relecteur", _roles(True, True))).status_code == 200
    assert (await ajouter(1)).status_code == 201
    assert (await _patch(client_db, monde, "relecteur", _roles(False, True))).status_code == 200
    assert (await ajouter(2)).status_code == 403


# --- Prise de main -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statuts, attendu, liberee",
    [
        (["EN_COURS"], [("TERMINEE", "RETIREE")], True),
        (["DEMANDEE"], [("ANNULEE", None)], False),
        (["EN_COURS", "DEMANDEE"], [("ANNULEE", None), ("TERMINEE", "RETIREE")], True),
        ([], [], False),
    ],
)
async def test_patch_perte_du_role_et_main(client_db, monde, db_session, statuts, attendu, liberee):
    await _donner_roles(db_session, monde, "relecteur", True, True)
    for statut in statuts:
        await _prise(db_session, monde["projet"], monde["relecteur"], statut)

    r = await _patch(client_db, monde, "relecteur", _roles(False, True))

    assert r.status_code == 200 and r.json()["main_liberee"] is liberee
    assert await _prises(db_session, monde["projet"]) == attendu


async def test_patch_main_d_une_autre_personne_ou_d_un_autre_projet_intacte(client_db, monde, db_session):
    await _donner_roles(db_session, monde, "relecteur", True, True)
    autre = uuid4()
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, :n, :r)"),
        {"p": autre, "n": f"Autre {autre.hex}", "r": monde["responsable"]},
    )
    await _prise(db_session, monde["projet"], monde["responsable"], "EN_COURS")
    await _prise(db_session, autre, monde["relecteur"], "EN_COURS")

    r = await _patch(client_db, monde, "relecteur", _roles(False, True))

    assert r.json()["main_liberee"] is False
    assert await _prises(db_session, monde["projet"]) == [("EN_COURS", None)]
    assert await _prises(db_session, autre) == [("EN_COURS", None)]


async def test_patch_concepteur_qui_le_reste_garde_la_main(client_db, monde, db_session):
    await _prise(db_session, monde["projet"], monde["responsable"], "EN_COURS")
    r = await _patch(client_db, monde, "responsable", _roles(True, True))
    assert r.json()["main_liberee"] is False
    assert await _prises(db_session, monde["projet"]) == [("EN_COURS", None)]


# --- Erreurs, dans l'ordre des contrôles : rien d'écrit ni d'annoncé -----------------------------


@pytest.mark.parametrize("en_tetes", EN_TETES_REFUSES)
async def test_patch_401(client_db, monde, db_session, annonces, en_tetes):
    url = f"/api/projets/{monde['projet']}/participants/{monde['relecteur']}"
    r = await client_db.patch(url, json=_roles(True, True), headers=en_tetes)
    assert r.status_code == 401
    await _rien_ecrit(db_session, monde)
    assert annonces == []


async def test_patch_404_projet(client_db, monde, db_session, annonces):
    r = await _patch(client_db, monde, "relecteur", {}, "etranger", id_projet=uuid4())
    assert r.status_code == 404 and r.json()["detail"] == "Projet introuvable."
    await _rien_ecrit(db_session, monde)
    assert annonces == []


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
@pytest.mark.parametrize("cible", ["relecteur", "pas-un-uuid"])
async def test_patch_403_avant_422(client_db, monde, db_session, annonces, utilisateur, cible):
    r = await _patch(client_db, monde, cible, {}, utilisateur)
    assert r.status_code == 403
    await _rien_ecrit(db_session, monde)
    assert annonces == []


@pytest.mark.parametrize(
    "cible, corps",
    [
        ("relecteur", {}),
        ("relecteur", {"est_concepteur": True}),
        ("relecteur", {"est_relecteur": True}),
        ("relecteur", _roles("true", False)),
        ("relecteur", _roles(True, 0)),
        ("relecteur", _roles(None, True)),
        ("pas-un-uuid", _roles(True, True)),
    ],
)
async def test_patch_422_corps_ou_identifiant(client_db, monde, db_session, annonces, cible, corps):
    r = await _patch(client_db, monde, cible, corps)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    await _rien_ecrit(db_session, monde)
    assert annonces == []


@pytest.mark.parametrize("cible", ["relecteur", "etranger"])
async def test_patch_aucun_role_avant_404(client_db, monde, db_session, annonces, cible):
    r = await _patch(client_db, monde, cible, _roles(False, False))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "AUCUN_ROLE"
    await _rien_ecrit(db_session, monde)
    assert annonces == []


@pytest.mark.parametrize("cible", ["etranger", str(uuid4())])
async def test_patch_404_participant(client_db, monde, db_session, annonces, cible):
    r = await _patch(client_db, monde, cible, _roles(True, True))
    assert r.status_code == 404 and r.json()["detail"]["code"] == "PARTICIPANT_INTROUVABLE"
    await _rien_ecrit(db_session, monde)
    assert annonces == []


# --- Transaction ----------------------------------------------------------------------------------


async def test_patch_annule_si_le_journal_echoue(client_db, monde, db_session, annonces, monkeypatch):
    from app.repositories import historique

    await _donner_roles(db_session, monde, "relecteur", True, True)
    await _prise(db_session, monde["projet"], monde["relecteur"], "EN_COURS")
    # Événement que PostgreSQL refuse (nature de 41 caractères pour un VARCHAR(40)) : vraie DataError de la base.
    reel = historique.EvenementJournal
    monkeypatch.setattr(historique, "EvenementJournal", lambda **k: reel(**{**k, "nature": "X" * 41}))

    r = await _patch(client_db, monde, "relecteur", _roles(False, True))

    assert r.status_code == 422
    assert (await _participations(db_session, monde["projet"]))[monde["relecteur"]] == (True, True)
    assert await _prises(db_session, monde["projet"]) == [("EN_COURS", None)]
    assert annonces == []


async def test_patch_rien_annonce_si_le_commit_echoue(client_db, monde, annonces, monkeypatch):
    async def echec(_self):
        raise RuntimeError("commit impossible")

    monkeypatch.setattr(AsyncSession, "commit", echec)
    with pytest.raises(RuntimeError):
        await _patch(client_db, monde, "relecteur", _roles(True, True))
    assert annonces == []


# --- Annonce à la séance ---------------------------------------------------------------------------


async def test_patch_annonce_roles_puis_main(client_db, monde, db_session, annonces):
    await _donner_roles(db_session, monde, "relecteur", True, True)
    await _prise(db_session, monde["projet"], monde["relecteur"], "EN_COURS")

    r = await _patch(client_db, monde, "relecteur", _roles(False, True))

    assert annonces == [
        (monde["projet"], {"type": "roles_modifies", "participant": r.json()["participant"]}),
        (monde["projet"], {"type": "main_liberee", "id_utilisateur": str(monde["relecteur"]), "motif": "RETIREE"}),
    ]


async def test_patch_demande_annulee_sans_main_liberee(client_db, monde, db_session, annonces):
    await _donner_roles(db_session, monde, "relecteur", True, True)
    await _prise(db_session, monde["projet"], monde["relecteur"], "DEMANDEE")

    await _patch(client_db, monde, "relecteur", _roles(False, True))

    assert [message["type"] for _, message in annonces] == ["roles_modifies"]


# --- PUT …/responsable : transmission ---------------------------------------------------------------


async def _put(client, monde, cible="relecteur", confirme=None, utilisateur="responsable", id_projet=None, corps=None):
    """Sans `corps`, désigne `cible` ; `confirme` n'est envoyé que s'il est donné."""
    if corps is None:
        corps = {"id_utilisateur": str(monde.get(cible, cible))}
        if confirme is not None:
            corps["confirme_transmission"] = confirme
    url = f"/api/projets/{id_projet or monde['projet']}/responsable"
    return await client.put(url, json=corps, headers=en_tete(monde[utilisateur]))


async def _responsable(db, monde):
    ((id_responsable,),) = await _lire(db, "SELECT id_responsable FROM projet WHERE id_projet = :p", p=monde["projet"])
    return id_responsable


async def _rien_transmis(db, monde, annonces):
    assert await _responsable(db, monde) == monde["responsable"]
    await _rien_ecrit(db, monde)
    assert annonces == []


async def test_put_409_puis_confirmation(client_db, monde, db_session, annonces):
    r = await _put(client_db, monde)
    assert r.status_code == 409
    assert r.json() == {
        "detail": {
            "code": "CONFIRMATION_REQUISE",
            "message": "Vous ne serez plus responsable du projet. Confirmez la transmission.",
            "nouveau_responsable": {
                "id_utilisateur": str(monde["relecteur"]),
                "login": f"relecteur-{monde['relecteur']}"[:50],
            },
            "roles_ancien_apres": _roles(True, False),
        }
    }
    await _rien_transmis(db_session, monde, annonces)

    r = await _put(client_db, monde, confirme=True)
    assert r.status_code == 200
    corps = r.json()
    assert corps["id_responsable"] == str(monde["relecteur"])
    assert corps["ancien_responsable"]["id_utilisateur"] == str(monde["responsable"])
    assert corps["ancien_responsable"]["est_responsable"] is False
    assert await _responsable(db_session, monde) == monde["relecteur"]


async def test_put_ancien_relecteur_seul_devient_concepteur_et_relecteur(client_db, monde, db_session):
    await _donner_roles(db_session, monde, "responsable", False, True)
    r = await _put(client_db, monde, confirme=True)
    ancien = r.json()["ancien_responsable"]
    assert (ancien["est_concepteur"], ancien["est_relecteur"]) == (True, True)
    assert (await _participations(db_session, monde["projet"]))[monde["responsable"]] == (True, True)


async def test_put_nouveau_garde_ses_roles(client_db, monde, db_session):
    assert (await _put(client_db, monde, confirme=True)).status_code == 200
    assert await _participations(db_session, monde["projet"]) == {
        monde["responsable"]: (True, False),
        monde["relecteur"]: (False, True),
    }


async def test_put_droits_echanges(client_db, monde):
    assert (await _put(client_db, monde, confirme=True)).status_code == 200
    r = await _patch(client_db, monde, "relecteur", _roles(True, True))
    assert r.status_code == 403
    r = await _patch(client_db, monde, "responsable", _roles(True, True), "relecteur")
    assert r.status_code == 200


async def test_put_journal_exact(client_db, monde, db_session):
    assert (await _put(client_db, monde, confirme=True)).status_code == 200
    assert await _evenements(db_session, monde["projet"]) == [
        (
            "CHANGEMENT_ROLES",
            monde["responsable"],
            {
                "ancien_responsable": str(monde["responsable"]),
                "nouveau_responsable": str(monde["relecteur"]),
                "avant": _roles(True, False),
                "apres": _roles(True, False),
            },
        )
    ]
    p = monde["projet"]
    assert await _lire(db_session, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=p) == [(0,)]
    assert await _lire(db_session, "SELECT count(*) FROM operation WHERE id_projet = :p", p=p) == [(0,)]


@pytest.mark.parametrize("en_tetes", EN_TETES_REFUSES)
async def test_put_401(client_db, monde, db_session, annonces, en_tetes):
    url = f"/api/projets/{monde['projet']}/responsable"
    corps = {"id_utilisateur": str(monde["relecteur"]), "confirme_transmission": True}
    assert (await client_db.put(url, json=corps, headers=en_tetes)).status_code == 401
    await _rien_transmis(db_session, monde, annonces)


async def test_put_404_projet(client_db, monde, db_session, annonces):
    r = await _put(client_db, monde, utilisateur="etranger", id_projet=uuid4(), corps={})
    assert r.status_code == 404 and r.json()["detail"] == "Projet introuvable."
    await _rien_transmis(db_session, monde, annonces)


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_put_403_avant_422(client_db, monde, db_session, annonces, utilisateur):
    assert (await _put(client_db, monde, utilisateur=utilisateur, corps={})).status_code == 403
    await _rien_transmis(db_session, monde, annonces)


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"confirme_transmission": True},
        {"id_utilisateur": "pas-un-uuid", "confirme_transmission": True},
        {"id_utilisateur": None},
        {"id_utilisateur": str(uuid4()), "confirme_transmission": "true"},
        {"id_utilisateur": str(uuid4()), "confirme_transmission": 1},
        {"id_utilisateur": str(uuid4()), "confirme_transmission": None},
    ],
)
async def test_put_422_corps(client_db, monde, db_session, annonces, corps):
    r = await _put(client_db, monde, corps=corps)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    await _rien_transmis(db_session, monde, annonces)


@pytest.mark.parametrize("confirme", [None, True])
async def test_put_deja_responsable(client_db, monde, db_session, annonces, confirme):
    r = await _put(client_db, monde, "responsable", confirme)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "DEJA_RESPONSABLE"
    await _rien_transmis(db_session, monde, annonces)


@pytest.mark.parametrize("confirme", [None, True])
@pytest.mark.parametrize("cible", ["etranger", str(uuid4())])
async def test_put_non_participant_avant_409(client_db, monde, db_session, annonces, cible, confirme):
    r = await _put(client_db, monde, cible, confirme)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "NON_PARTICIPANT"
    await _rien_transmis(db_session, monde, annonces)


async def test_put_annule_si_le_journal_echoue(client_db, monde, db_session, annonces, monkeypatch):
    from app.repositories import historique

    await _donner_roles(db_session, monde, "responsable", False, True)
    reel = historique.EvenementJournal
    monkeypatch.setattr(historique, "EvenementJournal", lambda **k: reel(**{**k, "nature": "X" * 41}))

    r = await _put(client_db, monde, confirme=True)

    assert r.status_code == 422
    assert await _responsable(db_session, monde) == monde["responsable"]
    assert (await _participations(db_session, monde["projet"]))[monde["responsable"]] == (False, True)
    assert annonces == []


async def test_put_rien_annonce_si_le_commit_echoue(client_db, monde, annonces, monkeypatch):
    async def echec(_self):
        raise RuntimeError("commit impossible")

    monkeypatch.setattr(AsyncSession, "commit", echec)
    with pytest.raises(RuntimeError):
        await _put(client_db, monde, confirme=True)
    assert annonces == []


async def test_put_annonce_les_deux_participants(client_db, monde, annonces):
    r = await _put(client_db, monde, confirme=True)

    ((id_projet, message),) = annonces
    assert id_projet == monde["projet"] and message["type"] == "responsable_transmis"
    assert message["ancien_responsable"] == r.json()["ancien_responsable"]
    nouveau = message["nouveau_responsable"]
    assert nouveau["id_utilisateur"] == str(monde["relecteur"])
    assert (nouveau["est_concepteur"], nouveau["est_relecteur"], nouveau["est_responsable"]) == (False, True, True)
