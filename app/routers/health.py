from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db

router = APIRouter(tags=["Santé"])


class HealthResponse(BaseModel):
    status: str
    database: str


@router.get(
    "/health",
    responses={503: {"description": 'Base de données injoignable : {"detail": "database indisponible"}'}},
    summary="Vérifier que l'API et la base répondent",
)
def health(db: Annotated[Session, Depends(get_db)]) -> HealthResponse:
    """Vérifie que l'API répond et que la base accepte une requête. Route publique : aucune identification.

    Répond 503 si la base est injoignable. Rien n'est écrit.
    """
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as err:
        raise HTTPException(
            status_code=503,
            detail="database indisponible",
        ) from err
    return HealthResponse(status="ok", database="ok")
