"""Tests des séances temps réel (CU 1.2) avec des sockets factices : ni base ni serveur.

Le canal lui-même (ouverture, codes de fermeture) est testé de bout en bout : e2e/test_cu_1_2_temps_reel.py.
"""

import asyncio
import json
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.schemas.temps_reel import Connecte
from app.services import temps_reel
from app.services.temps_reel import Connexion, GestionnaireSeances


class Note(BaseModel):
    type: str = "note"
    rang: int = 0


class SocketFactice:
    def __init__(self, *, bloque=False, erreur=False):
        self.recus: list[dict] = []
        self.codes: list[int] = []
        self.bloque = bloque
        self.erreur = erreur

    async def send_text(self, data):
        if self.erreur:
            raise RuntimeError("connexion rompue")
        if self.bloque:
            await asyncio.Event().wait()
        self.recus.append(json.loads(data))

    async def close(self, code=1000):
        self.codes.append(code)

    def types(self):
        return [m["type"] for m in self.recus]


async def _laisser_tourner():
    for _ in range(20):
        await asyncio.sleep(0)


def _connexion(socket, login="alice", id_utilisateur=None):
    return Connexion(
        socket,
        Connecte(
            id_connexion=uuid4(),
            id_utilisateur=id_utilisateur or uuid4(),
            login=login,
            est_concepteur=True,
            est_relecteur=False,
            est_responsable=False,
        ),
    )


def _entrer(seances, id_projet, socket, **identite):
    connexion = _connexion(socket, **identite)
    seances.rejoindre(id_projet, connexion)
    seances.accueillir(id_projet, connexion, 7)
    return connexion


@pytest.fixture
def seances():
    return GestionnaireSeances()


async def test_auth_ok_en_premier_meme_si_un_message_attend(seances):
    projet, socket = uuid4(), SocketFactice()
    connexion = _connexion(socket)
    seances.rejoindre(projet, connexion)
    await seances.notifier(projet, Note())  # arrivé avant l'accueil : en file
    seances.accueillir(projet, connexion, 7)
    await _laisser_tourner()
    assert socket.types() == ["auth_ok", "note"]
    auth_ok = socket.recus[0]
    assert auth_ok["numero_sequence"] == 7
    assert auth_ok["roles"] == {"est_concepteur": True, "est_relecteur": False, "est_responsable": False}
    assert [c["id_connexion"] for c in auth_ok["connectes"]] == [str(connexion.id_connexion)]


async def test_plusieurs_onglets_sont_des_connexions_independantes(seances):
    projet, utilisateur = uuid4(), uuid4()
    onglet1, onglet2 = SocketFactice(), SocketFactice()
    premier = _entrer(seances, projet, onglet1, id_utilisateur=utilisateur)
    second = _entrer(seances, projet, onglet2, id_utilisateur=utilisateur)
    await _laisser_tourner()
    assert len(onglet2.recus[0]["connectes"]) == 2
    assert onglet1.types() == ["auth_ok", "connexion_ouverte"]
    assert onglet1.recus[1]["connexion"]["id_connexion"] == str(second.id_connexion)

    seances.quitter(projet, premier)
    await _laisser_tourner()
    assert onglet2.recus[-1] == {"type": "connexion_fermee", "id_connexion": str(premier.id_connexion)}
    assert seances.connexions(projet) == [second]


async def test_seance_vide_supprimee_et_quitter_deux_fois(seances):
    projet = uuid4()
    connexion = _entrer(seances, projet, SocketFactice())
    seances.quitter(projet, connexion)
    seances.quitter(projet, connexion)
    assert seances.connexions(projet) == [] and projet not in seances._seances


async def test_presence_quitte_meme_sur_erreur(seances):
    projet = uuid4()
    with pytest.raises(ValueError), seances.presence(projet, _connexion(SocketFactice())):
        raise ValueError
    assert seances.connexions(projet) == []


async def test_notifier_sans_seance(seances):
    await seances.notifier(uuid4(), Note())


async def test_les_projets_sont_isoles(seances):
    a, b = SocketFactice(), SocketFactice()
    projet_a = uuid4()
    _entrer(seances, projet_a, a)
    _entrer(seances, uuid4(), b)
    await seances.notifier(projet_a, Note())
    await _laisser_tourner()
    assert a.types() == ["auth_ok", "note"] and b.types() == ["auth_ok"]


async def test_file_pleine_ferme_le_client_lent_en_1013(seances, monkeypatch):
    monkeypatch.setattr(temps_reel, "TAILLE_FILE", 3)
    projet, lent, rapide = uuid4(), SocketFactice(bloque=True), SocketFactice()
    _entrer(seances, projet, lent)
    _entrer(seances, projet, rapide)
    await _laisser_tourner()
    for rang in range(5):
        await seances.notifier(projet, Note(rang=rang))
        await _laisser_tourner()
    assert lent.codes == [1013] and rapide.codes == []
    assert [m["rang"] for m in rapide.recus if m["type"] == "note"] == [0, 1, 2, 3, 4]


async def test_message_ephemere_abandonne_si_la_file_est_pleine(monkeypatch):
    monkeypatch.setattr(temps_reel, "TAILLE_FILE", 1)
    socket = SocketFactice()
    connexion = _connexion(socket)  # pas démarrée : la file ne se vide pas
    connexion.deposer("1", durable=False)
    connexion.deposer("2", durable=False)
    await _laisser_tourner()
    assert socket.codes == []
    connexion.deposer("3")
    await _laisser_tourner()
    assert socket.codes == [1013]


async def test_envoi_bloque_trop_longtemps(seances, monkeypatch):
    monkeypatch.setattr(temps_reel, "DELAI_ENVOI_S", 0.01)
    socket = SocketFactice(bloque=True)
    _entrer(seances, uuid4(), socket)
    await asyncio.sleep(0.05)
    assert socket.codes == [1013]


async def test_erreur_d_envoi_sans_effet_sur_les_autres(seances):
    projet, casse, sain = uuid4(), SocketFactice(erreur=True), SocketFactice()
    _entrer(seances, projet, casse)
    _entrer(seances, projet, sain)
    await seances.notifier(projet, Note())
    await _laisser_tourner()
    assert casse.codes == [1011]
    assert sain.types() == ["auth_ok", "note"] and sain.codes == []
