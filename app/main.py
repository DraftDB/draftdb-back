from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import API_PREFIX
from app.repositories import FabriqueDepotsRequete
from app.routers import (
    auth,
    coherence,
    discussions,
    disposition,
    health,
    imports,
    ouverture,
    participants,
    prise_de_main,
    projets,
    relations,
    scripts,
    tables,
    temps_reel,
    versions,
)
from app.services.gardien_main import GardienMain
from app.services.temps_reel import GestionnaireSeances


async def _repondre_validation(requete: Request, erreur: Exception) -> JSONResponse:  # ruff: ignore[unused-async]
    """422 habituel de FastAPI ; sur les routes des comptes, sans `input`, qui recopierait le mot de passe saisi."""
    erreurs = erreur.errors() if isinstance(erreur, RequestValidationError) else []
    if requete.url.path.startswith(f"{API_PREFIX}/auth/"):
        erreurs = [{cle: valeur for cle, valeur in e.items() if cle != "input"} for e in erreurs]
    return JSONResponse({"detail": jsonable_encoder(erreurs)}, status_code=422)


def create_app() -> FastAPI:
    application = FastAPI(
        title="DraftDB API",
        version="1.2.0",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=f"{API_PREFIX}/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )

    application.add_exception_handler(RequestValidationError, _repondre_validation)

    # Séances temps réel en mémoire : une seule instance du serveur.
    application.state.seances = GestionnaireSeances()
    gardien = GardienMain(application.state.seances)
    application.state.gardien = gardien

    async def garder_la_main(fabrique: FabriqueDepotsRequete) -> AsyncIterator[None]:
        """Le gardien travaille du démarrage à l'arrêt du serveur, tant que l'engine est ouvert."""
        async with gardien.en_service(fabrique):
            yield  # ruff: ignore[yield-in-context-manager-in-async-generator] : FastAPI referme le générateur

    # Toutes les routes sont sous /api. Pour ajouter une route : créer
    # app/routers/<sujet>.py puis l'inclure ici (ex. projets.py pour DRAFTDB-8).
    api = APIRouter(prefix=API_PREFIX)
    api.include_router(auth.router)
    api.include_router(coherence.router)
    api.include_router(discussions.router)
    api.include_router(disposition.router)
    api.include_router(health.router)
    api.include_router(imports.router)
    api.include_router(ouverture.router)
    api.include_router(participants.router)
    api.include_router(prise_de_main.router)
    api.include_router(projets.router)
    api.include_router(relations.router)
    api.include_router(scripts.router)
    api.include_router(tables.router)
    api.include_router(temps_reel.router, dependencies=[Depends(garder_la_main, scope="lifespan")])
    api.include_router(versions.router)
    application.include_router(api)
    return application


app = create_app()
