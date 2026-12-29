from fastapi import APIRouter

from app.diffusion import DIFFUSION
from app.repositories import DepotsRequete
from app.routers.tables import GetProjetModifiable
from app.schemas.disposition import DispositionModification, DispositionModifiee
from app.security import CurrentUser
from app.services.disposition import modifier_disposition

router = APIRouter(tags=["Disposition"])


@router.patch(
    "/projets/{id_projet}/disposition",  # ruff: ignore[fast-api-unused-path-parameter]
    dependencies=DIFFUSION,
    summary="Enregistrer la position, la largeur et la couleur de tables (CU 1.2)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas concepteur du projet"},
        404: {"description": "Projet introuvable (texte), ou table introuvable (TABLE_INTROUVABLE)"},
        422: {"description": "Liste vide ou de plus de 500 tables, doublon, aucune propriété, valeur invalide"},
    },
)
async def modifier(
    modification: DispositionModification,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetModifiable,
) -> DispositionModifiee:
    """À appeler **au relâchement** de la souris : un geste, même sur plusieurs tables, est une seule opération."""
    return await modifier_disposition(depots, projet, id_utilisateur, modification)
