"""CU 1.3 · Modifier les rôles d'un participant

Transmission du rôle de responsable. Attendus tirés du § 4.3 du dossier. Le cahier de recette (DRAFTDB-108) n'est pas
disponible : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import canal, en_meme_temps, en_tete, recevoir

pytestmark = pytest.mark.cu("1.3")


def _transmettre(api, projet, cible, *, confirme=None, par=None):
    corps = {"id_utilisateur": str(cible)}
    if confirme is not None:
        corps["confirme_transmission"] = confirme
    return api.put(f"/api/projets/{projet.id}/responsable", json=corps, headers=en_tete(par or projet.responsable))


def _responsable(base, projet):
    return base.valeur("SELECT id_responsable FROM projet WHERE id_projet = :p", p=projet.id)


def _participations(base, projet) -> dict:
    lignes = base.lignes(
        "SELECT id_utilisateur, est_concepteur, est_relecteur FROM participation WHERE id_projet = :p", p=projet.id
    )
    return {x["id_utilisateur"]: (x["est_concepteur"], x["est_relecteur"]) for x in lignes}


def test_extra_confirmation_puis_droits_echanges(api, base, base_url, projet):
    """Sans confirmation : 409 et rien ne change ; confirmée, la transmission échange les droits"""
    avant = _participations(base, projet)
    with canal(base_url, projet.id, projet.concepteur2) as present:
        assert recevoir(present)["type"] == "auth_ok"

        r = _transmettre(api, projet, projet.relecteur)
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert detail["code"] == "CONFIRMATION_REQUISE"
        login = base.valeur("SELECT login FROM utilisateur WHERE id_utilisateur = :u", u=projet.relecteur)
        assert login in detail["nouveau_responsable"].values()
        assert detail["roles_ancien_apres"] == {"est_concepteur": True, "est_relecteur": False}
        assert _responsable(base, projet) == projet.responsable
        assert _participations(base, projet) == avant
        assert base.nb_evenements(projet.id) == 0

        r = _transmettre(api, projet, projet.relecteur, confirme=True)
        assert r.status_code == 200, r.text
        assert r.json()["id_responsable"] == str(projet.relecteur)
        assert r.json()["ancien_responsable"]["id_utilisateur"] == str(projet.responsable)

        # Premier message reçu : le 409 n'avait donc rien annoncé.
        annonce = recevoir(present)
        assert annonce["type"] == "responsable_transmis"
        assert annonce["nouveau_responsable"]["id_utilisateur"] == str(projet.relecteur)
        assert annonce["ancien_responsable"] == r.json()["ancien_responsable"]

    assert _responsable(base, projet) == projet.relecteur
    assert _participations(base, projet) == avant  # l'ancien était déjà concepteur, le nouveau garde ses rôles
    corps = {"est_concepteur": True, "est_relecteur": True}
    url = f"/api/projets/{projet.id}/participants/{projet.concepteur2}"
    assert api.patch(url, json=corps, headers=en_tete(projet.responsable)).status_code == 403
    assert api.patch(url, json=corps, headers=en_tete(projet.relecteur)).status_code == 200
    assert base.valeur(
        "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'CHANGEMENT_ROLES'", p=projet.id
    ) == 2
    assert base.sequence(projet.id) == 0


@pytest.mark.parametrize(
    "cible, par, statut, code",
    [
        ("relecteur", "concepteur2", 403, None),
        ("responsable", "responsable", 422, "DEJA_RESPONSABLE"),
        ("etranger", "responsable", 422, "NON_PARTICIPANT"),
        ("inconnu", "responsable", 422, "NON_PARTICIPANT"),
    ],
    ids=["pas_responsable", "soi_meme", "non_participant", "inconnu"],
)
def test_extra_refus_sans_effet(api, base, projet, cible, par, statut, code):
    """Une transmission refusée ne change rien, même confirmée"""
    r = _transmettre(api, projet, getattr(projet, cible), confirme=True, par=getattr(projet, par))
    assert r.status_code == statut, r.text
    if code:
        assert r.json()["detail"]["code"] == code
    assert _responsable(base, projet) == projet.responsable
    assert base.nb_evenements(projet.id) == 0


def test_extra_corps_invalide(api, base, projet):
    """Un identifiant qui n'est pas un UUID est refusé en 422, avec la liste des champs"""
    r = _transmettre(api, projet, "abc", confirme=True)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list), r.text
    assert _responsable(base, projet) == projet.responsable


def test_extra_non_identifie(api, base, projet):
    """Sans identification, la transmission est refusée en 401"""
    corps = {"id_utilisateur": str(projet.relecteur), "confirme_transmission": True}
    assert api.put(f"/api/projets/{projet.id}/responsable", json=corps).status_code == 401
    assert _responsable(base, projet) == projet.responsable


def test_extra_transmissions_simultanees(base_url, base, projet):
    """Deux transmissions simultanées : une seule réussit, l'autre est refusée en 403"""
    appels = [
        lambda client, cible=cible: _transmettre(client, projet, cible, confirme=True)
        for cible in (projet.concepteur2, projet.relecteur)
    ]
    reponses = en_meme_temps(base_url, appels)
    assert sorted(r.status_code for r in reponses) == [200, 403], [r.text for r in reponses]
    gagnante = next(r for r in reponses if r.status_code == 200)
    assert gagnante.json()["id_responsable"] == str(_responsable(base, projet))
    assert base.nb_evenements(projet.id) == 1
