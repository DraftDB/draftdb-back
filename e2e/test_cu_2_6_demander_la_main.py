"""CU 2.6 · Demander la main

Attendus : cahier des charges (CU 2.6, EX-16, EX-17), dossier de conception (RG-28, RG-29, figure 24). Il n'y a pas
encore de cahier de recette pour ce CU : tous les tests sont « extra ».
"""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import httpx
import pytest

from e2e.conftest import RACINE, SECRET_JWT, _attendre_sante, _env
from e2e.donnees import canal, deux_canaux, diagramme_d1, en_tete, importer, recevoir
from e2e.test_cu_0_0_sante_base_arretee import _port_libre

pytestmark = pytest.mark.cu("2.6")


def _main(api, projet, methode, chemin, qui):
    return api.request(methode, f"/api/projets/{projet.id}/main{chemin}", headers=en_tete(qui))


def _demander(api, projet, qui):
    r = _main(api, projet, "POST", "/demandes", qui)
    assert r.status_code == 201, r.text
    return next((d["id_prise"] for d in r.json()["demandes"] if d["id_utilisateur"] == str(qui)), None)


def _accepter(api, projet, id_prise):
    return _main(api, projet, "POST", f"/demandes/{id_prise}/acceptation", projet.responsable)


def _attendre(socket, *types, delai=5):
    """Les messages reçus jusqu'à ce que chacun de ces types soit arrivé, quel que soit l'ordre."""
    recus = {}
    while not set(types) <= recus.keys():
        message = json.loads(socket.recv(timeout=delai))
        recus[message["type"]] = message
    return recus


def test_extra_demande_acceptee_en_direct(api, base_url, projet):
    """La demande et la réponse du responsable sont vues en direct par toute la séance"""
    with deux_canaux(base_url, projet.id, projet.responsable, projet.concepteur2) as (a, accueil, b):
        assert accueil["main"] == {"detenteur": None, "demandes": []}
        id_prise = _demander(api, projet, projet.concepteur2)
        for socket in (a, b):
            demandes = recevoir(socket)["main"]["demandes"]
            assert [d["id_prise"] for d in demandes] == [id_prise]
        assert _accepter(api, projet, id_prise).status_code == 200
        for socket in (a, b):
            message = recevoir(socket)
            assert message["type"] == "main_modifiee" and message["main"]["demandes"] == []
            assert message["main"]["detenteur"]["id_utilisateur"] == str(projet.concepteur2)
        with canal(base_url, projet.id, projet.relecteur) as c:  # un nouvel arrivant le sait tout de suite
            assert recevoir(c)["main"]["detenteur"]["id_utilisateur"] == str(projet.concepteur2)


def test_extra_demande_refusee(api, base_url, projet):
    """Le demandeur est prévenu du refus, et la main ne change pas"""
    with canal(base_url, projet.id, projet.concepteur2) as socket:
        assert recevoir(socket)["type"] == "auth_ok"
        id_prise = _demander(api, projet, projet.concepteur2)
        assert _main(api, projet, "POST", f"/demandes/{id_prise}/refus", projet.responsable).status_code == 200
        recus = _attendre(socket, "main_refusee")
        assert recus["main_refusee"]["id_utilisateur"] == str(projet.concepteur2)
    assert _demander(api, projet, projet.concepteur2)


def test_extra_seul_le_detenteur_modifie(api, base, base_url, projet, i):
    """RG-29 : pendant une prise de main, le schéma est en lecture seule pour les autres, responsable compris"""
    importer(api, projet.id, projet.responsable, diagramme_d1(i))
    _accepter(api, projet, _demander(api, projet, projet.concepteur2))
    url = f"/api/projets/{projet.id}/disposition"
    corps = {"tables": [{"id": i("t_cli"), "x": 50, "y": 60}]}

    r = api.patch(url, json=corps, headers=en_tete(projet.responsable))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "MAIN_DETENUE"
    assert r.json()["detail"]["detenteur"]["id_utilisateur"] == str(projet.concepteur2)
    assert base.sequence(projet.id) == 1

    assert api.patch(url, json=corps, headers=en_tete(projet.concepteur2)).status_code == 200
    with canal(base_url, projet.id, projet.responsable) as socket:
        recevoir(socket)
        glisser = {"type": "deplacement", "numero_sequence": 2, "tables": [{"id": i("t_cli"), "x": 1, "y": 2}]}
        socket.send(json.dumps(glisser))
        assert recevoir(socket)["code"] == "MAIN_DETENUE"


