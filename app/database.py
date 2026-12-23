"""Connexion à la base PostgreSQL de l'application.
Le schéma est défini par db/01_schema.sql : l'API utilise les tables existantes,
elle ne les crée pas.

Deux accès coexistent le temps de la migration vers l'asynchrone :

- l'accès **synchrone** (``get_engine``, ``get_db``), encore utilisé par les services ;
- l'accès **asynchrone**, utilisé pour l'instant par ``/api/health`` seulement : l'engine est une dépendance FastAPI
  de portée « lifespan » (``DBEngine``, créée une fois au démarrage, fermée à l'arrêt) et la session une dépendance
  par requête (``AsyncDBSession``) qui s'appuie sur elle.
"""

from collections.abc import AsyncIterator, Generator, Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import Session

from app.config import Settings, get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@contextmanager
def transaction_de_requete(session: Session) -> Generator[Session]:
    """Une requête = une transaction : validée une seule fois si la route réussit, annulée si elle échoue.

    Toutes les écritures de la requête (celles des services, d'un ou de plusieurs dépôts) forment donc un bloc : tout ou
    rien. Les routes et les services n'appellent jamais ``commit()``. Une erreur, y compris un refus (``HTTPException``,
    422 par exemple), annule tout. Les tests réutilisent ce gestionnaire pour leur session (``tests/conftest.py``).
    """
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI : une session par requête, validée à la fin de la route (``transaction_de_requete``)."""
    with Session(get_engine()) as session, transaction_de_requete(session):
        yield session


# scope="function" : la validation (après le yield) a lieu juste après la route, AVANT l'envoi de la réponse. Avec la
# portée par défaut (« request »), le client recevrait le 201 avant que la base ait validé, et un échec du commit
# resterait invisible pour lui.
DBSession = Annotated[Session, Depends(get_db, scope="function")]


# --- Accès asynchrone ---------------------------------------------------------------------------------------------


def construire_engine_async(reglages: Settings | None = None, **options: object) -> AsyncEngine:
    """Construit l'engine asynchrone (SQLAlchemy + asyncpg) avec le pool réglé par la configuration.

    Les ``options`` remplacent les réglages par défaut : les tests passent par exemple ``poolclass=NullPool``,
    car une connexion asyncpg est liée à la boucle d'événements qui l'a ouverte.
    """
    reglages = reglages or get_settings()
    arguments: dict[str, object] = {"pool_pre_ping": True}  # une connexion coupée est détectée avant usage
    if "poolclass" not in options:  # pool_size et max_overflow n'existent pas pour NullPool, par exemple
        arguments |= {"pool_size": reglages.db_pool_size, "max_overflow": reglages.db_max_overflow}
    arguments |= options
    return create_async_engine(reglages.database_url_async, **arguments)  # type: ignore[arg-type]


async def creer_engine_async() -> AsyncIterator[AsyncEngine]:
    """Dépendance de portée « lifespan » : l'engine est créé une fois au démarrage et fermé à l'arrêt.

    Les connexions du pool sont rendues à la fermeture (``dispose``). L'engine n'est stocké nulle part : les routes et
    les autres dépendances le reçoivent par ``DBEngine``, et FastAPI en garde la valeur pour toute la durée de vie de
    l'application (chaque application, celle de l'API comme celles des tests, a donc le sien).
    """
    engine = construire_engine_async()
    try:
        yield engine
    finally:
        await engine.dispose()


DBEngine = Annotated[AsyncEngine, Depends(creer_engine_async, scope="lifespan")]


async def get_session_async(engine: DBEngine) -> AsyncIterator[AsyncSession]:
    """Dépendance FastAPI : une session asynchrone par requête, fermée à la fin.

    Comme ``get_db``, aucun commit automatique : une route qui écrit appelle ``await db.commit()`` elle-même.
    Sans commit, la fermeture de la session annule la transaction (rollback).

    ``expire_on_commit=False`` : après ``await db.commit()``, les attributs des objets déjà chargés restent lisibles.
    Sans cela, les relire déclencherait une requête implicite, interdite en asynchrone (erreur MissingGreenlet).
    """
    session = AsyncSession(engine, expire_on_commit=False)
    try:
        yield session
    finally:
        await session.close()  # rend la connexion au pool ; annule la transaction si rien n'a été validé


AsyncDBSession = Annotated[AsyncSession, Depends(get_session_async)]
