import pytest
from sqlalchemy.exc import OperationalError

from app.database import get_session_async
from app.main import app


async def test_health_ok(client):
    response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


class _SessionEnPanne:
    def __init__(self, erreur: Exception) -> None:
        self._erreur = erreur

    async def execute(self, *args, **kwargs):
        raise self._erreur


@pytest.mark.parametrize(
    "erreur",
    [
        OperationalError("SELECT 1", {}, Exception("connexion refusée")),
        ConnectionRefusedError(61, "Connect call failed"),  # ce que lève asyncpg quand la base est arrêtée
    ],
    ids=["erreur SQLAlchemy", "connexion refusée (asyncpg)"],
)
async def test_health_base_indisponible(client, erreur):
    app.dependency_overrides[get_session_async] = lambda: _SessionEnPanne(erreur)

    response = await client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"detail": "database indisponible"}


@pytest.mark.integration
async def test_health_avec_la_vraie_base(client_db):
    """La route asynchrone interroge PostgreSQL pour de bon, par asyncpg."""
    response = await client_db.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_swagger_sous_le_prefixe_api(client):
    assert (await client.get("/api/docs")).status_code == 200

    chemins = (await client.get("/api/openapi.json")).json()["paths"]
    assert "/api/health" in chemins
