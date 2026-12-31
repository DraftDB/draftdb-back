from fastapi import APIRouter

from app.repositories import DepotsRequete
from app.routers.versions import GetProjetVersionnable
from app.schemas.scripts import ExportDemande, ScriptGenere
from app.security import CurrentUser
from app.services.scripts import exporter_schema

router = APIRouter(tags=["Scripts SQL"])


@router.post(
    "/projets/{id_projet}/scripts/creation",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Exporter le schéma en SQL (CU 3.7)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "Ne participe pas au projet, ou n'en est pas le responsable"},
        404: {"description": "Projet ou version introuvable"},
        422: {"description": "Corps invalide ; `SCHEMA_VIDE` ; `SCHEMA_INCOHERENT`, avec la liste des erreurs"},
    },
)
async def exporter(
    demande: ExportDemande,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetVersionnable,
) -> ScriptGenere:
    """Script de création complet pour MySQL ou PostgreSQL, d'une version ou de l'état courant.

    Exporter l'état courant crée d'abord une version automatique : tout fichier livré reste retrouvable. Le script est
    conservé et inscrit au journal, jamais exécuté par l'application.
    """
    return await exporter_schema(depots, projet, id_utilisateur, demande)
