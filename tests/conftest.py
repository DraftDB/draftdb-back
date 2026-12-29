import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import jwt
import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.database import construire_engine_async, get_session_async, transaction_de_requete
from app.jetons import signer_jwt
from app.main import app

# Secret propre aux tests : ils ne dépendent pas du JWT_SECRET du .env (Settings n'est lu qu'au premier appel).
os.environ["JWT_SECRET"] = "secret-de-test-0123456789-0123456789"
os.environ["COOKIE_SECURE"] = "true"


class FakeSession:
    """Session asynchrone factice : permet de tester sans base PostgreSQL."""

    async def execute(self, *args, **kwargs):
        return None


# Une connexion asyncpg est liée à la boucle d'événements qui l'a ouverte, et pytest-asyncio donne à chaque test sa
# propre boucle : l'engine est donc créé par test, sans pool (NullPool), au lieu d'être partagé.


@pytest_asyncio.fixture
async def engine_async() -> AsyncIterator[AsyncEngine]:
    engine = construire_engine_async(poolclass=NullPool)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(engine_async) -> AsyncIterator[AsyncSession]:
    """Vraie session PostgreSQL asynchrone, dans une transaction annulée à la fin du test (rien ne reste en base).

    La session rejoint une transaction externe avec un point de sauvegarde : un `commit()` de la route ne valide donc
    rien pour de bon.
    """
    try:
        connexion = await engine_async.connect()
    except (OSError, SQLAlchemyError, ValidationError):
        pytest.skip("Base PostgreSQL indisponible : lancer docker compose up -d et créer le .env")
    transaction = await connexion.begin()
    session = AsyncSession(bind=connexion, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        await session.close()
        await transaction.rollback()
        await connexion.close()


async def _client_http() -> AsyncIterator[httpx.AsyncClient]:
    """`httpx.AsyncClient` appelle l'application dans la boucle du test (contrairement à `TestClient`, qui lance la
    sienne) : la session asynchrone du test et celle de la route restent dans la même boucle."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    """Client HTTP de l'application avec une session factice : pour les tests qui n'ont pas besoin de la base."""
    app.dependency_overrides[get_session_async] = lambda: FakeSession()
    async for http in _client_http():
        yield http


def session_de_la_requete(session_du_test: AsyncSession):
    """Remplace `get_session_async` : une session par requête, comme en production, avec la même fin de requête
    (validée si la route réussit, annulée si elle échoue : `transaction_de_requete`).

    Cette session partage la connexion et la transaction externe du test (`db_session`), dans son propre SAVEPOINT : la
    route voit ce que le test a préparé, et son rollback n'annule que ce qu'elle a écrit (les données préparées par le
    test restent). Rien n'est validé pour de bon : la transaction externe est annulée à la fin du test."""

    async def dependance() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(
            bind=session_du_test.bind, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as session:
            async with transaction_de_requete(session):
                yield session

    return dependance


@pytest_asyncio.fixture
async def client_db(db_session) -> AsyncIterator[httpx.AsyncClient]:
    """Client HTTP de l'application dont la session est une session de la transaction de `db_session`."""
    app.dependency_overrides[get_session_async] = session_de_la_requete(db_session)
    async for http in _client_http():
        yield http


@pytest.fixture
async def monde(db_session):
    """Trois utilisateurs et un projet : responsable, relecteur participant, étranger au projet."""
    ids = {nom: uuid4() for nom in ("responsable", "relecteur", "etranger", "projet")}
    for nom in ("responsable", "relecteur", "etranger"):
        await db_session.execute(
            text("INSERT INTO utilisateur (id_utilisateur, login, empreinte_mdp) VALUES (:id, :login, 'x')"),
            {"id": ids[nom], "login": f"{nom}-{ids[nom]}"[:50]},
        )
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Projet', :r)"),
        {"p": ids["projet"], "r": ids["responsable"]},
    )
    await db_session.execute(
        text(
            "INSERT INTO participation (id_utilisateur, id_projet, est_concepteur, est_relecteur) VALUES (:u, :p, true, false)"
        ),
        {"u": ids["responsable"], "p": ids["projet"]},
    )
    await db_session.execute(
        text(
            "INSERT INTO participation (id_utilisateur, id_projet, est_concepteur, est_relecteur) VALUES (:u, :p, false, true)"
        ),
        {"u": ids["relecteur"], "p": ids["projet"]},
    )
    await db_session.flush()
    return ids


def en_tete(id_utilisateur) -> dict:
    """En-tête d'un utilisateur connecté : un JWT d'accès valable, signé avec le secret des tests."""
    maintenant = datetime.now(UTC)
    jeton = signer_jwt(get_settings(), id_utilisateur, uuid4(), maintenant, maintenant + timedelta(minutes=5))
    return {"Authorization": f"Bearer {jeton}"}


# Identifications refusées (401) sur toute route protégée : absente, illisible, mal signée, mauvais schéma.
EN_TETES_REFUSES = [
    {},
    {"Authorization": "Bearer pas-un-jwt"},
    {
        "Authorization": "Bearer "
        + jwt.encode(
            {"sub": str(uuid4()), "sid": str(uuid4()), "iat": 0, "exp": 4102444800},
            "un-autre-secret-0123456789-0123456789",
            algorithm="HS256",
        )
    },
    {"Authorization": "Basic YTpi"},
]


# Les identifiants ChartDB sont des clés primaires globales en base : pour que les tests ne
# collisionnent jamais avec des données déjà présentes (import manuel, seed...), chaque
# exécution de pytest utilise un suffixe aléatoire. i("t_client") donne par exemple "t_client_a1b2c3".
SUFFIXE = uuid4().hex[:6]


def i(base: str) -> str:
    return f"{base}_{SUFFIXE}"


def _diagramme() -> dict:
    return {
        "id": i("diag1"),
        "name": "Boutique",
        "databaseType": "postgresql",
        "tables": [
            {
                "id": i("t_client"),
                "name": "client",
                "x": 10,
                "y": 20,
                "color": "#8eb7ff",
                "isView": False,
                "createdAt": 1700000000000,
                "fields": [
                    {
                        "id": i("c_client_id"),
                        "name": "id",
                        "type": {"id": "integer", "name": "integer"},
                        "primaryKey": True,
                        "unique": True,
                        "nullable": False,
                        "increment": True,
                        "createdAt": 1700000000000,
                    },
                    {
                        "id": i("c_client_nom"),
                        "name": "nom",
                        "type": {"id": "varchar", "name": "varchar"},
                        "primaryKey": False,
                        "unique": False,
                        "nullable": False,
                        "characterMaximumLength": "100",
                        "createdAt": 1700000000000,
                    },
                ],
                "indexes": [
                    {
                        "id": i("i_client_pk"),
                        "name": "client_pkey",
                        "unique": True,
                        "fieldIds": [i("c_client_id")],
                        "isPrimaryKey": True,
                        "createdAt": 1700000000000,
                    }
                ],
            },
            {
                "id": i("t_commande"),
                "name": "commande",
                "x": 300,
                "y": 20,
                "color": "#ffb3ba",
                "isView": False,
                "createdAt": 1700000000000,
                "fields": [
                    {
                        "id": i("c_cmd_id"),
                        "name": "id",
                        "type": {"id": "integer", "name": "integer"},
                        "primaryKey": True,
                        "unique": True,
                        "nullable": False,
                        "createdAt": 1700000000000,
                    },
                    {
                        "id": i("c_cmd_client"),
                        "name": "client_id",
                        "type": {"id": "integer", "name": "integer"},
                        "primaryKey": False,
                        "unique": False,
                        "nullable": False,
                        "createdAt": 1700000000000,
                    },
                ],
                "indexes": [],
            },
        ],
        "relationships": [
            {
                "id": i("r_cmd_client"),
                "name": "fk_commande_client",
                "sourceTableId": i("t_commande"),
                "targetTableId": i("t_client"),
                "sourceFieldId": i("c_cmd_client"),
                "targetFieldId": i("c_client_id"),
                "sourceCardinality": "many",
                "targetCardinality": "one",
                "createdAt": 1700000000000,
            },
        ],
        "areas": [
            {"id": i("a1"), "name": "Zone clients", "x": 0, "y": 0, "width": 200, "height": 200, "color": "#fff"}
        ],
        "notes": [],
        "customTypes": [],
        "dependencies": [],
    }


def diagramme_autre() -> dict:
    """Un second diagramme, aux identifiants différents (pour tester le remplacement)."""
    return {
        "id": i("diag2"),
        "name": "Autre",
        "tables": [
            {
                "id": i("t_autre"),
                "name": "autre",
                "fields": [
                    {"id": i("c_autre_id"), "name": "id", "type": {"id": "uuid"}, "primaryKey": True, "nullable": False}
                ],
            }
        ],
    }


def diagramme_exemple(**remplacements) -> dict:
    d = _diagramme()
    d.update(remplacements)
    return d


def corps_import(diagramme: dict | None = None, **remplacements) -> dict:
    corps = {
        "confirme_remplacement": False,
        "fichier": {"nom": "dump.sql", "dialecte": "postgresql", "taille_octets": 2048},
        "diagramme": diagramme or diagramme_exemple(),
        "rapport": {"non_repris": [{"ligne": 42, "type": "INSERT", "raison": "instruction de données"}]},
    }
    corps.update(remplacements)
    return corps
