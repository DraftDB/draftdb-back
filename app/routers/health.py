from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import AsyncDBSession

router = APIRouter(tags=["Santé"])


class HealthResponse(BaseModel):
    status: str
    database: str


@router.get(
    "/health",
    responses={503: {"description": 'Base de données injoignable : {"detail": "database indisponible"}'}},
    summary="Vérifier que l'API et la base répondent",
)
async def health(db: AsyncDBSession) -> HealthResponse:
    """Vérifie que l'API répond et que la base accepte une requête. Route publique : aucune identification.

    Répond 503 si la base est injoignable. Rien n'est écrit.
    """
    try:
        await db.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as err:  # asyncpg ne range pas « connexion refusée » parmi les erreurs SQLAlchemy
        raise HTTPException(
            status_code=503,
            detail="database indisponible",
        ) from err
    return HealthResponse(status="ok", database="ok")
