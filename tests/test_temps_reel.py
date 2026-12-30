"""Tests des séances temps réel (CU 1.2) avec des sockets factices : ni base ni serveur.

Le canal lui-même (ouverture, codes de fermeture) est testé de bout en bout : e2e/test_cu_1_2_temps_reel.py.
"""

import asyncio
import gc
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.routers import temps_reel as routeur
from app.schemas.participants import Participant
from app.schemas.prise_de_main import EtatMain, PersonneMain
from app.schemas.temps_reel import (
    AccesRetire,
    Connecte,
    MainLiberee,
    ParticipantRetire,
    ResponsableTransmis,
    RolesModifies,
)
from app.services import temps_reel
from app.services.gardien_main import GardienMain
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


class MainLibre:
    """Dépôt des prises de main d'un projet où personne n'a ni ne demande la main."""

    async def lire_detenteur(self, id_projet):
        return None

    async def lister_demandes(self, id_projet):
        return []


async def _laisser_tourner():
    for _ in range(20):
        await asyncio.sleep(0)


def _connexion(socket, login="alice", id_utilisateur=None, concepteur=True):
    return Connexion(
        socket,
        Connecte(
            id_connexion=uuid4(),
            id_utilisateur=id_utilisateur or uuid4(),
            login=login,
            est_concepteur=concepteur,
            est_relecteur=False,
            est_responsable=False,
        ),
    )


def _entrer(seances, id_projet, socket, **identite):
    connexion = _connexion(socket, **identite)
    seances.rejoindre(id_projet, connexion)
    seances.accueillir(id_projet, connexion, 7, EtatMain())
    return connexion


@pytest.fixture
def seances():
    return GestionnaireSeances()


async def test_auth_ok_en_premier_meme_si_un_message_attend(seances):
    projet, socket = uuid4(), SocketFactice()
    connexion = _connexion(socket)
    seances.rejoindre(projet, connexion)
    await seances.notifier(projet, Note())  # arrivé avant l'accueil : en file
    seances.accueillir(projet, connexion, 7, EtatMain())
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


# --- Messages éphémères --------------------------------------------------------------------------------------


@pytest.fixture
async def duo(seances):
    """Auteur et observateur dans la même séance, messages d'arrivée déjà consommés."""
    projet, sa, sb = uuid4(), SocketFactice(), SocketFactice()
    a = _entrer(seances, projet, sa)
    b = _entrer(seances, projet, sb)
    await _laisser_tourner()
    sa.recus.clear()
    sb.recus.clear()
    return projet, a, sa, b, sb


def _envoyer(seances, projet, connexion, message):
    seances.recevoir(projet, connexion, message if isinstance(message, str) else json.dumps(message))


@pytest.mark.parametrize(
    "message",
    [
        {"type": "presence", "id_element": "tbl_client"},
        {"type": "presence", "id_element": None},
        {"type": "deplacement", "numero_sequence": 42, "tables": [{"id": "tbl_client", "x": 130, "y": 42}]},
        {"type": "curseur", "x": 512.5, "y": 88},
    ],
)
async def test_relaye_aux_autres_avec_l_auteur(seances, duo, message):
    projet, a, sa, _, sb = duo
    _envoyer(seances, projet, a, message)
    await _laisser_tourner()
    auteur = {"id_connexion": str(a.id_connexion), "id_utilisateur": str(a.connecte.id_utilisateur)}
    assert sb.recus == [{**message, **auteur}]
    assert sa.recus == []


