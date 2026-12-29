"""CU 1.3 · Modifier les rôles d'un participant

Attendus tirés du § 4.3 du dossier. Le cahier de recette (DRAFTDB-108) n'est pas disponible : tous les tests sont
« extra ».
"""

import json

import pytest

from e2e.donnees import canal, cle, deux_canaux, en_tete, recevoir, table

pytestmark = pytest.mark.cu("1.3")


def _roles(concepteur, relecteur):
    return {"est_concepteur": concepteur, "est_relecteur": relecteur}


def _modifier(api, projet, cible, corps, *, par=None):
    return api.patch(
        f"/api/projets/{projet.id}/participants/{cible}",
        json=corps,
        headers=en_tete(par or projet.responsable),
    )


def _participation(base, projet, id_utilisateur) -> tuple:
    ligne = base.ligne(
        "SELECT est_concepteur, est_relecteur FROM participation WHERE id_projet = :p AND id_utilisateur = :u",
        p=projet.id,
        u=id_utilisateur,
    )
    return ligne["est_concepteur"], ligne["est_relecteur"]


def _prise(base, projet, id_utilisateur, statut):
    """Aucune route ne crée encore de prise de main (CU 2.6)."""
    base.executer(
        "INSERT INTO prise_de_main (statut, id_projet, id_demandeur) VALUES (:s, :p, :u)",
        s=statut,
        p=projet.id,
        u=id_utilisateur,
    )


def _prises(base, projet) -> dict:
    lignes = base.lignes("SELECT statut, motif_fin, date_fin FROM prise_de_main WHERE id_projet = :p", p=projet.id)
    return {ligne["statut"]: (ligne["motif_fin"], ligne["date_fin"] is not None) for ligne in lignes}


def test_extra_perte_du_role_effet_immediat(api, base, projet, i):
    """Un concepteur qui perd son rôle ne peut plus ajouter de table, avec le même jeton"""
    jeton = en_tete(projet.concepteur2)
    url = f"/api/projets/{projet.id}/tables"
    premiere = table(i("t_un"), "premiere", [cle(i("c_un"))])
    seconde = table(i("t_deux"), "seconde", [cle(i("c_deux"))])
    assert api.post(url, json=premiere, headers=jeton).status_code == 201

    r = _modifier(api, projet, projet.concepteur2, _roles(False, True))
    assert r.status_code == 200, r.text
    assert r.json()["participant"]["id_utilisateur"] == str(projet.concepteur2)
    assert r.json()["main_liberee"] is False

    assert api.post(url, json=seconde, headers=jeton).status_code == 403
    assert base.tables_actives(projet.id) == {"premiere"}
    assert _participation(base, projet, projet.concepteur2) == (False, True)
    assert base.valeur(
        "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'CHANGEMENT_ROLES'", p=projet.id
    ) == 1
    assert base.sequence(projet.id) == 1  # seul l'ajout de la première table l'a fait avancer


def test_extra_perte_du_role_termine_la_main(api, base, projet):
    """La perte du rôle de concepteur termine la prise de main (RETIREE) et annule la demande"""
    _prise(base, projet, projet.concepteur2, "EN_COURS")
    _prise(base, projet, projet.concepteur2, "DEMANDEE")

    r = _modifier(api, projet, projet.concepteur2, _roles(False, True))

    assert r.status_code == 200, r.text
    assert r.json()["main_liberee"] is True
    assert _prises(base, projet) == {"TERMINEE": ("RETIREE", True), "ANNULEE": (None, False)}


@pytest.mark.parametrize(
    "cible, corps, par, statut, code",
    [
        ("relecteur", _roles(True, True), "concepteur2", 403, None),
        ("relecteur", {"est_concepteur": True}, "responsable", 422, None),
        ("relecteur", _roles("oui", True), "responsable", 422, None),
        ("relecteur", _roles(False, False), "responsable", 422, "AUCUN_ROLE"),
        ("etranger", _roles(True, True), "responsable", 404, "PARTICIPANT_INTROUVABLE"),
        ("inconnu", _roles(True, True), "responsable", 404, "PARTICIPANT_INTROUVABLE"),
    ],
    ids=["pas_responsable", "role_absent", "role_non_booleen", "aucun_role", "non_participant", "inconnu"],
)
def test_extra_refus_sans_effet(api, base, projet, cible, corps, par, statut, code):
    """Une modification refusée ne change rien"""
    r = _modifier(api, projet, getattr(projet, cible), corps, par=getattr(projet, par))
    assert r.status_code == statut, r.text
    if code:
        assert r.json()["detail"]["code"] == code
    assert _participation(base, projet, projet.relecteur) == (False, True)
    assert base.nb_evenements(projet.id) == 0


def test_extra_non_identifie(api, base, projet):
    """Sans identification, la modification est refusée en 401"""
    r = api.patch(f"/api/projets/{projet.id}/participants/{projet.relecteur}", json=_roles(True, True))
    assert r.status_code == 401
    assert _participation(base, projet, projet.relecteur) == (False, True)


def test_extra_la_seance_est_prevenue(api, base, base_url, projet):
    """Un autre client connecté reçoit les nouveaux rôles puis la libération de la main"""
    _prise(base, projet, projet.concepteur2, "EN_COURS")
    with canal(base_url, projet.id, projet.relecteur) as present:
        assert recevoir(present)["type"] == "auth_ok"

        r = _modifier(api, projet, projet.concepteur2, _roles(False, True))

        assert r.status_code == 200, r.text
        assert recevoir(present) == {"type": "roles_modifies", "participant": r.json()["participant"]}
        assert recevoir(present) == {
            "type": "main_liberee",
            "id_utilisateur": str(projet.concepteur2),
            "motif": "RETIREE",
        }


def test_extra_deux_onglets_perdent_le_role(api, base_url, projet):
    """Une personne avec deux onglets ne peut plus déplacer de table sur aucun des deux"""
    deplacement = {"type": "deplacement", "numero_sequence": 0, "tables": [{"id": "t", "x": 1, "y": 2}]}
    with deux_canaux(base_url, projet.id, projet.relecteur, projet.concepteur2) as (observateur, _, premier):
        with canal(base_url, projet.id, projet.concepteur2) as second:
            assert recevoir(second)["type"] == "auth_ok"
            for socket in (observateur, premier):
                assert recevoir(socket)["type"] == "connexion_ouverte"

            assert _modifier(api, projet, projet.concepteur2, _roles(False, True)).status_code == 200
            for socket in (observateur, premier, second):
                assert recevoir(socket)["type"] == "roles_modifies"

            for onglet in (premier, second):
                onglet.send(json.dumps(deplacement))
                assert recevoir(onglet)["code"] == "DROIT_INSUFFISANT"
            premier.send(json.dumps({"type": "curseur", "x": 1, "y": 2}))
            assert recevoir(observateur)["type"] == "curseur"  # aucun déplacement n'a été relayé avant
