"""Connexion à la base PostgreSQL de l'application.
Le schéma est défini par db/01_schema.sql : l'API utilise les tables existantes,
elle ne les crée pas.

L'accès est **asynchrone** (SQLAlchemy + asyncpg) : ``lifespan`` crée l'engine au démarrage de l'application,
``get_session_async`` fournit une session par requête (``AsyncDBSession``), que ``get_depots`` confie aux dépôts.
"""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from sqlalchemy import event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.exc import DataError, DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings, get_settings


def _classer_valeur_refusee(contexte: ExceptionContext) -> Exception | None:
    """Range les refus de valeur du serveur (SQLSTATE 22xxx) parmi les `DataError`, comme le faisait psycopg.

    SQLAlchemy ne traduit pas ces erreurs pour asyncpg : un caractère NUL, un texte trop long ou un nombre hors limites
    arrivent en `DBAPIError` générique, que les services (qui attendent une `DataError`, donc un 422) ne reconnaîtraient
    pas : ce serait un 500. L'erreur du pilote est dans `__cause__` de l'erreur d'origine.
    """
    erreur = contexte.sqlalchemy_exception
    if erreur is None or type(erreur) is not DBAPIError:  # pylint: disable=unidiomatic-typecheck
        return None  # déjà classée (IntegrityError, ProgrammingError…) : on n'y touche pas
    origine = contexte.original_exception
    code = getattr(origine, "sqlstate", None) or getattr(getattr(origine, "__cause__", None), "sqlstate", None)
    if isinstance(code, str) and code.startswith("22"):
        return DataError(
            contexte.statement,
            contexte.parameters,
            origine,
            connection_invalidated=contexte.is_disconnect,
        )
    return None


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
    engine = create_async_engine(reglages.database_url_async, **arguments)  # type: ignore[arg-type]
    event.listen(engine.sync_engine, "handle_error", _classer_valeur_refusee)
    return engine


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

    Aucun commit automatique : une route qui écrit appelle ``await db.commit()`` elle-même.
    Sans commit, la fermeture de la session annule la transaction (rollback).
    """
    session: AsyncSession = request.app.state.sessions_async()
    try:
        yield session
    finally:
        await session.close()  # rend la connexion au pool ; annule la transaction si rien n'a été validé


AsyncDBSession = Annotated[AsyncSession, Depends(get_session_async)]