async def test_presence_visible_des_nouveaux_arrivants(seances, duo):
    projet, a, *_ = duo
    _envoyer(seances, projet, a, {"type": "presence", "id_element": "tbl_client"})
    nouveau = SocketFactice()
    _entrer(seances, projet, nouveau)
    await _laisser_tourner()
    presents = {c["id_connexion"]: c["id_element"] for c in nouveau.recus[0]["connectes"]}
    assert presents[str(a.id_connexion)] == "tbl_client"


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("pas du JSON", "MESSAGE_INVALIDE"),
        ("[" * 8000, "MESSAGE_INVALIDE"),
        ("[]", "MESSAGE_INVALIDE"),
        ({"x": 1}, "MESSAGE_INVALIDE"),
        ({"type": "auth", "jeton_acces": "x"}, "TYPE_INCONNU"),
        ({"type": "operation_appliquee"}, "TYPE_INCONNU"),
        ({"type": "presence"}, "MESSAGE_INVALIDE"),
        ({"type": "presence", "id_element": "a" * 26}, "MESSAGE_INVALIDE"),
        ({"type": "curseur", "x": 1, "y": 2, "z": 3}, "MESSAGE_INVALIDE"),
        ({"type": "curseur", "x": 1000000, "y": 2}, "MESSAGE_INVALIDE"),
        ({"type": "deplacement", "tables": [{"id": "a", "x": 1, "y": 2}]}, "MESSAGE_INVALIDE"),
        ({"type": "deplacement", "numero_sequence": "1", "tables": [{"id": "a", "x": 1, "y": 2}]}, "MESSAGE_INVALIDE"),
        ({"type": "deplacement", "numero_sequence": 1, "tables": []}, "MESSAGE_INVALIDE"),
        (
            {"type": "deplacement", "numero_sequence": 1, "tables": [{"id": "a", "x": 1, "y": 2}] * 51},
            "MESSAGE_INVALIDE",
        ),
        (" " * 8193, "MESSAGE_TROP_GROS"),
        ("é" * 4097, "MESSAGE_TROP_GROS"),  # la limite porte sur les octets
    ],
)
async def test_message_refuse_a_l_auteur_seul(seances, duo, message, code):
    projet, a, sa, _, sb = duo
    _envoyer(seances, projet, a, message)
    await _laisser_tourner()
    assert [(m["type"], m["code"]) for m in sa.recus] == [("erreur", code)]
    assert sb.recus == [] and sa.codes == []  # la connexion reste ouverte


async def test_trame_binaire_refusee(seances, duo):
    projet, a, sa, _, _ = duo
    seances.recevoir(projet, a, None)
    await _laisser_tourner()
    assert sa.recus[0]["code"] == "MESSAGE_INVALIDE"


async def test_deplacement_refuse_sans_le_role_de_concepteur(seances, duo):
    projet, _, _, b, sb = duo
    socket = SocketFactice()
    relecteur = _connexion(socket, concepteur=False)
    seances.rejoindre(projet, relecteur)
    seances.accueillir(projet, relecteur, 0, EtatMain())
    await _laisser_tourner()
    sb.recus.clear()
    _envoyer(seances, projet, relecteur, {"type": "deplacement", "numero_sequence": 0, "tables": [{"id": "a", "x": 1, "y": 2}]})
    _envoyer(seances, projet, relecteur, {"type": "curseur", "x": 1, "y": 2})  # permis à tout participant
    await _laisser_tourner()
    assert socket.recus[-1]["code"] == "DROIT_INSUFFISANT"
    assert [m["type"] for m in sb.recus] == ["curseur"]


async def test_exces_de_messages_ignore_sans_erreur(seances, duo, monkeypatch):
    projet, a, sa, _, sb = duo
    maintenant = [1000.0]
    monkeypatch.setattr(temps_reel, "horloge", lambda: maintenant[0])
    for x in range(40):
        _envoyer(seances, projet, a, {"type": "curseur", "x": x, "y": 0})
    await _laisser_tourner()
    assert [m["x"] for m in sb.recus] == list(range(30)) and sa.recus == []
    maintenant[0] += 1
    _envoyer(seances, projet, a, {"type": "curseur", "x": 99, "y": 0})
    await _laisser_tourner()
    assert sb.recus[-1]["x"] == 99


# --- Changement de rôles (CU 1.3) ----------------------------------------------------------------------------

DEPLACEMENT = {"type": "deplacement", "numero_sequence": 0, "tables": [{"id": "a", "x": 1, "y": 2}]}


def _participant(id_utilisateur, *, concepteur=False, relecteur=False, responsable=False):
    return Participant(
        id_utilisateur=id_utilisateur,
        login="alice",
        est_concepteur=concepteur,
        est_relecteur=relecteur,
        est_responsable=responsable,
        date_invitation=datetime.now(UTC),
    )


def _roles(connexion):
    c = connexion.connecte
    return c.est_concepteur, c.est_relecteur, c.est_responsable


async def test_perte_du_role_de_concepteur_sur_tous_les_onglets(seances):
    projet, utilisateur = uuid4(), uuid4()
    onglets = [SocketFactice(), SocketFactice()]
    connexions = [_entrer(seances, projet, s, id_utilisateur=utilisateur) for s in onglets]
    observateur = SocketFactice()
    _entrer(seances, projet, observateur)

    await seances.notifier(projet, RolesModifies(participant=_participant(utilisateur, relecteur=True)))
    await _laisser_tourner()
    observateur.recus.clear()
    for connexion in connexions:
        _envoyer(seances, projet, connexion, DEPLACEMENT)
        _envoyer(seances, projet, connexion, {"type": "curseur", "x": 1, "y": 2})  # permis à tout participant
    await _laisser_tourner()

    for socket in onglets:
        assert [m["code"] for m in socket.recus if m["type"] == "erreur"] == ["DROIT_INSUFFISANT"]
        assert "roles_modifies" in socket.types()
    assert observateur.types() == ["curseur", "curseur"]


