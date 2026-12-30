"""Séances temps réel : qui est connecté à quel projet, et l'envoi des messages (REST écrit, WebSocket diffuse).

Les séances vivent en mémoire : le serveur doit tourner en **une seule instance** (un seul *worker*).
Diffuser revient à déposer le message dans la file de chaque connexion, sans attendre le réseau : un client lent ne
retarde ni la requête qui écrit, ni les autres clients.
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Generator
from contextlib import contextmanager, suppress
from typing import Protocol
from uuid import UUID

from fastapi import WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from app.repositories import Depots
from app.schemas.prise_de_main import EtatMain
from app.schemas.temps_reel import (
    LECTEUR_MESSAGE,
    AccesRetire,
    AuthOk,
    CodeErreur,
    Connecte,
    ConnexionFermee,
    ConnexionOuverte,
    Curseur,
    CurseurRelaye,
    Deplacement,
    DeplacementRelaye,
    Erreur,
    MainModifiee,
    MessageClient,
    OperationAppliquee,
    Presence,
    PresenceRelayee,
    ResponsableTransmis,
    Roles,
    RolesModifies,
)

TAILLE_FILE = 256  # messages en attente par connexion
DELAI_ENVOI_S = 10
TAILLE_MAX_MESSAGE = 8 * 1024  # octets, message d'un client
MESSAGES_PAR_SECONDE = 30  # par connexion

_RELAIS: dict[type[BaseModel], type[BaseModel]] = {
    Presence: PresenceRelayee,
    Deplacement: DeplacementRelaye,
    Curseur: CurseurRelaye,
}
horloge = time.monotonic  # remplacée par les tests

# Codes de fermeture du canal
FERMETURE_ERREUR = 1011
FERMETURE_CLIENT_LENT = 1013
FERMETURE_NON_IDENTIFIE = 4401
FERMETURE_NON_PARTICIPANT = 4403
FERMETURE_PROJET_INTROUVABLE = 4404

journal = logging.getLogger(__name__)


class RefusCanalError(Exception):
    """La connexion est refusée ; `code` est le code de fermeture à envoyer."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


