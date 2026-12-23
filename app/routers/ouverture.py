from uuid import UUID

from fastapi import APIRouter

from app.repositories import DepotsRequete
from app.schemas.projets import ProjetOuvert
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant

router = APIRouter(tags=["Projets"])


@router.get(
    "/projets/{id_projet}",
    summary="Ouvrir un projet : dernier état du schéma (CU 1.6)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "L'utilisateur ne participe pas au projet"},
        404: {"description": "Projet introuvable"},
    },
)
async def ouvrir_projet(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvert:
    """Renvoie le projet et le dernier état de son schéma, au format ChartDB (P1). Réservé aux participants (EX-08).

    Les tables et colonnes supprimées (suppression logique, P4) ne sont pas renvoyées. Lecture seule : rien n'est
    écrit et le projet n'est pas verrouillé.
    """
    projet = await charger_projet(depots, id_projet)
    await exiger_participant(depots, projet, id_utilisateur)
    return projet