async def test_role_de_concepteur_obtenu_en_seance(seances):
    projet, utilisateur, socket, observateur = uuid4(), uuid4(), SocketFactice(), SocketFactice()
    connexion = _entrer(seances, projet, socket, id_utilisateur=utilisateur, concepteur=False)
    _entrer(seances, projet, observateur)

    await seances.notifier(projet, RolesModifies(participant=_participant(utilisateur, concepteur=True)))
    _envoyer(seances, projet, connexion, DEPLACEMENT)
    await _laisser_tourner()

    assert "erreur" not in socket.types()
    assert observateur.types()[-1] == "deplacement"


async def test_copie_des_roles_a_jour_avant_la_diffusion(seances, monkeypatch):
    projet, utilisateur = uuid4(), uuid4()
    connexion = _entrer(seances, projet, SocketFactice(), id_utilisateur=utilisateur)
    au_depot = []
    monkeypatch.setattr(connexion, "deposer", lambda *args, **kwargs: au_depot.append(_roles(connexion)))

    await seances.notifier(projet, RolesModifies(participant=_participant(utilisateur, relecteur=True)))

    assert au_depot == [(False, True, False)]


async def test_transmission_met_a_jour_les_deux_personnes(seances):
    projet, ancien, nouveau, autre = uuid4(), uuid4(), uuid4(), uuid4()
    c_ancien, c_nouveau, c_autre = (
        _entrer(seances, projet, SocketFactice(), id_utilisateur=u) for u in (ancien, nouveau, autre)
    )

    await seances.notifier(
        projet,
        ResponsableTransmis(
            nouveau_responsable=_participant(nouveau, relecteur=True, responsable=True),
            ancien_responsable=_participant(ancien, concepteur=True),
        ),
    )

    assert _roles(c_nouveau) == (False, True, True)
    assert _roles(c_ancien) == (True, False, False)
    assert _roles(c_autre) == (True, False, False)


async def test_changement_de_roles_garde_la_selection(seances):
    projet, utilisateur = uuid4(), uuid4()
    connexion = _entrer(seances, projet, SocketFactice(), id_utilisateur=utilisateur)
    _envoyer(seances, projet, connexion, {"type": "presence", "id_element": "tbl_client"})

    await seances.notifier(projet, RolesModifies(participant=_participant(utilisateur, relecteur=True)))

    assert connexion.connecte.id_element == "tbl_client"
    assert _roles(connexion) == (False, True, False)


async def test_changement_de_roles_isole_par_projet(seances):
    projet, utilisateur = uuid4(), uuid4()
    ici = _entrer(seances, projet, SocketFactice(), id_utilisateur=utilisateur)
    ailleurs = _entrer(seances, uuid4(), SocketFactice(), id_utilisateur=utilisateur)

    await seances.notifier(projet, RolesModifies(participant=_participant(utilisateur, relecteur=True)))

    assert _roles(ici) == (False, True, False)
    assert _roles(ailleurs) == (True, False, False)


async def test_notifier_journalise_sans_propager(seances, monkeypatch, caplog):
    projet, socket = uuid4(), SocketFactice()
    _entrer(seances, projet, socket)

    def _panne(*args, **kwargs):
        raise RuntimeError("panne")

    with monkeypatch.context() as contexte:
        contexte.setattr(seances, "_deposer", _panne)
        await seances.notifier(projet, Note(rang=1))
    await seances.notifier(projet, Note(rang=2))
    await _laisser_tourner()

    assert "Notification impossible" in caplog.text
    assert [m["rang"] for m in socket.recus if m["type"] == "note"] == [2]


