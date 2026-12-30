"""CU 2.7 · Rendre la main

Attendus : cahier des charges (CU 2.7), dossier de conception (RG-28, figure 24). Il n'y a pas encore de cahier de
recette pour ce CU : tous les tests sont « extra ».
"""

import pytest

from e2e.donnees import canal, recevoir
from e2e.test_cu_2_6_demander_la_main import _accepter, _attendre, _demander, _main

pytestmark = pytest.mark.cu("2.7")


@pytest.mark.parametrize(("qui", "motif"), [("concepteur2", "RENDUE"), ("responsable", "RETIREE")])
def test_extra_rendre_ou_retirer(api, base, base_url, projet, qui, motif):
    """Le détenteur rend la main ou le responsable la retire : la séance l'apprend avec le motif"""
    _accepter(api, projet, _demander(api, projet, projet.concepteur2))
    with canal(base_url, projet.id, projet.relecteur) as socket:
        assert recevoir(socket)["main"]["detenteur"]["id_utilisateur"] == str(projet.concepteur2)
        assert _main(api, projet, "DELETE", "", getattr(projet, qui)).status_code == 200
        recus = _attendre(socket, "main_liberee", "main_modifiee")
        assert recus["main_liberee"]["motif"] == motif
        assert recus["main_modifiee"]["main"]["detenteur"] is None
    prise = base.ligne("SELECT statut, motif_fin FROM prise_de_main WHERE id_projet = :p", p=projet.id)
    assert prise == {"statut": "TERMINEE", "motif_fin": motif}


def test_extra_un_autre_concepteur_ne_retire_pas_la_main(api, projet):
    """Un concepteur qui n'a pas la main et n'est pas responsable ne peut pas la libérer (403)"""
    _demander(api, projet, projet.responsable)
    assert _main(api, projet, "DELETE", "", projet.concepteur2).status_code == 403
