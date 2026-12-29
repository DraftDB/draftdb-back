from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends

from app.diffusion import SeancesRequete
from app.repositories import DepotsRequete
from app.routers.versions import GetProjetConsultable
from app.schemas.participants import Invitation, ListeParticipants, Participant
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.temps_reel import ParticipantAjoute
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_responsable
from app.services.participants import inviter_participant, lister_participants

router = APIRouter(tags=["Participants"])


async def projet_administrable(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet en le verrouillant, puis exige le rôle de responsable (EX-08).

    C'est une dépendance pour que les droits soient contrôlés avant la validation du corps (401, 404, 403, puis 422).
    """
    projet = await charger_projet(depots, id_projet, verrouiller=True)
    exiger_responsable(projet, id_utilisateur)
    return projet


GetProjetAdministrable = Annotated[ProjetOuvertComplet, Depends(projet_administrable)]


@router.post(
    "/projets/{id_projet}/participants",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Inviter un participant (CU 1.2)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas le responsable du projet"},
        404: {"description": "Projet introuvable (texte), ou aucun compte pour ce login (UTILISATEUR_INCONNU)"},
        409: {"description": "Participe déjà au projet (DEJA_PARTICIPANT)"},
        422: {
            "description": "Login ou rôle absent ou invalide ; aucun rôle (AUCUN_ROLE, RG-06) ; "
            "valeur refusée par la base",
        },
    },
)
async def inviter(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    invitation: Invitation,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetAdministrable,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> Participant:
    """Ajoute un compte existant au projet, avec au moins un rôle. Le login est comparé exactement."""
    participant = await inviter_participant(depots, projet, id_utilisateur, invitation)
    # La tâche part après la validation de la transaction : rien n'est annoncé si elle échoue.
    taches.add_task(seances.notifier, projet.id_projet, ParticipantAjoute(participant=participant))
    return participant


@router.get(
    "/projets/{id_projet}/participants",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Lister les participants du projet (CU 1.2)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "L'utilisateur ne participe pas au projet"},
        404: {"description": "Projet introuvable"},
        422: {"description": "Identifiant de projet invalide (pas un UUID)"},
    },
)
async def lister(
    depots: DepotsRequete,
    projet: GetProjetConsultable,
) -> ListeParticipants:
    """Renvoie le responsable en premier, puis les autres participants par login. Ouvert à tout participant."""
    return await lister_participants(depots, projet)
