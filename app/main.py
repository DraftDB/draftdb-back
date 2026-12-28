from fastapi import APIRouter, FastAPI

from app.config import API_PREFIX
from app.routers import (
    disposition,
    health,
    imports,
    ouverture,
    participants,
    projets,
    relations,
    tables,
    temps_reel,
    versions,
)
from app.services.temps_reel import GestionnaireSeances


def create_app() -> FastAPI:
    application = FastAPI(
        title="DraftDB API",
        version="1.2.0",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=f"{API_PREFIX}/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )

    # Séances temps réel en mémoire : une seule instance du serveur.
    application.state.seances = GestionnaireSeances()

    # Toutes les routes sont sous /api. Pour ajouter une route : créer
    # app/routers/<sujet>.py puis l'inclure ici (ex. projets.py pour DRAFTDB-8).
    # C'est aussi ici que se branchera l'authentification (dependencies=[...]).
    api = APIRouter(prefix=API_PREFIX)
    api.include_router(disposition.router)
    api.include_router(health.router)
    api.include_router(imports.router)
    api.include_router(ouverture.router)
    api.include_router(participants.router)
    api.include_router(projets.router)
    api.include_router(relations.router)
    api.include_router(tables.router)
    api.include_router(temps_reel.router)
    api.include_router(versions.router)
    application.include_router(api)
    return application


app = create_app()
