from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks

from app.diffusion import SeancesRequete
from app.repositories import DepotsRequete
from app.routers.versions import GetProjetConsultable
from app.schemas.discussions import Discussion, DiscussionOuverture, Reponse
from app.schemas.temps_reel import DiscussionModifiee
from app.security import CurrentUser
from app.services.discussions import lister_discussions, ouvrir_discussion, repondre

router = APIRouter(tags=["Discussions"])

_REFUS: dict[int | str, dict[str, Any]] = {
    401: {"description": "Utilisateur non identifié"},
    403: {"description": "L'utilisateur ne participe pas au projet"},
    404: {"description": "Projet introuvable"},
}


@router.get(
    "/projets/{id_projet}/discussions",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Lister les discussions du projet (CU 2.8)",
    responses=_REFUS,
)
async def lister(depots: DepotsRequete, projet: GetProjetConsultable) -> list[Discussion]:
    """Renvoie tous les fils avec leurs messages : ouverts, réglés, et ceux d'un élément supprimé (EX-12)."""
    return await lister_discussions(depots, projet.id_projet)


@router.post(
    "/projets/{id_projet}/discussions",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Ouvrir une discussion sur une table ou une colonne (CU 2.8)",
    responses=_REFUS
    | {
        404: {
            "description": "Projet introuvable ; élément inconnu, supprimé ou d'un autre projet (ELEMENT_INTROUVABLE)",
        },
        422: {"description": "Élément ou message absent ou invalide ; valeur refusée par la base"},
    },
)
async def ouvrir(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    ouverture: DiscussionOuverture,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConsultable,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> Discussion:
    """Ouvert à tout participant, même pendant une prise de main (RG-29)."""
    discussion = await ouvrir_discussion(depots, projet.id_projet, id_utilisateur, ouverture)
    # La tâche part après la validation de la transaction : rien n'est annoncé si elle échoue.
    taches.add_task(seances.notifier, projet.id_projet, DiscussionModifiee(discussion=discussion))
    return discussion


@router.post(
    "/projets/{id_projet}/discussions/{id_discussion}/messages",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Répondre dans une discussion (CU 2.9)",
    responses=_REFUS
    | {
        404: {"description": "Projet introuvable, ou discussion introuvable (DISCUSSION_INTROUVABLE)"},
        409: {"description": "Discussion réglée (DISCUSSION_REGLEE)"},
        422: {"description": "Identifiant ou message absent ou invalide ; valeur refusée par la base"},
    },
)
async def ajouter_reponse(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_discussion: UUID,
    reponse: Reponse,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConsultable,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> Discussion:
    """Ajoute un message au fil et le renvoie en entier. Il faut rouvrir une discussion réglée pour y répondre."""
    discussion = await repondre(depots, projet.id_projet, id_discussion, id_utilisateur, reponse)
    taches.add_task(seances.notifier, projet.id_projet, DiscussionModifiee(discussion=discussion))
    return discussion
