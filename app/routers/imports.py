from uuid import UUID

from fastapi import APIRouter

from app.diffusion import DIFFUSION
from app.repositories import DepotsRequete
from app.schemas.imports import ImportRequest, ImportResponse
from app.security import CurrentUser
from app.services.importer import importer_diagramme

router = APIRouter(tags=["Import de dump"])


@router.post(
    "/projets/{id_projet}/import",
    status_code=201,
    dependencies=DIFFUSION,
    summary="Importer le diagramme obtenu à partir d'un dump (CU 1.5)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "Pas participant, ou participant non responsable"},
        404: {"description": "Projet introuvable"},
        409: {"description": "Schéma non vide : confirmation requise (confirme_remplacement)"},
        413: {"description": "Fichier trop volumineux"},
        422: {"description": "Diagramme ou requête invalide"},
    },
)
async def importer_dump(
    id_projet: UUID,
    requete: ImportRequest,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ImportResponse:
    """Enregistre le diagramme tiré d'un dump, réservé au responsable du projet. Le dump lui-même n'est jamais reçu.

    Le navigateur envoie le diagramme ChartDB, les caractéristiques du fichier et le rapport d'import ; seuls ceux-ci
    sont conservés (RG-24). Remplacer un schéma non vide demande confirme_remplacement (409 sinon). L'import ne crée
    pas de version.
    """
    return await importer_diagramme(depots, id_projet, id_utilisateur, requete)