class MessageRefuseError(Exception):
    """Message d'un client refusé ; `code` et le texte lui sont renvoyés."""

    def __init__(self, code: CodeErreur, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Socket(Protocol):
    """Ce que les séances attendent d'un WebSocket (les tests en donnent une version factice)."""

    async def send_text(self, data: str) -> None: ...

    async def close(self, code: int = 1000) -> None: ...


async def lire_acces(depots: Depots, id_projet: UUID, id_utilisateur: UUID) -> tuple[str, Roles, int]:
    """Login, rôles et numéro de séquence ; refuse si le projet n'existe pas (4404) ou sans participation (4403).

    Le projet est lu sans reconstituer son diagramme (`charger_projet` le ferait à chaque connexion).
    """
    projet = await depots.projets.lire(id_projet)
    if projet is None:
        raise RefusCanalError(FERMETURE_PROJET_INTROUVABLE)
    participation = await depots.projets.lire_participation(id_utilisateur, id_projet)
    if participation is None:  # RG-05 : le responsable participe lui aussi à son projet
        raise RefusCanalError(FERMETURE_NON_PARTICIPANT)
    roles = Roles(
        est_concepteur=participation["est_concepteur"],
        est_relecteur=participation["est_relecteur"],
        est_responsable=projet["id_responsable"] == id_utilisateur,
    )
    return participation["login"], roles, projet["numero_sequence"]


def lire_message(texte: str | None, auteur: Connecte) -> MessageClient:
    """Contrôle la taille, la forme puis les droits d'un message de client."""
    if texte is None:  # trame binaire
        raise MessageRefuseError("MESSAGE_INVALIDE", "Seules les trames texte JSON sont acceptées.")
    if len(texte.encode("utf-8")) > TAILLE_MAX_MESSAGE:
        raise MessageRefuseError("MESSAGE_TROP_GROS", "Un message ne dépasse pas 8 Kio.")
    try:
        message = LECTEUR_MESSAGE.validate_json(texte)
    except ValidationError as err:
        if err.errors()[0]["type"] == "union_tag_invalid":
            raise MessageRefuseError("TYPE_INCONNU", "Type de message inconnu.") from err
        raise MessageRefuseError("MESSAGE_INVALIDE", "Message mal formé.") from err
    if isinstance(message, Deplacement) and not auteur.est_concepteur:  # copie tenue à jour par `notifier`
        raise MessageRefuseError("DROIT_INSUFFISANT", "Seul un concepteur peut déplacer une table.")
    return message


class Connexion:  # pylint: disable=too-many-instance-attributes
    """Un onglet connecté : son identité, sa file d'envoi et la tâche qui la vide."""

    def __init__(self, socket: Socket, connecte: Connecte) -> None:
        self.connecte = connecte
        self._socket = socket
        self._file: asyncio.Queue[str] = asyncio.Queue(maxsize=TAILLE_FILE)
        self._ecriture: asyncio.Task | None = None
        self._fermeture: asyncio.Task | None = None
        self._fermee = False
        self._premier_parti = False  # `auth_ok` a commencé à partir
        self._recus: deque[float] = deque()  # instants des messages de la dernière seconde

    def dans_le_rythme(self) -> bool:
        """Compte un message reçu ; faux au-delà de la fréquence admise (il sera ignoré)."""
        maintenant = horloge()
        while self._recus and maintenant - self._recus[0] >= 1:
            self._recus.popleft()
        if len(self._recus) >= MESSAGES_PAR_SECONDE:
            return False
        self._recus.append(maintenant)
        return True

    @property
    def id_connexion(self) -> UUID:
        return self.connecte.id_connexion

    @property
    def fermee(self) -> bool:
        """Plus rien n'est envoyé à cette connexion ni accepté d'elle."""
        return self._fermee

    def deposer(self, message: str, *, durable: bool = True) -> None:
        """Met le message en file. File pleine : un message éphémère est perdu, un durable ferme la connexion."""
        if self._fermee:
            return
        try:
            self._file.put_nowait(message)
        except asyncio.QueueFull:
            if durable:  # le client a manqué un événement : il doit se reconnecter et recharger
                self.fermer(FERMETURE_CLIENT_LENT)

    def demarrer(self, premier_message: str) -> None:
        """Envoie `premier_message` puis vide la file, qui a pu se remplir entre-temps."""
        if not self._fermee:
            self._ecriture = asyncio.create_task(self._ecrire(premier_message))

    async def _ecrire(self, message: str) -> None:
        try:
            while True:
                self._premier_parti = True
                async with asyncio.timeout(DELAI_ENVOI_S):
                    await self._socket.send_text(message)
                message = await self._file.get()
        except TimeoutError:
            self.fermer(FERMETURE_CLIENT_LENT)
        except (WebSocketDisconnect, RuntimeError, OSError):  # une erreur d'envoi ne ferme que cette connexion
            journal.exception("Envoi impossible à la connexion %s", self.id_connexion)
            self.fermer(FERMETURE_ERREUR)

    def arreter(self) -> None:
        """Plus aucun envoi : la file est abandonnée et la tâche d'écriture annulée.

        Seule la tâche d'écriture est annulée, jamais l'adieu lancé par `congedier` : ni `quitter`, ni `fermer`, ni
        la fin de la route ne doivent empêcher le dernier message de partir.
        """
        self._fermee = True
        if self._ecriture is not None and self._ecriture is not asyncio.current_task():
            self._ecriture.cancel()

    def fermer(self, code: int) -> None:
        """Ferme le WebSocket sans attendre ; la route voit la déconnexion et fait quitter la séance."""
        if not self._fermee:
            self.arreter()
            self._fermeture = asyncio.create_task(self._fermer_socket(code))

    def congedier(self, message: str, code: int) -> asyncio.Task | None:
        """Abandonne la file, envoie `message` en dernier puis ferme avec `code`, sans attendre.

        Renvoie la tâche d'adieu, dont l'appelant doit garder une référence, ou None si la connexion est déjà fermée.
        """
        if self._fermee:
            return None
        ecriture = self._ecriture
        self.arreter()
        return asyncio.create_task(self._dire_adieu(ecriture, message, code))

    async def _dire_adieu(self, ecriture: asyncio.Task | None, message: str, code: int) -> None:
        if ecriture is not None:
            await asyncio.wait([ecriture], timeout=DELAI_ENVOI_S)  # jamais deux envois à la fois
        if self._premier_parti:  # sinon on ferme sans message : `auth_ok` reste toujours le premier
            try:
                async with asyncio.timeout(DELAI_ENVOI_S):
                    await self._socket.send_text(message)
            except (TimeoutError, WebSocketDisconnect, RuntimeError, OSError):
                journal.exception("Dernier message non envoyé à la connexion %s", self.id_connexion)
        await self._fermer_socket(code)

    async def _fermer_socket(self, code: int) -> None:
        with suppress(Exception):  # le client est peut-être déjà parti
            async with asyncio.timeout(DELAI_ENVOI_S):
                await self._socket.close(code)


class GestionnaireSeances:
    """Les séances ouvertes, une par projet. Un seul gestionnaire par application."""

    def __init__(self) -> None:
        self._seances: dict[UUID, dict[UUID, Connexion]] = {}
        self._mains: dict[UUID, EtatMain] = {}  # dernier état annoncé à chaque séance ouverte
        # (projet, personne) sans aucune connexion, et depuis quand : lu par le gardien de la main (RG-28).
        self.absents: dict[tuple[UUID, UUID], float] = {}
        # Référence forte : une fois la route finie, plus rien d'autre ne retient une connexion et sa tâche d'adieu.
        self._adieux: set[asyncio.Task] = set()

    def connexions(self, id_projet: UUID) -> list[Connexion]:
        return list(self._seances.get(id_projet, {}).values())

    def rejoindre(self, id_projet: UUID, connexion: Connexion) -> None:
        """À partir de cet appel, la file de la connexion reçoit les messages du projet."""
        self._seances.setdefault(id_projet, {})[connexion.id_connexion] = connexion
        self.absents.pop((id_projet, connexion.connecte.id_utilisateur), None)

    def surveiller(self, id_projet: UUID, id_utilisateur: UUID) -> None:
        """Note l'absence de la personne si aucun de ses onglets n'est connecté ; une absence déjà notée est gardée."""
        if all(c.connecte.id_utilisateur != id_utilisateur for c in self.connexions(id_projet)):
            self.absents.setdefault((id_projet, id_utilisateur), horloge())

    def actualiser_main(self, id_projet: UUID, etat: EtatMain) -> None:
        """Annonce le nouvel état de la main à la séance. Sans effet s'il n'a pas changé ou si personne n'est là."""
        if self._mains.get(id_projet, etat) != etat:
            self._mains[id_projet] = etat
            self._deposer(id_projet, MainModifiee(main=etat))

    def accueillir(self, id_projet: UUID, connexion: Connexion, numero_sequence: int, main: EtatMain) -> None:
        """Envoie `auth_ok` en premier à la nouvelle connexion, et annonce son arrivée aux autres."""
        if connexion.fermee:  # fermée pendant la relecture (accès retiré) : l'annoncer créerait un fantôme
            return
        connecte = connexion.connecte
        self._mains.setdefault(id_projet, main)
        self.actualiser_main(id_projet, main)
        connexion.demarrer(
            AuthOk(
                id_connexion=connexion.id_connexion,
                numero_sequence=numero_sequence,
                roles=Roles(**connecte.model_dump(include=set(Roles.model_fields))),
                connectes=[c.connecte for c in self.connexions(id_projet)],
                main=main,
            ).model_dump_json(),
        )
        self._deposer(id_projet, ConnexionOuverte(connexion=connecte), sauf=connexion.id_connexion)

    def quitter(self, id_projet: UUID, connexion: Connexion) -> None:
        """Retire la connexion, supprime la séance devenue vide et prévient les autres."""
        connexion.arreter()
        seance = self._seances.get(id_projet)
        if seance is None or seance.pop(connexion.id_connexion, None) is None:
            return
        if not seance:
            del self._seances[id_projet]
            self._mains.pop(id_projet, None)
        self.surveiller(id_projet, connexion.connecte.id_utilisateur)
        self._deposer(id_projet, ConnexionFermee(id_connexion=connexion.id_connexion))

    @contextmanager
    def presence(self, id_projet: UUID, connexion: Connexion) -> Generator[None]:
        """Dans la séance le temps du bloc ; quitte la séance à la sortie, erreur ou non."""
        self.rejoindre(id_projet, connexion)
        try:
            yield
        finally:
            self.quitter(id_projet, connexion)

    def recevoir(self, id_projet: UUID, connexion: Connexion, texte: str | None) -> None:
        """Message d'un client : relayé aux **autres** connexions du projet, sans rien lire ni écrire en base."""
        if connexion.fermee or not connexion.dans_le_rythme():  # des trames peuvent suivre la fermeture
            return
        try:
            message = lire_message(texte, connexion.connecte)
            if isinstance(message, Deplacement):
                self._exiger_main(id_projet, connexion.connecte.id_utilisateur)
        except MessageRefuseError as refus:
            erreur = Erreur(code=refus.code, message=refus.message)
            connexion.deposer(erreur.model_dump_json(), durable=False)
            return
        if isinstance(message, Presence):  # retenu pour les prochains arrivants (`auth_ok`)
            connexion.connecte = connexion.connecte.model_copy(update={"id_element": message.id_element})
        # L'auteur est ajouté par le serveur : un client ne peut pas se faire passer pour un autre.
        auteur = {"id_connexion": connexion.id_connexion, "id_utilisateur": connexion.connecte.id_utilisateur}
        relaye = _RELAIS[type(message)].model_validate({**message.model_dump(exclude={"type"}), **auteur})
        self._deposer(id_projet, relaye, sauf=connexion.id_connexion, durable=False)

    def _exiger_main(self, id_projet: UUID, id_utilisateur: UUID) -> None:
        """Pendant une prise de main, seul le détenteur déplace les tables (RG-29)."""
        main = self._mains.get(id_projet)
        if main is not None and main.detenteur is not None and main.detenteur.id_utilisateur != id_utilisateur:
            raise MessageRefuseError("MAIN_DETENUE", f"{main.detenteur.login} a la main.")

    async def notifier(self, id_projet: UUID, message: BaseModel) -> None:
        """Message durable à toute la séance du projet (sans effet si personne n'est connecté).

        `async` pour qu'une tâche de fond l'exécute dans la boucle d'événements, et non dans un fil à part.
        Ne lève jamais : la requête a déjà réussi, et une erreur empêcherait les tâches de fond suivantes.
        Un changement de rôles est d'abord recopié dans les connexions concernées, puis annoncé.
        `AccesRetire` fait exception : il ne va qu'à la personne retirée, dont les connexions sont fermées (CU 1.4).
        """
        try:
            if isinstance(message, AccesRetire):
                self._retirer_acces(id_projet, message)
            else:
                self._actualiser_roles(id_projet, message)
                self._deposer(id_projet, message)
        except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
            journal.exception("Notification impossible pour le projet %s", id_projet)

    def _retirer_acces(self, id_projet: UUID, message: AccesRetire) -> None:
        """Congédie tous les onglets de la personne et les sort de la séance, sans `await` (CU 1.4).

        Aucune annonce suivante ne peut donc plus les atteindre. Une erreur sur un onglet n'arrête pas les autres.
        """
        visees = [c for c in self.connexions(id_projet) if c.connecte.id_utilisateur == message.id_utilisateur]
        texte = message.model_dump_json()
        for connexion in visees:  # tous congédiés d'abord : aucun ne reçoit le départ des autres
            try:
                if (adieu := connexion.congedier(texte, FERMETURE_NON_PARTICIPANT)) is not None:
                    self._adieux.add(adieu)
                    adieu.add_done_callback(self._adieux.discard)
            except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
                journal.exception("Adieu impossible à la connexion %s", connexion.id_connexion)
                connexion.fermer(FERMETURE_NON_PARTICIPANT)  # l'accès est retiré : fermer même sans message
        for connexion in visees:
            try:
                self.quitter(id_projet, connexion)
            except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
                journal.exception("Départ impossible de la connexion %s", connexion.id_connexion)

    def _actualiser_roles(self, id_projet: UUID, message: BaseModel) -> None:
        """Recopie les rôles annoncés dans toutes les connexions des personnes concernées (CU 1.3).

        `connecte` est remplacé, jamais modifié sur place : la relecture faite à la connexion s'en sert pour savoir
        si une annonce plus récente est passée.
        """
        if isinstance(message, RolesModifies):
            participants = [message.participant]
        elif isinstance(message, ResponsableTransmis):
            participants = [message.nouveau_responsable, message.ancien_responsable]
        else:
            return
        roles = {p.id_utilisateur: p.model_dump(include=set(Roles.model_fields)) for p in participants}
        for connexion in self.connexions(id_projet):
            if (nouveaux := roles.get(connexion.connecte.id_utilisateur)) is not None:
                connexion.connecte = connexion.connecte.model_copy(update=nouveaux)

    async def diffuser(self, id_projet: UUID, operations: list[dict]) -> None:
        """Envoie à la séance les opérations écrites par une requête validée. Ne lève jamais.

        La requête a déjà réussi : une panne ici ne doit pas la faire échouer. Les clients repèrent le trou grâce
        au numéro de séquence et rechargent.
        """
        try:
            for operation in operations:
                self._deposer(id_projet, OperationAppliquee(**operation))
        except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
            journal.exception("Diffusion impossible pour le projet %s", id_projet)

    def _deposer(self, id_projet: UUID, message: BaseModel, *, sauf: UUID | None = None, durable: bool = True) -> None:
        texte = message.model_dump_json()
        for connexion in self.connexions(id_projet):
            if connexion.id_connexion != sauf:
                connexion.deposer(texte, durable=durable)
