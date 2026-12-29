"""CU 1.2 · Inviter un participant

Canal temps réel (WebSocket). Le cahier de recette (DRAFTDB-104) n'est pas encore disponible : tous les tests sont
« extra ».
"""

import json
from contextlib import ExitStack
from uuid import uuid4

import pytest
from websockets.exceptions import ConnectionClosed, InvalidStatus

from e2e.donnees import DELAI_S, canal, en_tete, jeton_de, recevoir

pytestmark = pytest.mark.cu("1.2")

def code_de_fermeture(socket) -> int:
    with pytest.raises(ConnectionClosed) as erreur:
        socket.recv(timeout=DELAI_S)
    return erreur.value.rcvd.code


@pytest.mark.parametrize(
    "premier_message",
    [
        None,  # rien : fermeture après le délai de 5 s
        "pas du JSON",
        '{"type": "presence"}',
        '{"type": "auth"}',
        '{"type": "auth", "jeton_acces": "pas-un-jwt"}',
        json.dumps({"type": "auth", "jeton_acces": jeton_de(uuid4())}),  # signé avec un autre secret
    ],
    ids=["absent", "pas_json", "autre_type", "sans_jeton", "jeton_illisible", "mauvaise_signature"],
)
def test_extra_fermeture_4401(base_url, projet, premier_message):
    """Sans identification valide, le canal est fermé en 4401"""
    with canal(base_url, projet.id) as socket:
        if premier_message is not None:
            socket.send(premier_message)
        assert code_de_fermeture(socket) == 4401


def test_extra_identifiant_seul_refuse(base_url, projet):
    """Annoncer l'identifiant d'un participant sans son JWT ne suffit pas : le canal est fermé en 4401"""
    with canal(base_url, projet.id) as socket:
        socket.send(json.dumps({"type": "auth", "id_utilisateur": str(projet.responsable)}))
        assert code_de_fermeture(socket) == 4401


def test_extra_fermeture_4404(base_url, projet):
    """Projet inexistant : le canal est fermé en 4404"""
    with canal(base_url, uuid4(), projet.responsable) as socket:
        assert code_de_fermeture(socket) == 4404


def test_extra_fermeture_4403(base_url, projet):
    """Un utilisateur qui ne participe pas au projet : le canal est fermé en 4403"""
    with canal(base_url, projet.id, projet.etranger) as socket:
        assert code_de_fermeture(socket) == 4403


def test_extra_identifiant_de_projet_invalide(base_url):
    """Un identifiant de projet qui n'est pas un UUID est refusé avant l'ouverture"""
    with pytest.raises(InvalidStatus), canal(base_url, "abc"):
        pass


def test_extra_deux_clients_se_voient_arriver_et_partir(base_url, projet):
    """Deux participants connectés se voient arriver et partir"""
    with canal(base_url, projet.id, projet.responsable) as premier:
        accueil = recevoir(premier)
        assert accueil["type"] == "auth_ok" and accueil["numero_sequence"] == 0
        assert accueil["roles"] == {"est_concepteur": True, "est_relecteur": False, "est_responsable": True}
        assert [c["id_connexion"] for c in accueil["connectes"]] == [accueil["id_connexion"]]

        with canal(base_url, projet.id, projet.relecteur) as second:
            accueil2 = recevoir(second)
            assert {c["id_utilisateur"] for c in accueil2["connectes"]} == {
                str(projet.responsable),
                str(projet.relecteur),
            }
            arrivee = recevoir(premier)
            assert arrivee["type"] == "connexion_ouverte"
            assert arrivee["connexion"]["id_connexion"] == accueil2["id_connexion"]
            assert arrivee["connexion"]["id_utilisateur"] == str(projet.relecteur)
            assert arrivee["connexion"]["est_relecteur"] is True and arrivee["connexion"]["id_element"] is None

        assert recevoir(premier) == {"type": "connexion_fermee", "id_connexion": accueil2["id_connexion"]}


def test_extra_invitation_annoncee_puis_invite_connecte(api, base, base_url, projet):
    """Les connectés apprennent l'invitation, et l'invité peut ensuite se connecter"""
    login = base.valeur("SELECT login FROM utilisateur WHERE id_utilisateur = :u", u=projet.etranger)
    with canal(base_url, projet.id, projet.concepteur2) as present:
        assert recevoir(present)["type"] == "auth_ok"
        r = api.post(
            f"/api/projets/{projet.id}/participants",
            json={"login": login, "est_concepteur": True, "est_relecteur": False},
            headers=en_tete(projet.responsable),
        )
        assert r.status_code == 201, r.text
        assert recevoir(present) == {"type": "participant_ajoute", "participant": r.json()}
        with canal(base_url, projet.id, projet.etranger) as invite:
            assert recevoir(invite)["type"] == "auth_ok"
            assert recevoir(present)["type"] == "connexion_ouverte"


def test_extra_les_sockets_ne_retiennent_pas_le_pool(api, base_url, projet):
    """Avec 20 canaux ouverts, l'ouverture du projet répond toujours (pool de 15 connexions)"""
    with ExitStack() as ouverts:
        for _ in range(20):
            socket = ouverts.enter_context(canal(base_url, projet.id, projet.responsable))
            assert recevoir(socket)["type"] == "auth_ok"
        r = api.get(f"/api/projets/{projet.id}", headers=en_tete(projet.responsable), timeout=DELAI_S)
        assert r.status_code == 200