async def test_roles_annonces_pendant_la_relecture_a_la_connexion(seances, monkeypatch):
    projet, utilisateur = uuid4(), uuid4()
    lectures = []

    class _Projets:
        async def lire(self, id_projet):
            return {"id_responsable": uuid4(), "numero_sequence": 7}

        async def lire_participation(self, id_utilisateur, id_projet):
            lectures.append(id_utilisateur)
            if len(lectures) == 2:  # la relecture : les rôles changent avant qu'elle ne rende les anciens
                await seances.notifier(projet, RolesModifies(participant=_participant(utilisateur, relecteur=True)))
            return {"login": "alice", "est_concepteur": True, "est_relecteur": False}

    class _Fabrique:
        @asynccontextmanager
        async def ouvrir(self):
            yield SimpleNamespace(projets=_Projets(), prises_de_main=MainLibre())

    class _Socket(SocketFactice):
        trames = [{"type": "websocket.receive", "text": json.dumps({"type": "auth", "jeton_acces": "x"})}]

        async def receive(self):
            if self.trames:
                return self.trames.pop()
            await _laisser_tourner()  # laisse partir `auth_ok` avant la déconnexion
            return {"type": "websocket.disconnect"}

    monkeypatch.setattr(routeur, "identifier", lambda reglages, jeton: SimpleNamespace(id_utilisateur=utilisateur))
    socket = _Socket()

    await routeur._tenir_la_seance(socket, projet, _Fabrique(), GardienMain(seances), None)

    auth_ok = socket.recus[0]
    assert auth_ok["numero_sequence"] == 7
    assert auth_ok["roles"] == {"est_concepteur": False, "est_relecteur": True, "est_responsable": False}


# --- Retrait d'un participant (CU 1.4) -----------------------------------------------------------------------


class SocketLent(SocketFactice):
    """L'envoi d'`acces_retire` attend `feu_vert` : de quoi agir pendant l'adieu."""

    def __init__(self):
        super().__init__()
        self.feu_vert = asyncio.Event()
        self.en_cours = asyncio.Event()

    async def send_text(self, data):
        if json.loads(data)["type"] == "acces_retire":
            self.en_cours.set()
            await self.feu_vert.wait()
        await super().send_text(data)


def _acces_retire(projet, utilisateur):
    return AccesRetire(id_projet=projet, id_utilisateur=utilisateur)


async def _deux_onglets(seances, sockets=None):
    """Deux onglets de la personne à retirer et un observateur, messages d'arrivée déjà consommés."""
    projet, utilisateur = uuid4(), uuid4()
    sockets = sockets or [SocketFactice(), SocketFactice()]
    onglets = [_entrer(seances, projet, s, id_utilisateur=utilisateur) for s in sockets]
    observateur = SocketFactice()
    _entrer(seances, projet, observateur, login="bob")
    await _laisser_tourner()
    for socket in (*sockets, observateur):
        socket.recus.clear()
    return projet, utilisateur, onglets, sockets, observateur


def _departs(socket):
    return sorted(m["id_connexion"] for m in socket.recus if m["type"] == "connexion_fermee")


async def test_acces_retire_ferme_tous_les_onglets(seances):
    projet, utilisateur, _, sockets, _ = await _deux_onglets(seances)
    await seances.notifier(projet, Note())  # encore en file au moment du retrait : abandonnée
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await _laisser_tourner()

    attendu = {"type": "acces_retire", "id_projet": str(projet), "id_utilisateur": str(utilisateur)}
    for socket in sockets:
        assert socket.recus == [attendu]
        assert socket.codes == [4403]


async def test_les_autres_sont_prevenus_du_retrait(seances):
    projet, utilisateur, onglets, sockets, observateur = await _deux_onglets(seances)
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await seances.notifier(projet, ParticipantRetire(id_utilisateur=utilisateur))
    await seances.notifier(projet, MainLiberee(id_utilisateur=utilisateur, motif="RETRAIT"))
    await _laisser_tourner()

    assert observateur.types() == ["connexion_fermee", "connexion_fermee", "participant_retire", "main_liberee"]
    assert _departs(observateur) == sorted(str(c.id_connexion) for c in onglets)
    assert observateur.codes == []
    for socket in sockets:
        assert socket.types() == ["acces_retire"]


async def test_retrait_autre_projet_intact(seances):
    projet, utilisateur, _, _, _ = await _deux_onglets(seances)
    ailleurs = SocketFactice()
    connexion = _entrer(seances, uuid4(), ailleurs, id_utilisateur=utilisateur)
    await _laisser_tourner()

    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await _laisser_tourner()

    assert ailleurs.types() == ["auth_ok"] and ailleurs.codes == []
    assert not connexion.fermee


async def test_retrait_sans_seance(seances):
    projet = uuid4()
    await seances.notifier(projet, _acces_retire(projet, uuid4()))
    assert projet not in seances._seances and not seances._adieux


