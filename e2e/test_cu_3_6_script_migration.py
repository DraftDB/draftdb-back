"""CU 3.6 · Générer le script de migration

Pas de cahier de recette pour ce cas : les attendus viennent du cahier des charges (§ 3.4.6, EX-03, EX-04, EX-15) et des
règles RG-21 à RG-23. Route : POST /api/projets/{id_projet}/scripts/migration (contrat, § 3.27).
"""

import pytest

from e2e.donnees import diagramme_p1, en_tete, importer, ouvrir, supprimer_table
from e2e.test_cu_3_4_soumettre_version import creer_version, soumettre

pytestmark = pytest.mark.cu("3.6")


@pytest.fixture
def versions(api, projet, i):
    """V1 : le projet P1 des cahiers. V2, en attente : une table sans relation entrante en moins."""
    importer(api, projet.id, projet.responsable, diagramme_p1(i))
    v1 = creer_version(api, projet, "V1")
    diagramme = ouvrir(api, projet.id, projet.responsable)["diagramme"]
    visees = {r["targetTableId"] for r in diagramme["relationships"]} | {
        r["sourceTableId"] for r in diagramme["relationships"]
    }
    seule = next(t["id"] for t in diagramme["tables"] if t["id"] not in visees)
    supprimer_table(api, projet.id, projet.concepteur2, seule)
    v2 = creer_version(api, projet, "V2")
    assert soumettre(api, projet, v2, projet.concepteur2).status_code == 200
    return v1, v2, seule


def _approuver(api, projet, id_version):
    r = api.post(
        f"/api/projets/{projet.id}/versions/{id_version}/decision",
        json={"verdict": "APPROUVEE"},
        headers=en_tete(projet.relecteur),
    )
    assert r.status_code == 201, r.text


def _migrer(api, projet, versions, utilisateur=None, **corps):
    return api.post(
        f"/api/projets/{projet.id}/scripts/migration",
        json={"dialecte": "mysql", "id_version_depart": versions[0], "id_version_arrivee": versions[1], **corps},
        headers=en_tete(utilisateur or projet.responsable),
    )


def _nb_scripts(base, projet) -> int:
    return base.valeur(
        "SELECT count(*) FROM script_sql s JOIN version v ON v.id_version = s.id_version_arrivee WHERE v.id_projet = :p",
        p=projet.id,
    )


def test_extra_seulement_vers_une_version_approuvee(api, base, projet, versions):
    """La version d'arrivée doit être approuvée (EX-15, RG-21)"""
    r = _migrer(api, projet, versions, pertes_confirmees=True)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "VERSION_NON_APPROUVEE")
    assert _nb_scripts(base, projet) == 0


@pytest.mark.parametrize("dialecte", ["mysql", "postgresql"])
def test_extra_pertes_signalees_puis_confirmees(api, base, projet, versions, dialecte):
    """Les pertes sont listées sans rien écrire ; confirmées, le script est produit et conservé (EX-04, RG-22, RG-23)"""
    _approuver(api, projet, versions[1])

    r = _migrer(api, projet, versions, dialecte=dialecte)
    assert r.status_code == 409, r.text
    pertes = r.json()["detail"]["pertes"]
    assert [(p["code"], p["id_element"]) for p in pertes] == [("TABLE_SUPPRIMEE", versions[2])]
    assert _nb_scripts(base, projet) == 0

    r = _migrer(api, projet, versions, dialecte=dialecte, pertes_confirmees=True)
    assert r.status_code == 201, r.text
    script = r.json()
    assert (script["nature"], script["pertes"]) == ("MIGRATION", pertes)
    assert "DROP TABLE" in script["contenu"]
    conserve = base.valeur("SELECT contenu FROM script_sql WHERE id_script = :s", s=script["id_script"])
    assert conserve == script["contenu"]


def test_extra_reserve_au_responsable(api, projet, versions):
    """Seul le responsable génère un script (RG-21)"""
    _approuver(api, projet, versions[1])
    assert _migrer(api, projet, versions, projet.relecteur, pertes_confirmees=True).status_code == 403
    assert _migrer(api, projet, versions, projet.etranger, pertes_confirmees=True).status_code == 403