def test_extra_acceptations_simultanees(api, base, projet):
    """RG-28 : deux acceptations en même temps ne donnent jamais la main à deux personnes"""
    for _ in range(10):
        base.executer("UPDATE participation SET est_concepteur = true WHERE id_projet = :p", p=projet.id)
        prises = [_demander(api, projet, qui) for qui in (projet.concepteur2, projet.relecteur)]
        with ThreadPoolExecutor(2) as fils:
            statuts = [r.status_code for r in fils.map(lambda prise: _accepter(api, projet, prise), prises)]
        assert statuts == [200, 200]
        assert base.valeur(
            "SELECT count(*) FROM prise_de_main WHERE id_projet = :p AND statut = 'EN_COURS'", p=projet.id
        ) == 1
        assert _main(api, projet, "DELETE", "", projet.responsable).status_code == 200


def test_extra_demandes_simultanees_de_la_meme_personne(api, base, projet):
    """Un double clic sur « Demander la main » n'inscrit qu'une demande"""
    with ThreadPoolExecutor(4) as fils:
        reponses = fils.map(lambda _: _main(api, projet, "POST", "/demandes", projet.concepteur2), range(4))
        assert sorted(r.status_code for r in reponses) == [201, 409, 409, 409]
    assert base.valeur("SELECT count(*) FROM prise_de_main WHERE id_projet = :p", p=projet.id) == 1


@contextmanager
def _serveur():
    """Un serveur à part, que le test peut arrêter."""
    port = _port_libre()
    env = os.environ | {
        "POSTGRES_HOST": _env("E2E_PG_HOST", "localhost"),
        "POSTGRES_PORT": _env("E2E_PG_PORT", "5434"),
        "POSTGRES_USER": _env("E2E_PG_USER", "draftdb"),
        "POSTGRES_PASSWORD": _env("E2E_PG_PASSWORD", "draftdb"),
        "POSTGRES_DB": _env("E2E_PG_DB", "draftdb"),
        "JWT_SECRET": SECRET_JWT,
        "COOKIE_SECURE": "false",
    }
    serveur = subprocess.Popen(  # noqa: S603 (commande fixe, sans entrée extérieure)
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=RACINE,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        assert _attendre_sante(url, 30) is None
        yield url
    finally:
        serveur.terminate()
        try:
            serveur.wait(timeout=10)
        except subprocess.TimeoutExpired:
            serveur.kill()


@pytest.mark.skipif("E2E_BASE_URL" in os.environ, reason="le test démarre et arrête ses propres serveurs")
def test_extra_absence_de_30_s_et_redemarrage(base, projet):
    """RG-28 : la main survit à un redémarrage si son détenteur revient, et est libérée après 30 s d'absence"""
    with _serveur() as url, httpx.Client(base_url=url, timeout=30) as api:
        _accepter(api, projet, _demander(api, projet, projet.concepteur2))
    with _serveur() as url, canal(url, projet.id, projet.responsable) as temoin:
        assert recevoir(temoin)["main"]["detenteur"]["id_utilisateur"] == str(projet.concepteur2)
        with canal(url, projet.id, projet.concepteur2) as revenu:
            assert recevoir(revenu)["main"]["detenteur"]["id_utilisateur"] == str(projet.concepteur2)
        depart = time.monotonic()
        recus = _attendre(temoin, "main_liberee", "main_modifiee", delai=40)
        assert 29 <= time.monotonic() - depart <= 35
        assert recus["main_liberee"] == {
            "type": "main_liberee",
            "id_utilisateur": str(projet.concepteur2),
            "motif": "DECONNEXION",
        }
        assert recus["main_modifiee"]["main"]["detenteur"] is None
    assert base.valeur("SELECT motif_fin FROM prise_de_main WHERE id_projet = :p", p=projet.id) == "DECONNEXION"
