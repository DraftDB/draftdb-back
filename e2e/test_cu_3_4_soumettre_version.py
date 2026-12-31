"""CU 3.4 · Soumettre une version à approbation

Attendus : cahier des charges (§ 3.4.4) et dossier de conception V1.6 (matrice des droits, RG-19, figure 24). Il n'y a
pas encore de cahier de recette pour ce CU : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import deux_canaux, en_meme_temps, en_tete, recevoir

pytestmark = pytest.mark.cu("3.4")


def creer_version(api, projet, nom="V1") -> str:
    r = api.post(
        f"/api/projets/{projet.id}/versions",
        json={"nom": nom, "description": "À relire"},
        headers=en_tete(projet.responsable),
    )
    assert r.status_code == 201, r.text
    return r.json()["id_version"]


def soumettre(api, projet, id_version, qui):
    return api.post(f"/api/projets/{projet.id}/versions/{id_version}/soumission", headers=en_tete(qui))


def lister(api, projet, qui) -> list[dict]:
    r = api.get(f"/api/projets/{projet.id}/versions", headers=en_tete(qui))
    assert r.status_code == 200, r.text
    return r.json()


def nb_evenements(base, projet, nature) -> int:
    return base.valeur(
        "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = :n", p=projet.id, n=nature
    )


def test_extra_soumission_signalee_en_direct(api, base, base_url, projet):
    """Un concepteur soumet : la version est en attente dans l'historique et la séance est prévenue"""
    id_version = creer_version(api, projet)
    with deux_canaux(base_url, projet.id, projet.relecteur, projet.concepteur2) as (relecteur, _, auteur):
        r = soumettre(api, projet, id_version, projet.concepteur2)
        assert r.status_code == 200, r.text
        for socket in (relecteur, auteur):
            assert recevoir(socket) == {"type": "version", "version": r.json()}
    assert r.json()["statut"] == "EN_ATTENTE"
    assert r.json()["id_soumetteur"] == str(projet.concepteur2)
    assert lister(api, projet, projet.relecteur) == [r.json()]
    assert nb_evenements(base, projet, "SOUMISSION") == 1


def test_extra_seul_un_brouillon_se_soumet(api, base, projet):
    """Une version déjà soumise ne l'est pas une seconde fois (409)"""
    id_version = creer_version(api, projet)
    assert soumettre(api, projet, id_version, projet.responsable).status_code == 200
    r = soumettre(api, projet, id_version, projet.concepteur2)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "STATUT_INVALIDE"
    assert nb_evenements(base, projet, "SOUMISSION") == 1


def test_extra_il_faut_un_relecteur(api, base, projet):
    """Sans relecteur dans le projet, la soumission est refusée et la version reste au brouillon"""
    id_version = creer_version(api, projet)
    base.executer(
        "UPDATE participation SET est_relecteur = false, est_concepteur = true WHERE id_projet = :p", p=projet.id
    )
    r = soumettre(api, projet, id_version, projet.concepteur2)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "AUCUN_RELECTEUR"
    assert lister(api, projet, projet.responsable)[0]["statut"] == "BROUILLON"


def test_extra_droits(api, projet):
    """Seul un concepteur soumet : 403 pour le relecteur et l'étranger, 401 sans compte"""
    id_version = creer_version(api, projet)
    for qui, code in ((projet.relecteur, 403), (projet.etranger, 403), (projet.inconnu, 401)):
        assert soumettre(api, projet, id_version, qui).status_code == code
    assert soumettre(api, projet, projet.inconnu, projet.concepteur2).status_code == 404


def test_extra_soumissions_simultanees(api, base, base_url, projet):
    """Deux concepteurs soumettent en même temps : une seule soumission est inscrite"""
    id_version = creer_version(api, projet)
    reponses = en_meme_temps(
        base_url,
        [lambda c, qui=qui: soumettre(c, projet, id_version, qui) for qui in (projet.responsable, projet.concepteur2)],
    )
    assert sorted(r.status_code for r in reponses) == [200, 409]
    assert nb_evenements(base, projet, "SOUMISSION") == 1
