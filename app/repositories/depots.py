"""Les dépôts d'une requête, regroupés, et leur injection par FastAPI.

Une requête = une session SQL = une transaction. `Depots` rassemble tous les dépôts bâtis sur cette session : une
route ou un service reçoit un seul objet, et ne voit jamais la session. La transaction est validée une seule fois, à la
fin de la route, par `get_db` (`app/database.py`) : ni les routes ni les services n'appellent `commit()`.
"""

# pylint: disable=too-many-instance-attributes,too-few-public-methods

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.database import DBSession
from app.repositories.colonnes import ColonneRepository
from app.repositories.historique import HistoriqueRepository
from app.repositories.imports import ImportRepository
from app.repositories.projets import ProjetRepository
from app.repositories.relations import RelationRepository
from app.repositories.schema import SchemaRepository
from app.repositories.utilisateurs import UtilisateurRepository
from app.repositories.versions import VersionRepository


class Depots:
    """Tous les dépôts de la requête, sur la même session (donc la même transaction)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self.utilisateurs = UtilisateurRepository(session)
        self.projets = ProjetRepository(session)
        self.schema = SchemaRepository(session)
        self.colonnes = ColonneRepository(session)
        self.relations = RelationRepository(session)
        self.historique = HistoriqueRepository(session)
        self.versions = VersionRepository(session)
        self.imports = ImportRepository(session)

    def rollback(self) -> None:
        """Annule la transaction en cours (un service qui refuse une valeur annule tout avant de répondre 422).

        Il n'y a pas de ``commit()`` : la transaction est validée à la fin de la route par ``get_db``.
        """
        self._session.rollback()


def get_depots(session: DBSession) -> Depots:
    """Dépendance FastAPI : les dépôts de la requête, bâtis sur sa session (`get_db`, une par requête)."""
    return Depots(session)


DepotsRequete = Annotated[Depots, Depends(get_depots)]
