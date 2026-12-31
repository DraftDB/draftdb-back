"""CU 3.7 · Exporter le schéma en SQL

Pas de cahier de recette pour ce cas : les attendus viennent du cahier des charges (§ 3.4.7) et des règles RG-21, RG-22
et RG-30. Route : POST /api/projets/{id_projet}/scripts/creation, corps {dialecte, id_version facultatif} (contrat, § 3.24).
"""

import pytest

from e2e.donnees import diagramme_p1, en_tete, importer, ouvrir

pytestmark = pytest.mark.cu("3.7")


@pytest.fixture
def p1(api, projet, i):
    importer(api, projet.id, projet.responsable, diagramme_p1(i))
    return projet


def _exporter(api, projet, utilisateur=None, **corps):
    return api.post(
        f"/api/projets/{projet.id}/scripts/creation",
        json={"dialecte": "postgresql", **corps},
        headers=en_tete(utilisateur or projet.responsable),
    )


@pytest.mark.parametrize("dialecte", ["postgresql", "mysql"])
def test_extra_exporter_l_etat_courant(api, base, p1, dialecte):
    """Exporter l'état courant : version automatique, script conservé, journal, schéma inchangé

    Référence : CU 3.7, RG-22, RG-30.
    """
    avant = ouvrir(api, p1.id, p1.responsable)

    r = _exporter(api, p1, dialecte=dialecte)

    assert r.status_code == 201, r.text
    script = r.json()
    assert (script["nature"], script["dialecte"]) == ("CREATION", dialecte)
    assert script["contenu"].count("CREATE TABLE") == len(avant["diagramme"]["tables"])
    assert ouvrir(api, p1.id, p1.responsable) == avant
    assert base.valeur("SELECT nature FROM version WHERE id_projet = :p", p=p1.id) == "AUTOMATIQUE"
    conserve = base.valeur("SELECT contenu FROM script_sql WHERE id_script = :s", s=script["id_script"])
    assert conserve == script["contenu"]
    requete = "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'EXPORT'"
    assert base.valeur(requete, p=p1.id) == 1


def test_extra_meme_schema_meme_script(api, p1):
    """La génération est déterministe : même schéma, même SGBD, même script"""
    assert _exporter(api, p1).json()["contenu"] == _exporter(api, p1).json()["contenu"]


def test_extra_reserve_au_responsable(api, p1):
    """Seul le responsable exporte (RG-21)"""
    assert _exporter(api, p1, p1.relecteur).status_code == 403
    assert _exporter(api, p1, p1.etranger).status_code == 403


def test_extra_schema_vide(api, base, projet):
    """Un schéma vide n'est pas exporté, et rien n'est écrit"""
    r = _exporter(api, projet)
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "SCHEMA_VIDE")
    assert base.valeur("SELECT count(*) FROM version WHERE id_projet = :p", p=projet.id) == 0
