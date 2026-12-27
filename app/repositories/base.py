"""Socle des dépôts : chacun garde la session SQL de la requête et ne la montre à personne."""

# pylint: disable=too-few-public-methods

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.modeles import Base


def toutes_les_colonnes(modele: type[Base]) -> list[InstrumentedAttribute]:
    """Toutes les colonnes d'un modèle (l'équivalent de « t.* »), lues comme des valeurs et non comme des objets.

    Les lignes n'entrent pas dans la session : une lecture faite après une écriture du même service relit la base.
    """
    return [getattr(modele, attribut.key) for attribut in inspect(modele).column_attrs]


class Repository:  # ruff: ignore[class-as-data-structure]
    """Classe de base d'un dépôt (couche de persistance).

    Un dépôt est le seul endroit qui connaît SQLAlchemy : il écrit les requêtes et renvoie des valeurs simples
    (dictionnaires, listes, nombres, booléens). Les services, eux, n'ont ni session ni requête (dossier, § 5.3).
    Tous les dépôts d'une requête partagent la même session, donc la même transaction.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._db = session
