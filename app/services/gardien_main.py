"""Gardien de la main : annonce ses changements à la séance et la libère quand son détenteur est absent (RG-28).

L'état de référence est en base ; la séance n'en garde qu'une copie, pour contrôler les déplacements en direct. Le
gardien la relit après chaque changement validé, un projet à la fois : la dernière annonce est donc toujours la plus
récente, quel que soit l'ordre dans lequel les requêtes se terminent.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from uuid import UUID
from weakref import WeakValueDictionary

from app.repositories import FabriqueDepots
from app.services import temps_reel
from app.services.prise_de_main import lire_etat, terminer_pour_absence
from app.services.temps_reel import GestionnaireSeances

DELAI_ABSENCE_S = 30  # sans aucune connexion au projet (RG-28)
INTERVALLE_S = 1  # entre deux tours du gardien
ATTENTE_APRES_ERREUR_S = 5

journal = logging.getLogger(__name__)


class GardienMain:
    """Un seul par application, comme les séances."""

    def __init__(self, seances: GestionnaireSeances) -> None:
        self.seances = seances
        self.fabrique: FabriqueDepots | None = None  # donnée au démarrage du serveur
        self.repris = False  # les prises et demandes d'avant le démarrage sont surveillées
        self._verrous: WeakValueDictionary[UUID, asyncio.Lock] = WeakValueDictionary()

    def verrou(self, id_projet: UUID) -> asyncio.Lock:
        """À tenir de la lecture de l'état en base à son dépôt dans la séance : aucun état périmé ne passe après."""
        return self._verrous.setdefault(id_projet, asyncio.Lock())

    async def actualiser(self, id_projet: UUID) -> None:
        """Relit l'état et l'annonce s'il a changé. Ne lève jamais : la requête a déjà réussi."""
        if self.fabrique is None:
            return
        try:
            async with self.verrou(id_projet):
                async with self.fabrique.ouvrir() as depots:
                    etat = await lire_etat(depots, id_projet)
                self.seances.actualiser_main(id_projet, etat)
        except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
            journal.exception("État de la main non annoncé pour le projet %s", id_projet)
            return
        personnes = [demande.id_utilisateur for demande in etat.demandes]
        if etat.detenteur is not None:
            personnes.append(etat.detenteur.id_utilisateur)
        for id_utilisateur in personnes:  # une demande peut être faite ou acceptée sans que la personne soit connectée
            self.seances.surveiller(id_projet, id_utilisateur)

    @asynccontextmanager
    async def en_service(self, fabrique: FabriqueDepots) -> AsyncGenerator[None]:
        """Surveille les absents le temps du bloc (la vie du serveur)."""
        self.fabrique = fabrique
        ronde = asyncio.create_task(self._monter_la_garde())
        try:
            yield
        finally:
            ronde.cancel()
            with suppress(asyncio.CancelledError):
                await ronde
            self.fabrique = None

    async def _monter_la_garde(self) -> None:
        while True:
            try:
                await self.tour()
            except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
                journal.exception("Tour du gardien de la main interrompu")
            await asyncio.sleep(INTERVALLE_S)

    async def tour(self) -> None:
        """Libère la main, et annule la demande, de chaque personne absente depuis trop longtemps."""
        if not self.repris:
            await self._reprendre()
        for (id_projet, id_utilisateur), depuis in list(self.seances.absents.items()):
            if temps_reel.horloge() - depuis >= DELAI_ABSENCE_S:
                await self._liberer_absent(id_projet, id_utilisateur, depuis)

    async def _reprendre(self) -> None:
        """Au démarrage, personne n'est connecté : chacun a le délai entier pour revenir."""
        if self.fabrique is None:
            return
        try:
            async with self.fabrique.ouvrir() as depots:
                actives = await depots.prises_de_main.lister_actives()
        except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
            journal.warning("Prises de main non relues au démarrage, nouvel essai au prochain tour", exc_info=True)
            return
        for id_projet, id_utilisateur in actives:
            self.seances.surveiller(id_projet, id_utilisateur)
        self.repris = True

    async def _liberer_absent(self, id_projet: UUID, id_utilisateur: UUID, depuis: float) -> None:
        if self.fabrique is None:
            return
        cle = (id_projet, id_utilisateur)
        try:
            async with self.fabrique.ecrire() as depots:
                await depots.projets.lire(id_projet, verrouiller=True)
                if cle not in self.seances.absents:  # revenue pendant l'attente du verrou
                    return
                liberation, concernee = await terminer_pour_absence(depots, id_projet, id_utilisateur)
        except Exception:  # ruff: ignore[blind-except]  # pylint: disable=broad-exception-caught
            journal.exception("Libération impossible pour le projet %s, nouvel essai", id_projet)
            if self.seances.absents.get(cle) == depuis:
                self.seances.absents[cle] = temps_reel.horloge() - DELAI_ABSENCE_S + ATTENTE_APRES_ERREUR_S
            return
        if self.seances.absents.get(cle) == depuis:  # sinon elle est revenue, voire repartie
            del self.seances.absents[cle]
        if liberation is not None:
            await self.seances.notifier(id_projet, liberation)
        if concernee:
            await self.actualiser(id_projet)