async def test_retrait_client_bloque_quand_meme_ferme(seances, monkeypatch):
    monkeypatch.setattr(temps_reel, "DELAI_ENVOI_S", 0.01)
    projet, utilisateur, _, sockets, _ = await _deux_onglets(seances)
    sockets[0].bloque = True

    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await asyncio.sleep(0.05)

    assert sockets[0].recus == [] and sockets[0].codes == [4403]


async def test_message_ignore_apres_la_fermeture(seances):
    projet, utilisateur, onglets, sockets, observateur = await _deux_onglets(seances)
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await _laisser_tourner()
    observateur.recus.clear()

    _envoyer(seances, projet, onglets[0], {"type": "curseur", "x": 1, "y": 2})
    _envoyer(seances, projet, onglets[0], "pas du JSON")
    await _laisser_tourner()

    assert observateur.recus == []
    assert sockets[0].types() == ["acces_retire"]


async def test_retrait_avant_le_depart_d_auth_ok(seances):
    projet, utilisateur, socket = uuid4(), uuid4(), SocketFactice()
    _entrer(seances, projet, socket, id_utilisateur=utilisateur)  # la tâche d'écriture n'a pas encore tourné

    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await _laisser_tourner()

    assert socket.recus == [] and socket.codes == [4403]


async def test_retrait_pendant_la_relecture(seances, monkeypatch):
    projet, utilisateur, observateur = uuid4(), uuid4(), SocketFactice()
    _entrer(seances, projet, observateur, login="bob")
    await _laisser_tourner()
    observateur.recus.clear()
    lectures = []

    class _Projets:
        async def lire(self, id_projet):
            return {"id_responsable": uuid4(), "numero_sequence": 7}

        async def lire_participation(self, id_utilisateur, id_projet):
            lectures.append(id_utilisateur)
            if len(lectures) == 2:  # la relecture : le retrait est annoncé avant qu'elle ne rende la participation
                await seances.notifier(projet, _acces_retire(projet, utilisateur))
            return {"login": "alice", "est_concepteur": True, "est_relecteur": False}

    class _Fabrique:
        @asynccontextmanager
        async def ouvrir(self):
            yield SimpleNamespace(projets=_Projets(), prises_de_main=MainLibre())

    class _Socket(SocketFactice):
        trames = [{"type": "websocket.receive", "text": json.dumps({"type": "auth", "jeton_acces": "x"})}]

        async def receive(self):
            if self.trames:
                return self.trames.pop()
            await _laisser_tourner()
            return {"type": "websocket.disconnect"}

    monkeypatch.setattr(routeur, "identifier", lambda reglages, jeton: SimpleNamespace(id_utilisateur=utilisateur))
    socket = _Socket()

    await routeur._tenir_la_seance(socket, projet, _Fabrique(), GardienMain(seances), None)
    await _laisser_tourner()

    assert socket.recus == [] and socket.codes == [4403]
    assert "connexion_ouverte" not in observateur.types()


async def test_adieu_survit_a_quitter_et_fermer(seances):
    projet, utilisateur, onglets, sockets, _ = await _deux_onglets(seances, [SocketLent()])
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await sockets[0].en_cours.wait()

    seances.quitter(projet, onglets[0])
    onglets[0].fermer(1013)
    sockets[0].feu_vert.set()
    await _laisser_tourner()

    assert sockets[0].types() == ["acces_retire"] and sockets[0].codes == [4403]


async def test_adieu_survit_a_la_fin_de_la_route(seances):
    projet, utilisateur, socket = uuid4(), uuid4(), SocketLent()
    connexion = _connexion(socket, id_utilisateur=utilisateur)
    with seances.presence(projet, connexion):
        seances.accueillir(projet, connexion, 7, EtatMain())
        await _laisser_tourner()
        await seances.notifier(projet, _acces_retire(projet, utilisateur))
        await socket.en_cours.wait()
    socket.feu_vert.set()
    await _laisser_tourner()

    assert socket.types() == ["auth_ok", "acces_retire"] and socket.codes == [4403]


async def test_adieu_garde_une_reference_forte(seances):
    projet, utilisateur, socket = uuid4(), uuid4(), SocketLent()
    _entrer(seances, projet, socket, id_utilisateur=utilisateur)  # aucune référence à la connexion n'est gardée
    await _laisser_tourner()
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await socket.en_cours.wait()
    assert len(seances._adieux) == 1

    gc.collect()
    socket.feu_vert.set()
    await _laisser_tourner()

    assert socket.types() == ["auth_ok", "acces_retire"] and socket.codes == [4403]
    assert not seances._adieux


