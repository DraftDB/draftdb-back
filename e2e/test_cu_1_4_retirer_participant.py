"""CU 1.4 · Retirer un participant

Attendus tirés du § 4.4 du dossier. Le cahier de recette (DRAFTDB-112) n'est pas disponible : tous les tests sont
« extra ».
"""

import threading
from uuid import uuid4

import pytest
from websockets.exceptions import ConnectionClosed

from e2e.donnees import DELAI_S, canal, en_meme_temps, en_tete, recevoir

pytestmark = pytest.mark.cu("1.4")


def _retirer(api, id_projet, cible, *, par):
    return api.delete(f"/api/projets/{id_projet}/participants/{cible}", headers=en_tete(par))


def _inviter(api, base, id_projet, invite, *, par):
    login = base.valeur("SELECT login FROM utilisateur WHERE id_utilisateur = :u", u=invite)
    corps = {"login": login, "est_concepteur": True, "est_relecteur": False}
    return api.post(f"/api/projets/{id_projet}/participants", json=corps, headers=en_tete(par))


def _participants(base, id_projet) -> set:
    lignes = base.lignes("SELECT id_utilisateur FROM participation WHERE id_projet = :p", p=id_projet)
    return {ligne["id_utilisateur"] for ligne in lignes}


def _retraits(base, id_projet) -> int:
    return base.valeur(
        "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'RETRAIT'", p=id_projet
    )


def _code_de_fermeture(socket) -> int:
    """La connexion doit être fermée sans autre message."""
    with pytest.raises(ConnectionClosed) as erreur:
        socket.recv(timeout=DELAI_S)
    return erreur.value.rcvd.code


def _rien_recu(socket) -> None:
    with pytest.raises(TimeoutError):
        socket.recv(timeout=0.5)


def _entrer(socket, *deja_presents) -> str:
    """Consomme l'accueil du nouveau venu et son annonce aux présents ; renvoie l'identifiant de sa connexion."""
    accueil = recevoir(socket)
    assert accueil["type"] == "auth_ok", accueil
    for present in deja_presents:
        assert recevoir(present)["type"] == "connexion_ouverte"
    return accueil["id_connexion"]


def test_extra_deux_onglets_fermes_et_seance_prevenue(api, base, base_url, projet):
    """Les deux onglets de la personne sont fermés en 4403, les autres sont prévenus, la reconnexion est refusée"""
    base.executer(
        "INSERT INTO prise_de_main (statut, id_projet, id_demandeur) VALUES ('EN_COURS', :p, :u)",  # sans dépendre du CU 2.6
        p=projet.id,
        u=projet.relecteur,
    )
    jeton = en_tete(projet.relecteur)  # émis avant le retrait : les droits ne sont pas dans le jeton
    cible = str(projet.relecteur)
    with canal(base_url, projet.id, projet.concepteur2) as observateur:
        _entrer(observateur)
        with canal(base_url, projet.id, projet.relecteur) as premier:
            un = _entrer(premier, observateur)
            with canal(base_url, projet.id, projet.relecteur) as second:
                deux = _entrer(second, observateur, premier)

                r = _retirer(api, projet.id, projet.relecteur, par=projet.responsable)

                assert r.status_code == 200, r.text
                assert r.json() == {"id_utilisateur": cible, "main_liberee": True}
                for onglet in (premier, second):
                    assert recevoir(onglet) == {
                        "type": "acces_retire",
                        "id_projet": str(projet.id),
                        "id_utilisateur": cible,
                    }
                    assert _code_de_fermeture(onglet) == 4403
                departs = [recevoir(observateur), recevoir(observateur)]
                assert [m["type"] for m in departs] == ["connexion_fermee", "connexion_fermee"]
                assert {m["id_connexion"] for m in departs} == {un, deux}
                assert recevoir(observateur) == {"type": "participant_retire", "id_utilisateur": cible}
                assert recevoir(observateur) == {"type": "main_liberee", "id_utilisateur": cible, "motif": "RETRAIT"}
                assert recevoir(observateur) == {"type": "main_modifiee", "main": {"detenteur": None, "demandes": []}}
                _rien_recu(observateur)

    with canal(base_url, projet.id, projet.relecteur) as retour:
        assert _code_de_fermeture(retour) == 4403
    assert api.get(f"/api/projets/{projet.id}", headers=jeton).status_code == 403
    assert str(projet.id) not in api.get("/api/projets", headers=jeton).text
    assert _participants(base, projet.id) == {projet.responsable, projet.concepteur2}
    assert _retraits(base, projet.id) == 1
    prise = base.ligne("SELECT statut, motif_fin FROM prise_de_main WHERE id_projet = :p", p=projet.id)
    assert prise == {"statut": "TERMINEE", "motif_fin": "RETRAIT"}
    assert base.sequence(projet.id) == 0


def test_extra_onglet_ferme_par_le_client_pendant_le_retrait(api, base_url, projet):
    """Un onglet fermé par son client au moment du retrait n'empêche ni la réponse ni la fermeture de l'autre"""
    with canal(base_url, projet.id, projet.concepteur2) as observateur:
        _entrer(observateur)
        with canal(base_url, projet.id, projet.relecteur) as parti:
            un = _entrer(parti, observateur)
            with canal(base_url, projet.id, projet.relecteur) as reste:
                deux = _entrer(reste, observateur, parti)

                depart = threading.Thread(target=parti.close)
                depart.start()
                r = _retirer(api, projet.id, projet.relecteur, par=projet.responsable)
                depart.join(timeout=DELAI_S)

                assert r.status_code == 200, r.text
                # Selon l'ordre d'arrivée, l'onglet resté a pu apprendre le départ de l'autre avant le retrait.
                message = recevoir(reste)
                if message["type"] == "connexion_fermee":
                    message = recevoir(reste)
                assert message["type"] == "acces_retire"
                assert _code_de_fermeture(reste) == 4403
                departs = [recevoir(observateur), recevoir(observateur)]
                assert {m["id_connexion"] for m in departs} == {un, deux}
                assert recevoir(observateur)["type"] == "participant_retire"
                _rien_recu(observateur)


