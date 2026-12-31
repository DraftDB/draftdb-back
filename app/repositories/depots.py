"""Les dépôts d'une requête, regroupés, et leur injection par FastAPI.

Une requête = une session SQL = une transaction. `Depots` rassemble tous les dépôts bâtis sur cette session : une
route ou un service reçoit un seul objet, et ne voit jamais la session. La transaction est validée une seule fois, à la
fin de la route, par `get_session_async` (`app/database.py`) : ni les routes ni les services n'appellent `commit()`.
"""

# pylint: disable=too-many-instance-attributes,too-few-public-methods

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.database import AsyncDBSession, DBEngine, transaction_de_requete
from app.repositories.colonnes import ColonneRepository
from app.repositories.discussions import DiscussionRepository
from app.repositories.historique import HistoriqueRepository
from app.repositories.imports import ImportRepository
from app.repositories.prises_de_main import PriseDeMainRepository
from app.repositories.projets import ProjetRepository
from app.repositories.relations import RelationRepository
from app.repositories.schema import SchemaRepository
from app.repositories.scripts import ScriptRepository
from app.repositories.sessions import SessionRepository
from app.repositories.utilisateurs import UtilisateurRepository
from app.repositories.versions import VersionRepository


class Depots:
    """Tous les dépôts de la requête, sur la même session (donc la même transaction)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self.utilisateurs = UtilisateurRepository(session)
        self.sessions = SessionRepository(session)
        self.projets = ProjetRepository(session)
        self.schema = SchemaRepository(session)
        self.colonnes = ColonneRepository(session)
        self.relations = RelationRepository(session)
        self.historique = HistoriqueRepository(session)
        self.versions = VersionRepository(session)
        self.scripts = ScriptRepository(session)
        self.imports = ImportRepository(session)
        self.prises_de_main = PriseDeMainRepository(session)
        self.discussions = DiscussionRepository(session)

    async def rollback(self) -> None:
        """Annule la transaction en cours (un service qui refuse une valeur annule tout avant de répondre 422).

        Il n'y a pas de ``commit()`` : la transaction est validée à la fin de la route par ``get_session_async``.
        """
        await self._session.rollback()


def get_depots(session: AsyncDBSession) -> Depots:
    """Dépendance FastAPI : les dépôts de la requête, bâtis sur sa session (`get_session_async`, une par requête)."""
    return Depots(session)


DepotsRequete = Annotated[Depots, Depends(get_depots)]


class FabriqueDepots:
    """Ouvre des dépôts sur une session courte, hors du cycle d'une requête HTTP (canal temps réel, gardien).

    Un WebSocket reste ouvert longtemps : la session de la requête retiendrait une connexion du pool tout ce temps.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def ouvrir(self) -> AsyncGenerator[Depots]:
        """Pour des lectures : rien n'est validé, la session est fermée à la sortie."""
        async with AsyncSession(self._engine, expire_on_commit=False) as session:
            yield Depots(session)

    @asynccontextmanager
    async def ecrire(self) -> AsyncGenerator[Depots]:
        """Pour des écritures : validées à la sortie, toutes annulées en cas d'erreur, comme pour une requête."""
        async with AsyncSession(self._engine, expire_on_commit=False) as session, transaction_de_requete(session):
            yield Depots(session)


def get_fabrique_depots(engine: DBEngine) -> FabriqueDepots:
    return FabriqueDepots(engine)


FabriqueDepotsRequete = Annotated[FabriqueDepots, Depends(get_fabrique_depots, scope="lifespan")]
