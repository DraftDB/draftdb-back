from fastapi import APIRouter

from app.repositories import DepotsRequete
from app.schemas.projets import ProjetCreation, ProjetCree, ProjetResume
from app.security import CurrentUser
from app.services.projets import creer_projet, lister_projets

router = APIRouter(tags=["Projets"])


@router.get(
    "/projets",
    summary="Lister mes projets (CU 0.2)",
    responses={401: {"description": "Utilisateur non identifié"}},
)
async def lister(depots: DepotsRequete, id_utilisateur: CurrentUser) -> list[ProjetResume]:
    """Projets dont l'utilisateur est responsable ou participant, avec ses rôles (RG-05, EX-08)."""
    return await lister_projets(depots, id_utilisateur)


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
    return await creer_projet(depots, id_utilisateur, requete.nom, requete.description)
