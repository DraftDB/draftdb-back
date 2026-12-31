from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks

from app.diffusion import SeancesRequete
from app.repositories import DepotsRequete
from app.routers.versions import GetProjetConsultable
from app.schemas.discussions import Cloture, Discussion, DiscussionOuverture, Reouverture, Reponse
from app.schemas.temps_reel import DiscussionModifiee
from app.security import CurrentUser
from app.services.discussions import (
    cloturer,
    lister_discussions,
    lister_discussions_de_la_version,
    ouvrir_discussion,
    repondre,
    rouvrir,
)

router = APIRouter(tags=["Discussions"])

_REFUS: dict[int | str, dict[str, Any]] = {
    401: {"description": "Utilisateur non identifié"},
    403: {"description": "L'utilisateur ne participe pas au projet"},
    404: {"description": "Projet introuvable"},
}


@router.get(
    "/projets/{id_projet}/discussions",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Lister les discussions du projet (CU 2.8), ou celles d'une version (CU 3.2)",
    responses=_REFUS
    | {
        404: {"description": "Projet introuvable ; version inconnue ou d'un autre projet (VERSION_INTROUVABLE)"},
        422: {"description": "Identifiant de projet ou de version invalide (pas un UUID)"},
    },
)
async def lister(
    depots: DepotsRequete,
    projet: GetProjetConsultable,
    id_version: UUID | None = None,
) -> list[Discussion]:
    """Renvoie tous les fils avec leurs messages : ouverts, réglés, et ceux d'un élément supprimé (EX-12).

    Avec `id_version`, les fils tels qu'ils étaient à la date de cette version : messages et statut d'alors (EX-13).
    """
    if id_version is not None:
        return await lister_discussions_de_la_version(depots, projet.id_projet, id_version)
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


@router.post(
    "/projets/{id_projet}/discussions/{id_discussion}/cloture",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Clôturer une discussion (CU 2.10)",
    responses=_REFUS
    | {
        404: {"description": "Projet introuvable, ou discussion introuvable (DISCUSSION_INTROUVABLE)"},
        409: {"description": "Discussion déjà réglée (DISCUSSION_REGLEE)"},
        422: {"description": "Identifiant ou décision invalide ; valeur refusée par la base"},
    },
)
async def marquer_reglee(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_discussion: UUID,
    cloture: Cloture,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConsultable,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> Discussion:
    """Marque la discussion comme réglée, avec la décision prise si elle est donnée. Rien n'est effacé."""
    discussion = await cloturer(depots, projet.id_projet, id_discussion, id_utilisateur, cloture)
    taches.add_task(seances.notifier, projet.id_projet, DiscussionModifiee(discussion=discussion))
    return discussion


@router.post(
    "/projets/{id_projet}/discussions/{id_discussion}/reouverture",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Rouvrir une discussion (CU 2.11)",
    responses=_REFUS
    | {
        404: {"description": "Projet introuvable, ou discussion introuvable (DISCUSSION_INTROUVABLE)"},
        409: {"description": "Discussion déjà ouverte (DISCUSSION_OUVERTE)"},
        422: {"description": "Identifiant ou raison invalide ; valeur refusée par la base"},
    },
)
async def marquer_ouverte(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_discussion: UUID,
    reouverture: Reouverture,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConsultable,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> Discussion:
    """Rend le fil de nouveau ouvert aux réponses. La décision notée à la clôture y reste."""
    discussion = await rouvrir(depots, projet.id_projet, id_discussion, id_utilisateur, reouverture)
    taches.add_task(seances.notifier, projet.id_projet, DiscussionModifiee(discussion=discussion))
    return discussion
