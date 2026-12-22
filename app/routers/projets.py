from fastapi import APIRouter

from app.repositories import DepotsRequete
from app.schemas.projets import ProjetCreation, ProjetCree
from app.security import CurrentUser
from app.services.projets import creer_projet

router = APIRouter(tags=["Projets"])


@router.post(
    "/projets",
    status_code=201,
    summary="Créer un projet (CU 1.1)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        422: {"description": "Nom absent ou invalide, description trop longue, valeur refusée par la base"},
    },
)
async def creer(
    requete: ProjetCreation,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetCree:
    """Crée un projet vide ; le créateur en devient le responsable (RG-04) et le concepteur."""
    projet = await creer_projet(depots, id_utilisateur, requete.nom, requete.description)
    await depots.commit()
    return projet
