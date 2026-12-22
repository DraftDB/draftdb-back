"""Les dépôts d'une requête, regroupés, et leur injection par FastAPI.

Une requête = une session SQL = une transaction. `Depots` rassemble tous les dépôts bâtis sur cette session : une
route ou un service reçoit un seul objet, et ne voit jamais la session. C'est ici que se termine la transaction :
`commit()` (appelé une fois, à la fin, par la route qui écrit) et `rollback()`.
"""

# pylint: disable=too-many-instance-attributes

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.database import get_db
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

    def commit(self) -> None:
        """Valide la transaction. Une route qui écrit l'appelle une seule fois, à la fin (dossier, § 5.1.1)."""
        self._session.commit()

    def rollback(self) -> None:
        """Annule la transaction en cours."""
        self._session.rollback()


def get_depots(session: Annotated[Session, Depends(get_db)]) -> Depots:
    """Dépendance FastAPI : les dépôts de la requête, bâtis sur sa session (`get_db`, une par requête)."""
    return Depots(session)


DepotsRequete = Annotated[Depots, Depends(get_depots)]
