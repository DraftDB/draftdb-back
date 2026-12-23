"""Socle asynchrone (app/database.py) : configuration, engine, fabrique de sessions, cycle de vie, dépendance."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.database import AsyncDBSession, DBEngine, construire_engine_async, get_session_async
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
    engine = construire_engine_async(_reglages(db_pool_size=3, db_max_overflow=7))

    assert engine.pool.size() == 3
    assert engine.pool._max_overflow == 7  # noqa: SLF001 (pas d'accesseur public)


def test_les_options_remplacent_les_reglages_par_defaut():
    engine = construire_engine_async(_reglages(), poolclass=NullPool)

    assert isinstance(engine.pool, NullPool)


async def test_la_session_ne_perime_pas_les_objets_au_commit():
    engine = construire_engine_async(_reglages())
    sessions = get_session_async(engine)

    session = await anext(sessions)

    assert session.sync_session.expire_on_commit is False
    await sessions.aclose()
    await engine.dispose()


# FastAPI ne démarre les dépendances de portée « lifespan » que si le lifespan de l'application tourne et que son état
# est transmis aux requêtes : `httpx.ASGITransport` ne le fait pas, `TestClient` utilisé comme gestionnaire de contexte
# oui. Ces deux tests sont donc synchrones : le client lance sa propre boucle d'événements, pour l'engine comme pour la
# requête.


@pytest.mark.integration
def test_l_engine_est_cree_au_demarrage_puis_ferme_a_l_arret():
    """Dépendance de portée « lifespan » : un seul engine pour toute l'application, fermé à son arrêt."""
    application = FastAPI()
    engines = []

    @application.get("/_test/engine")
    async def _route(engine: DBEngine) -> dict:
        engines.append(engine)
        async with engine.connect() as connexion:
            return {"valeur": (await connexion.execute(text("SELECT 42"))).scalar_one()}

    with TestClient(application) as http:
        premiere = http.get("/_test/engine")
        seconde = http.get("/_test/engine")
        pool_en_service = engines[0].pool

    assert premiere.json() == seconde.json() == {"valeur": 42}
    assert engines[0] is engines[1]  # le même engine pour toutes les requêtes
    assert engines[0].pool is not pool_en_service  # dispose() a remplacé le pool : les connexions ont été rendues


@pytest.mark.integration
def test_get_session_async_donne_une_session_par_requete():
    application = create_app()
    sessions = []

    @application.get("/_test/session")
    async def _route(db: AsyncDBSession) -> dict:
        sessions.append(db)
        return {"valeur": (await db.execute(text("SELECT 42"))).scalar_one()}

    with TestClient(application) as http:
        premiere = http.get("/_test/session")
        seconde = http.get("/_test/session")

    assert premiere.json() == {"valeur": 42}
    assert seconde.status_code == 200
    assert sessions[0] is not sessions[1]


@pytest.mark.integration
async def test_la_session_de_test_n_ecrit_rien_pour_de_bon(db_session, engine_async):
    """`commit()` dans la session de test ne valide rien : une autre connexion ne voit pas la ligne."""
    await db_session.execute(
        text("INSERT INTO utilisateur (id_utilisateur, login, empreinte_mdp) VALUES (gen_random_uuid(), :l, 'x')"),
        {"l": "essai-socle-async"},
    )
    await db_session.commit()
    vue_par_la_session = text("SELECT count(*) FROM utilisateur WHERE login = 'essai-socle-async'")

    assert (await db_session.execute(vue_par_la_session)).scalar_one() == 1
    async with engine_async.connect() as autre:
        assert (await autre.execute(vue_par_la_session)).scalar_one() == 0


# --- Erreurs de la base vues à travers asyncpg ---------------------------------------------------------------------
# Les services attendent `ValeurRefusee` (DataError, donc 422) et `ContrainteViolee` (IntegrityError) : asyncpg ne
# les donne pas tels quels, l'engine les redresse (`_classer_valeur_refusee`, `nom_contrainte`).


@pytest.mark.integration
async def test_un_caractere_nul_est_une_valeur_refusee(db_session):
    from app.repositories import ValeurRefusee

    with pytest.raises(ValeurRefusee):
        await db_session.execute(text("SELECT CAST(:v AS text)"), {"v": "x\x00y"})


@pytest.mark.integration
async def test_une_contrainte_violee_cite_son_nom(db_session, monde):
    from app.repositories import ContrainteViolee
    from app.services.ecritures import nom_contrainte

    requete = text("INSERT INTO participation (id_utilisateur, id_projet, est_concepteur) VALUES (:u, :p, true)")
    with pytest.raises(ContrainteViolee) as erreur:
        await db_session.execute(requete, {"u": monde["responsable"], "p": monde["projet"]})  # déjà participant

    assert nom_contrainte(erreur.value) == "participation_pkey"
