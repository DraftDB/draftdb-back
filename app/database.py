"""Connexion à la base PostgreSQL de l'application.
Le schéma est défini par db/01_schema.sql : l'API utilise les tables existantes,
elle ne les crée pas.

Deux accès coexistent le temps de la migration vers l'asynchrone :

- l'accès **synchrone** (``get_engine``, ``get_db``), encore utilisé par les services ;
- l'accès **asynchrone** (``creer_engine_async``, ``get_session_async``), créé au démarrage de l'application
  (``lifespan``) et utilisé pour l'instant par ``/api/health`` seulement.
"""

from collections.abc import AsyncGenerator, AsyncIterator, Generator, Iterator
from contextlib import asynccontextmanager, contextmanager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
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


def creer_engine_async(reglages: Settings | None = None, **options: object) -> AsyncEngine:
    """Crée l'engine asynchrone (SQLAlchemy + asyncpg) avec le pool réglé par la configuration.

    Les ``options`` remplacent les réglages par défaut : les tests passent par exemple ``poolclass=NullPool``,
    car une connexion asyncpg est liée à la boucle d'événements qui l'a ouverte.
    """
    reglages = reglages or get_settings()
    arguments: dict[str, object] = {"pool_pre_ping": True}  # une connexion coupée est détectée avant usage
    if "poolclass" not in options:  # pool_size et max_overflow n'existent pas pour NullPool, par exemple
        arguments |= {"pool_size": reglages.db_pool_size, "max_overflow": reglages.db_max_overflow}
    arguments |= options
    return create_async_engine(reglages.database_url_async, **arguments)  # type: ignore[arg-type]


def creer_fabrique_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Fabrique de sessions asynchrones.

    ``expire_on_commit=False`` : après ``await db.commit()``, les attributs des objets déjà chargés restent lisibles.
    Sans cela, les relire déclencherait une requête implicite, interdite en asynchrone (erreur MissingGreenlet).
    """
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
    """Crée l'engine au démarrage de l'application et le ferme à l'arrêt (ses connexions sont alors rendues).

    L'engine et la fabrique de sessions sont rangés dans ``application.state`` : pas de variable globale, et chaque
    application (celle de l'API, celles des tests) a les siens.
    """
    engine = creer_engine_async()
    application.state.engine_async = engine
    application.state.sessions_async = creer_fabrique_sessions(engine)
    try:
        yield
    finally:
        await engine.dispose()


async def get_session_async(request: Request) -> AsyncIterator[AsyncSession]:
    """Dépendance FastAPI : une session asynchrone par requête, fermée à la fin.

    Comme ``get_db``, aucun commit automatique : une route qui écrit appelle ``await db.commit()`` elle-même.
    Sans commit, la fermeture de la session annule la transaction (rollback).
    """
    session: AsyncSession = request.app.state.sessions_async()
    try:
        yield session
    finally:
        await session.close()  # rend la connexion au pool ; annule la transaction si rien n'a été validé


AsyncDBSession = Annotated[AsyncSession, Depends(get_session_async)]
