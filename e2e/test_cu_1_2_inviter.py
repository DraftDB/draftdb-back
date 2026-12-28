"""CU 1.2 · Inviter un participant

Le cahier de recette (DRAFTDB-104) n'est pas encore disponible : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import cle, en_meme_temps, en_tete, table

pytestmark = pytest.mark.cu("1.2")


def _login(base, id_utilisateur) -> str:
    return base.valeur("SELECT login FROM utilisateur WHERE id_utilisateur = :u", u=id_utilisateur)


def _inviter(api, projet, login, *, concepteur, relecteur, par=None):
    return api.post(
        f"/api/projets/{projet.id}/participants",
        json={"login": login, "est_concepteur": concepteur, "est_relecteur": relecteur},
        headers=en_tete(par or projet.responsable),
    )


def test_extra_invite_concepteur_ouvre_et_modifie(api, base, projet, i):
    """Un invité concepteur ouvre le projet et ajoute une table"""
    url = f"/api/projets/{projet.id}"
    assert api.get(url, headers=en_tete(projet.etranger)).status_code == 403
    r = _inviter(api, projet, _login(base, projet.etranger), concepteur=True, relecteur=False)
    assert r.status_code == 201, r.text
    assert api.get(url, headers=en_tete(projet.etranger)).status_code == 200
    nouvelle = table(i("t_inv"), "invitation", [cle(i("c_inv_id"))])
    r = api.post(f"{url}/tables", json=nouvelle, headers=en_tete(projet.etranger))
    assert r.status_code == 201, r.text
    assert base.tables_actives(projet.id) == {"invitation"}


def test_extra_invite_relecteur_ne_modifie_pas(api, base, projet, i):
    """Un invité relecteur ouvre le projet mais ne peut pas le modifier"""
    r = _inviter(api, projet, _login(base, projet.etranger), concepteur=False, relecteur=True)
    assert r.status_code == 201, r.text
    url = f"/api/projets/{projet.id}"
    assert api.get(url, headers=en_tete(projet.etranger)).status_code == 200
    nouvelle = table(i("t_inv"), "invitation", [cle(i("c_inv_id"))])
    assert api.post(f"{url}/tables", json=nouvelle, headers=en_tete(projet.etranger)).status_code == 403
    assert base.tables_actives(projet.id) == set()


def test_extra_seul_le_responsable_invite(api, base, projet):
    """Un concepteur qui n'est pas le responsable ne peut pas inviter"""
    r = _inviter(api, projet, _login(base, projet.etranger), concepteur=True, relecteur=False, par=projet.concepteur2)
    assert r.status_code == 403, r.text


def test_extra_invitations_simultanees(base_url, base, projet):
    """Deux invitations simultanées de la même personne : une seule réussit"""
    login = _login(base, projet.etranger)
    appel = lambda client: _inviter(client, projet, login, concepteur=True, relecteur=False)  # noqa: E731
    reponses = en_meme_temps(base_url, [appel, appel])
    assert sorted(r.status_code for r in reponses) == [201, 409], [r.text for r in reponses]
    assert base.nb_evenements(projet.id) == 1