def test_extra_autre_projet_intact(api, base, base_url, projet):
    """La connexion de la personne sur un autre projet reste ouverte et son accès est conservé"""
    r = api.post("/api/projets", json={"nom": f"Autre e2e {uuid4().hex[:8]}"}, headers=en_tete(projet.responsable))
    assert r.status_code == 201, r.text
    autre = r.json()["id_projet"]
    assert _inviter(api, base, autre, projet.relecteur, par=projet.responsable).status_code == 201

    with canal(base_url, autre, projet.responsable) as temoin:
        _entrer(temoin)
        with canal(base_url, autre, projet.relecteur) as ailleurs:
            _entrer(ailleurs, temoin)

            assert _retirer(api, projet.id, projet.relecteur, par=projet.responsable).status_code == 200

            temoin.send('{"type": "curseur", "x": 1, "y": 2}')
            assert recevoir(ailleurs)["type"] == "curseur"  # premier message : rien du retrait n'est arrivé ici

    assert api.get(f"/api/projets/{autre}", headers=en_tete(projet.relecteur)).status_code == 200


def test_extra_retrait_sans_seance_puis_invitation(api, base, base_url, projet):
    """Sans séance ouverte, le retrait réussit ; réinvitée, la personne se reconnecte"""
    r = _retirer(api, projet.id, projet.relecteur, par=projet.responsable)
    assert r.status_code == 200, r.text
    assert r.json()["main_liberee"] is False

    r = _inviter(api, base, projet.id, projet.relecteur, par=projet.responsable)
    assert r.status_code == 201, r.text

    with canal(base_url, projet.id, projet.relecteur) as retour:
        accueil = recevoir(retour)
    assert accueil["type"] == "auth_ok"
    assert accueil["roles"] == {"est_concepteur": True, "est_relecteur": False, "est_responsable": False}


@pytest.mark.parametrize(
    "cible, par, statut, code",
    [
        ("relecteur", "concepteur2", 403, None),
        ("relecteur", "etranger", 403, None),
        ("responsable", "responsable", 409, "RESPONSABLE_NON_RETIRABLE"),
        ("etranger", "responsable", 404, "PARTICIPANT_INTROUVABLE"),
        ("inconnu", "responsable", 404, "PARTICIPANT_INTROUVABLE"),
    ],
    ids=["pas_responsable", "hors_projet", "responsable_lui_meme", "non_participant", "inconnu"],
)
def test_extra_refus_sans_effet(api, base, base_url, projet, cible, par, statut, code):
    """Un retrait refusé ne change rien et n'annonce rien"""
    with canal(base_url, projet.id, projet.relecteur) as present:
        _entrer(present)

        r = _retirer(api, projet.id, getattr(projet, cible), par=getattr(projet, par))

        assert r.status_code == statut, r.text
        if code:
            assert r.json()["detail"]["code"] == code
        _rien_recu(present)
    assert _participants(base, projet.id) == {projet.responsable, projet.concepteur2, projet.relecteur}
    assert base.nb_evenements(projet.id) == 0


def test_extra_identification_et_identifiant(api, base, projet):
    """Sans identification : 401 ; un identifiant qui n'est pas un UUID : 422"""
    assert api.delete(f"/api/projets/{projet.id}/participants/{projet.relecteur}").status_code == 401
    r = _retirer(api, projet.id, "abc", par=projet.responsable)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list), r.text
    assert projet.relecteur in _participants(base, projet.id)


def test_extra_retrait_et_transmission_simultanes(base_url, base, projet):
    """Retrait et transmission simultanés vers la même personne : le responsable garde toujours sa participation"""
    transmission = {"id_utilisateur": str(projet.relecteur), "confirme_transmission": True}
    reponses = en_meme_temps(
        base_url,
        [
            lambda client: _retirer(client, projet.id, projet.relecteur, par=projet.responsable),
            lambda client: client.put(
                f"/api/projets/{projet.id}/responsable", json=transmission, headers=en_tete(projet.responsable)
            ),
        ],
    )

    statuts = [r.status_code for r in reponses]
    assert statuts in ([403, 200], [200, 422]), [r.text for r in reponses]  # [retrait, transmission]
    responsable = base.valeur("SELECT id_responsable FROM projet WHERE id_projet = :p", p=projet.id)
    assert responsable == (projet.relecteur if statuts == [403, 200] else projet.responsable)
    assert responsable in _participants(base, projet.id)


def test_extra_retraits_simultanes(base_url, base, projet):
    """Deux retraits simultanés de la même personne : un seul réussit, un seul événement au journal"""
    appel = lambda client: _retirer(client, projet.id, projet.relecteur, par=projet.responsable)  # noqa: E731

    reponses = en_meme_temps(base_url, [appel, appel])

    assert sorted(r.status_code for r in reponses) == [200, 404], [r.text for r in reponses]
    assert _retraits(base, projet.id) == 1
