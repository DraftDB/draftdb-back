"""Socle asynchrone (app/database.py) : configuration, engine, fabrique de sessions, cycle de vie, dépendance."""

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.database import creer_engine_async, creer_fabrique_sessions, get_session_async, lifespan
from app.main import create_app


def _reglages(**remplacements) -> Settings:
    valeurs = {"postgres_user": "u", "postgres_password": "p", "postgres_db": "d", "postgres_host": "h"}
    return Settings(_env_file=None, **{**valeurs, **remplacements})


def test_les_deux_urls_ne_different_que_par_le_pilote():
    reglages = _reglages(postgres_port=5433)

    assert reglages.database_url.drivername == "postgresql+psycopg"
    assert reglages.database_url_async.drivername == "postgresql+asyncpg"
    assert reglages.database_url.set(drivername="x") == reglages.database_url_async.set(drivername="x")


def test_le_pool_suit_la_configuration():
    engine = creer_engine_async(_reglages(db_pool_size=3, db_max_overflow=7))

    assert engine.pool.size() == 3
    assert engine.pool._max_overflow == 7  # noqa: SLF001 (pas d'accesseur public)


def test_les_options_remplacent_les_reglages_par_defaut():
    engine = creer_engine_async(_reglages(), poolclass=NullPool)

    assert isinstance(engine.pool, NullPool)


def test_la_fabrique_ne_perime_pas_les_objets_au_commit():
    fabrique = creer_fabrique_sessions(creer_engine_async(_reglages()))

    assert fabrique.kw["expire_on_commit"] is False


@pytest.mark.integration
async def test_le_lifespan_cree_puis_ferme_l_engine():
    application = FastAPI()

    async with lifespan(application):
        engine = application.state.engine_async
        async with application.state.sessions_async() as session:
            assert (await session.execute(text("SELECT 1"))).scalar_one() == 1

    # Après l'arrêt, l'engine est fermé : son pool a été vidé (dispose() le remplace par un pool neuf, donc vide).
    assert engine.pool.checkedout() == 0


@pytest.mark.integration
async def test_get_session_async_donne_une_session_par_requete():
    application = create_app()
    sessions = []

    @application.get("/_test/session")
    async def _route(db: AsyncSession = Depends(get_session_async)) -> dict:  # noqa: B008
        sessions.append(db)
        return {"valeur": (await db.execute(text("SELECT 42"))).scalar_one()}

    async with lifespan(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            premiere = await http.get("/_test/session")
            seconde = await http.get("/_test/session")

    assert premiere.json() == {"valeur": 42}
    assert seconde.status_code == 200
    assert sessions[0] is not sessions[1]


@pytest.mark.integration
async def test_la_session_de_test_n_ecrit_rien_pour_de_bon(db_session_async, engine_async):
    """`commit()` dans la session de test ne valide rien : une autre connexion ne voit pas la ligne."""
    await db_session_async.execute(
        text("INSERT INTO utilisateur (id_utilisateur, login, empreinte_mdp) VALUES (gen_random_uuid(), :l, 'x')"),
        {"l": "essai-socle-async"},
    )
    await db_session_async.commit()
    vue_par_la_session = text("SELECT count(*) FROM utilisateur WHERE login = 'essai-socle-async'")

    assert (await db_session_async.execute(vue_par_la_session)).scalar_one() == 1
    async with engine_async.connect() as autre:
        assert (await autre.execute(vue_par_la_session)).scalar_one() == 0
