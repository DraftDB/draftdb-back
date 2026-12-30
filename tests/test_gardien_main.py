"""Libération automatique de la main (RG-28) : horloge simulée, vraie base PostgreSQL."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from app.repositories import Depots
from app.services import temps_reel
from app.services.gardien_main import GardienMain
from app.services.temps_reel import GestionnaireSeances
from tests.test_prise_de_main import atelier  # noqa: F401 (fixture)
from tests.test_roles import _prise, _prises
from tests.test_temps_reel import SocketFactice, _entrer, _laisser_tourner

pytestmark = pytest.mark.integration


class Fabrique:
    """Rend les dépôts de la transaction du test ; `en_panne` simule une base arrêtée."""

    def __init__(self, db):
        self._db = db
        self.en_panne = False

    @asynccontextmanager
    async def ouvrir(self):
        if self.en_panne:
            raise OSError("base arrêtée")
        yield Depots(self._db)

    ecrire = ouvrir


@pytest.fixture
def temps(monkeypatch):
    instant = [1000.0]
    monkeypatch.setattr(temps_reel, "horloge", lambda: instant[0])
    return instant


@pytest.fixture
def fabrique(db_session):
    return Fabrique(db_session)


@pytest.fixture
def gardien(fabrique):
    gardien = GardienMain(GestionnaireSeances())
    gardien.fabrique = fabrique
    return gardien


def _connecter(gardien, monde, nom="relecteur"):
    socket = SocketFactice()
    return _entrer(gardien.seances, monde["projet"], socket, login=nom, id_utilisateur=monde[nom]), socket


async def test_main_liberee_apres_30_s_d_absence(gardien, atelier, db_session, temps):
    projet = atelier["projet"]
    await _prise(db_session, projet, atelier["relecteur"], "EN_COURS")
    connexion, _ = _connecter(gardien, atelier)
    _, temoin = _connecter(gardien, atelier, "responsable")
    await gardien.actualiser(projet)
    gardien.seances.quitter(projet, connexion)

    temps[0] += 29.9
    await gardien.tour()
    assert await _prises(db_session, projet) == [("EN_COURS", None)]
    temps[0] += 0.1
    await gardien.tour()
    await _laisser_tourner()

    assert await _prises(db_session, projet) == [("TERMINEE", "DECONNEXION")]
    assert temoin.recus[-2:] == [
        {"type": "main_liberee", "id_utilisateur": str(atelier["relecteur"]), "motif": "DECONNEXION"},
        {"type": "main_modifiee", "main": {"detenteur": None, "demandes": []}},
    ]
    assert gardien.seances.absents == {}


async def test_revenir_a_temps_garde_la_main_et_repart_de_zero(gardien, atelier, db_session, temps):
    projet = atelier["projet"]
    await _prise(db_session, projet, atelier["relecteur"], "EN_COURS")
    for _ in range(3):
        connexion, _ = _connecter(gardien, atelier)
        gardien.seances.quitter(projet, connexion)
        temps[0] += 20
        await gardien.tour()
    assert await _prises(db_session, projet) == [("EN_COURS", None)]


async def test_revenu_pendant_la_liberation(gardien, atelier, db_session, temps, monkeypatch):
    """La personne se reconnecte pendant que le gardien attend le verrou du projet : elle garde la main."""
    projet = atelier["projet"]
    await _prise(db_session, projet, atelier["relecteur"], "EN_COURS")
    connexion, _ = _connecter(gardien, atelier)
    gardien.seances.quitter(projet, connexion)
    temps[0] += 31
    ouvrir = gardien.fabrique.ecrire

    @asynccontextmanager
    async def ecrire():
        async with ouvrir() as depots:
            _connecter(gardien, atelier)
            yield depots

    gardien.fabrique.ecrire = ecrire
    await gardien.tour()
    assert await _prises(db_session, projet) == [("EN_COURS", None)]


async def test_demande_d_un_absent_annulee(gardien, atelier, db_session, temps):
    projet = atelier["projet"]
    await _prise(db_session, projet, atelier["relecteur"], "DEMANDEE")
    _, temoin = _connecter(gardien, atelier, "responsable")
    await gardien.actualiser(projet)  # demande faite sans être connecté : le délai part ici
    temps[0] += 30
    await gardien.tour()
    await _laisser_tourner()
    assert await _prises(db_session, projet) == [("ANNULEE", None)]
    assert "main_liberee" not in temoin.types() and temoin.recus[-1]["main"]["demandes"] == []


async def test_reprise_au_demarrage(gardien, atelier, db_session, temps):
    """Après un redémarrage, la main est gardée en base : son détenteur a 30 s pour revenir."""
    projet = atelier["projet"]
    await _prise(db_session, projet, atelier["relecteur"], "EN_COURS")
    await _prise(db_session, projet, atelier["responsable"], "DEMANDEE")
    _connecter(gardien, atelier, "responsable")  # déjà revenu
    await gardien.tour()
    temps[0] += 30
    await gardien.tour()
    assert await _prises(db_session, projet) == [("DEMANDEE", None), ("TERMINEE", "DECONNEXION")]


async def test_base_en_panne_puis_retablie(gardien, fabrique, atelier, db_session, temps, caplog):
    projet = atelier["projet"]
    await _prise(db_session, projet, atelier["relecteur"], "EN_COURS")
    await gardien.tour()
    temps[0] += 30
    fabrique.en_panne = True
    await gardien.tour()  # ne lève pas
    await gardien.actualiser(projet)  # non plus
    assert "Libération impossible" in caplog.text and "État de la main non annoncé" in caplog.text
    fabrique.en_panne = False
    temps[0] += 5
    await gardien.tour()
    assert await _prises(db_session, projet) == [("TERMINEE", "DECONNEXION")]


async def test_boucle_survit_a_une_panne_au_demarrage(fabrique, atelier, db_session, monkeypatch):
    monkeypatch.setattr("app.services.gardien_main.INTERVALLE_S", 0.001)
    monkeypatch.setattr("app.services.gardien_main.DELAI_ABSENCE_S", 0)
    await _prise(db_session, atelier["projet"], atelier["relecteur"], "EN_COURS")
    fabrique.en_panne = True
    gardien = GardienMain(GestionnaireSeances())
    annonce, actualiser = asyncio.Event(), gardien.actualiser

    async def noter(id_projet):  # la session SQL est partagée avec le test : ne pas arrêter le gardien en pleine lecture
        await actualiser(id_projet)
        annonce.set()

    monkeypatch.setattr(gardien, "actualiser", noter)
    async with gardien.en_service(fabrique):
        await asyncio.sleep(0.02)
        assert not gardien.repris
        fabrique.en_panne = False
        async with asyncio.timeout(5):
            await annonce.wait()
    assert await _prises(db_session, atelier["projet"]) == [("TERMINEE", "DECONNEXION")]


async def test_sans_serveur_demarre_rien_ne_se_passe(atelier):
    await GardienMain(GestionnaireSeances()).actualiser(atelier["projet"])
