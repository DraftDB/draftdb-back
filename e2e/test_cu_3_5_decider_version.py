"""CU 3.5 · Approuver ou refuser une version

Attendus : cahier des charges (§ 3.4.5, EX-15) et dossier de conception V1.6 (matrice des droits, RG-20, figure 24). Il
n'y a pas encore de cahier de recette pour ce CU : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import deux_canaux, en_meme_temps, en_tete, recevoir
from e2e.test_cu_3_4_soumettre_version import creer_version, lister, nb_evenements, soumettre

pytestmark = pytest.mark.cu("3.5")

MOTIF = "La table client n'a pas de clé primaire."


def _soumise(api, projet, nom="V1") -> str:
    id_version = creer_version(api, projet, nom)
    assert soumettre(api, projet, id_version, projet.concepteur2).status_code == 200
    return id_version


def _decider(api, projet, id_version, qui, verdict="APPROUVEE", **motif):
    return api.post(
        f"/api/projets/{projet.id}/versions/{id_version}/decision",
        json={"verdict": verdict, **motif},
        headers=en_tete(qui),
    )


def _nb_decisions(base, id_version) -> int:
    return base.valeur("SELECT count(*) FROM decision WHERE id_version = :v", v=id_version)


@pytest.mark.parametrize(("verdict", "motif"), [("APPROUVEE", None), ("REFUSEE", MOTIF)])
def test_extra_decision_tracee_et_annoncee(api, base, base_url, projet, verdict, motif):
    """La décision garde le relecteur, la date et le motif, et la séance l'apprend en direct"""
    id_version = _soumise(api, projet)
    with deux_canaux(base_url, projet.id, projet.concepteur2, projet.relecteur) as (concepteur, _, relecteur):
        r = _decider(api, projet, id_version, projet.relecteur, verdict, motif=motif)
        assert r.status_code == 201, r.text
        for socket in (concepteur, relecteur):
            assert recevoir(socket) == {"type": "version", "version": r.json()}
    assert r.json()["statut"] == verdict
    decision = r.json()["decision"]
    assert (decision["verdict"], decision["motif"]) == (verdict, motif)
    assert decision["id_relecteur"] == str(projet.relecteur) and decision["relecteur"] and decision["date_decision"]
    assert lister(api, projet, projet.responsable) == [r.json()]
    assert nb_evenements(base, projet, "DECISION") == 1


def test_extra_un_refus_exige_un_motif(api, base, projet):
    """Un refus sans motif, ou fait d'espaces, est refusé (422) et la version reste en attente"""
    id_version = _soumise(api, projet)
    for motif in ({}, {"motif": "   "}):
        assert _decider(api, projet, id_version, projet.relecteur, "REFUSEE", **motif).status_code == 422
    assert lister(api, projet, projet.relecteur)[0]["statut"] == "EN_ATTENTE"
    assert _nb_decisions(base, id_version) == 0


def test_extra_une_decision_ne_se_modifie_pas(api, projet):
    """Une version décidée ne se décide ni ne se soumet de nouveau (409), un brouillon ne se décide pas"""
    id_version = _soumise(api, projet)
    decidee = _decider(api, projet, id_version, projet.relecteur, "REFUSEE", motif=MOTIF).json()
    brouillon = creer_version(api, projet, "V2")
    for r in (
        _decider(api, projet, id_version, projet.relecteur),
        soumettre(api, projet, id_version, projet.concepteur2),
        _decider(api, projet, brouillon, projet.relecteur),
    ):
        assert r.status_code == 409 and r.json()["detail"]["code"] == "STATUT_INVALIDE"
    assert decidee in lister(api, projet, projet.relecteur)


def test_extra_droits(api, base, projet):
    """Seul un relecteur décide : 403 pour le responsable, un concepteur et un étranger, 401 sans compte"""
    id_version = _soumise(api, projet)
    refus = ((projet.responsable, 403), (projet.concepteur2, 403), (projet.etranger, 403), (projet.inconnu, 401))
    for qui, code in refus:
        assert _decider(api, projet, id_version, qui).status_code == code
    assert _decider(api, projet, projet.inconnu, projet.relecteur).status_code == 404
    assert _nb_decisions(base, id_version) == 0


def test_extra_decisions_simultanees(api, base, base_url, projet):
    """Deux relecteurs décident en même temps, l'un pour, l'autre contre : une seule décision passe (10 essais)"""
    base.executer(
        "UPDATE participation SET est_relecteur = true WHERE id_projet = :p AND id_utilisateur = :u",
        p=projet.id,
        u=projet.concepteur2,
    )
    for essai in range(10):
        id_version = _soumise(api, projet, f"V{essai}")
        reponses = en_meme_temps(
            base_url,
            [
                lambda c, v=id_version: _decider(c, projet, v, projet.relecteur),
                lambda c, v=id_version: _decider(c, projet, v, projet.concepteur2, "REFUSEE", motif=MOTIF),
            ],
        )
        assert sorted(r.status_code for r in reponses) == [201, 409]
        gagnante = next(r for r in reponses if r.status_code == 201).json()
        assert next(v for v in lister(api, projet, projet.relecteur) if v["id_version"] == id_version) == gagnante
        assert _nb_decisions(base, id_version) == 1
    assert nb_evenements(base, projet, "DECISION") == 10