async def test_un_seul_depart_annonce_par_onglet(seances):
    projet, utilisateur, onglets, _, observateur = await _deux_onglets(seances)
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    for connexion in onglets:  # la fin de chaque route
        seances.quitter(projet, connexion)
    await _laisser_tourner()

    assert _departs(observateur) == sorted(str(c.id_connexion) for c in onglets)


@pytest.mark.parametrize("avant", [True, False], ids=["avant_le_retrait", "pendant_l_adieu"])
async def test_onglet_parti_de_lui_meme_pendant_le_retrait(seances, avant):
    projet, utilisateur, onglets, sockets, observateur = await _deux_onglets(seances, [SocketLent(), SocketFactice()])
    parti, reste = sockets

    if avant:
        seances.quitter(projet, onglets[0])
    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    if not avant:
        await parti.en_cours.wait()
        parti.erreur = True  # le socket est rompu : l'adieu échoue
        seances.quitter(projet, onglets[0])
    parti.feu_vert.set()
    await _laisser_tourner()

    assert _departs(observateur) == sorted(str(c.id_connexion) for c in onglets)
    assert reste.types() == ["acces_retire"] and reste.codes == [4403]


async def test_onglet_en_erreur_n_empeche_pas_les_autres(seances, monkeypatch, caplog):
    sockets = [SocketFactice(), SocketFactice(), SocketFactice()]
    projet, utilisateur, onglets, _, _ = await _deux_onglets(seances, sockets)
    sockets[0].erreur = True

    def _panne(*args):
        raise RuntimeError("panne")

    monkeypatch.setattr(onglets[1], "congedier", _panne)

    await seances.notifier(projet, _acces_retire(projet, utilisateur))
    await _laisser_tourner()

    assert [s.codes for s in sockets] == [[4403], [4403], [4403]]
    assert sockets[2].types() == ["acces_retire"]
    assert "Dernier message non envoyé" in caplog.text and "Adieu impossible" in caplog.text
    assert len(seances.connexions(projet)) == 1  # l'observateur seul


# --- État de la main dans la séance (CU 2.6) -----------------------------------------------------------------


def _main(connexion):
    return EtatMain(
        detenteur=PersonneMain(id_utilisateur=connexion.connecte.id_utilisateur, login=connexion.connecte.login)
    )


async def test_etat_de_la_main_dans_auth_ok_puis_a_chaque_changement(seances):
    projet, socket = uuid4(), SocketFactice()
    alice = _entrer(seances, projet, socket)
    seances.actualiser_main(projet, _main(alice))
    seances.actualiser_main(projet, _main(alice))  # rien de neuf : pas de second message
    await _laisser_tourner()
    assert socket.recus[0]["main"] == {"detenteur": None, "demandes": []}
    assert socket.types() == ["auth_ok", "main_modifiee"]
    assert socket.recus[1]["main"]["detenteur"]["login"] == "alice"


async def test_seul_le_detenteur_deplace_pendant_une_prise(seances):
    projet, socket_a, socket_b = uuid4(), SocketFactice(), SocketFactice()
    alice = _entrer(seances, projet, socket_a)
    bob = _entrer(seances, projet, socket_b, login="bob")
    seances.actualiser_main(projet, _main(alice))
    deplacement = {"type": "deplacement", "numero_sequence": 7, "tables": [{"id": "t", "x": 1, "y": 2}]}
    seances.recevoir(projet, bob, json.dumps(deplacement))
    seances.recevoir(projet, alice, json.dumps(deplacement))
    seances.recevoir(projet, bob, json.dumps({"type": "curseur", "x": 1, "y": 2}))
    await _laisser_tourner()
    assert "deplacement" not in socket_a.types() and "curseur" in socket_a.types()
    assert [m["code"] for m in socket_b.recus if m["type"] == "erreur"] == ["MAIN_DETENUE"]
    assert "deplacement" in socket_b.types()


async def test_absent_seulement_sans_aucun_onglet(seances):
    projet, personne = uuid4(), uuid4()
    un = _entrer(seances, projet, SocketFactice(), id_utilisateur=personne)
    deux = _entrer(seances, projet, SocketFactice(), id_utilisateur=personne)
    seances.quitter(projet, un)
    assert seances.absents == {}
    seances.quitter(projet, deux)
    assert list(seances.absents) == [(projet, personne)]
    _entrer(seances, projet, SocketFactice(), id_utilisateur=personne)
    assert seances.absents == {}
