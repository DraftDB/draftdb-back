"""Connexion à la base PostgreSQL de l'application.
Le schéma est défini par db/01_schema.sql : l'API utilise les tables existantes,
elle ne les crée pas.

L'accès est **asynchrone** (SQLAlchemy + asyncpg) : l'engine est une dépendance FastAPI de portée « lifespan »
(``DBEngine``, créée une fois au démarrage, fermée à l'arrêt) ; ``get_session_async`` fournit une session par requête
(``AsyncDBSession``) qui s'appuie sur elle, et que ``get_depots`` confie aux dépôts.
"""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends
from sqlalchemy import event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.exc import DataError, DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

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
    engine = create_async_engine(reglages.database_url_async, **arguments)  # type: ignore[arg-type]
    event.listen(engine.sync_engine, "handle_error", _classer_valeur_refusee)
    return engine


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


@asynccontextmanager
async def transaction_de_requete(session: AsyncSession) -> AsyncGenerator[AsyncSession]:
    """Une requête = une transaction : validée une seule fois si la route réussit, annulée si elle échoue.

    Toutes les écritures de la requête (celles des services, d'un ou de plusieurs dépôts) forment donc un bloc : tout ou
    rien. Les routes et les services n'appellent jamais ``commit()``. Une erreur, y compris un refus (``HTTPException``,
    422 par exemple), annule tout. Les tests réutilisent ce gestionnaire pour leur session (``tests/conftest.py``).
    """
    try:
        yield session
        await session.commit()
    except BaseException:
        await session.rollback()
        raise


async def get_session_async(engine: DBEngine) -> AsyncIterator[AsyncSession]:
    """Dépendance FastAPI : une session asynchrone par requête, validée à la fin de la route, puis fermée.

    ``expire_on_commit=False`` : après le ``commit``, les attributs des objets déjà chargés restent lisibles. Sans cela,
    les relire déclencherait une requête implicite, interdite en asynchrone (erreur MissingGreenlet).
    """
    async with AsyncSession(engine, expire_on_commit=False) as session, transaction_de_requete(session):
        # FastAPI referme ce générateur à la fin de la requête ; la fermeture rend alors la connexion au pool.
        yield session  # ruff: ignore[yield-in-context-manager-in-async-generator]


# scope="function" : la validation (après le yield) a lieu juste après la route, AVANT l'envoi de la réponse. Avec la
# portée par défaut (« request »), le client recevrait le 201 avant que la base ait validé, et un échec du commit
# resterait invisible pour lui.
AsyncDBSession = Annotated[AsyncSession, Depends(get_session_async, scope="function")]
