from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path

from app.diffusion import GardienRequete, SeancesRequete
from app.repositories import DepotsRequete
from app.routers.versions import GetProjetConsultable
from app.schemas.participants import (
    Invitation,
    ListeParticipants,
    ModificationRoles,
    Participant,
    ParticipantModifie,
    ParticipantRetrait,
    Transmission,
    TransmissionFaite,
)
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.temps_reel import (
    AccesRetire,
    MainLiberee,
    ParticipantAjoute,
    ParticipantRetire,
    ResponsableTransmis,
    RolesModifies,
)
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_responsable
from app.services.participants import (
    inviter_participant,
    lister_participants,
    modifier_roles,
    retirer_participant,
    transmettre_responsable,
)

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
        404: {"description": "Projet introuvable"},
        409: {"description": "Participe déjà au projet (DEJA_PARTICIPANT)"},
        422: {
            "description": "Login ou rôle absent ou invalide ; aucun rôle (AUCUN_ROLE, RG-06) ; "
            "aucun compte pour ce login (UTILISATEUR_INCONNU) ; valeur refusée par la base",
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


@router.patch(
    "/projets/{id_projet}/participants/{id_utilisateur}",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Modifier les rôles d'un participant (CU 1.3)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas le responsable du projet"},
        404: {"description": "Projet introuvable ; la personne ne participe pas au projet (PARTICIPANT_INTROUVABLE)"},
        422: {
            "description": "Identifiant ou rôle absent ou invalide ; aucun rôle (AUCUN_ROLE, RG-06) ; "
            "valeur refusée par la base",
        },
    },
)
async def modifier(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    roles: ModificationRoles,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    # La personne visée : dans ce code, `id_utilisateur` désigne l'appelant.
    id_participant: Annotated[UUID, Path(alias="id_utilisateur")],
    projet: GetProjetAdministrable,
    seances: SeancesRequete,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> ParticipantModifie:
    """Remplace les deux rôles d'un participant. Le changement vaut dès la requête suivante."""
    resultat = await modifier_roles(depots, projet, id_utilisateur, id_participant, roles)
    # Les tâches partent dans l'ordre, après la validation de la transaction.
    taches.add_task(seances.notifier, projet.id_projet, RolesModifies(participant=resultat.participant))
    if resultat.main_liberee:
        liberation = MainLiberee(id_utilisateur=id_participant, motif="RETIREE")
        taches.add_task(seances.notifier, projet.id_projet, liberation)
    taches.add_task(gardien.actualiser, projet.id_projet)  # sa prise ou sa demande de main a pu prendre fin
    return resultat


@router.delete(
    "/projets/{id_projet}/participants/{id_utilisateur}",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Retirer un participant (CU 1.4)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas le responsable du projet"},
        404: {"description": "Projet introuvable ; la personne ne participe pas au projet (PARTICIPANT_INTROUVABLE)"},
        409: {"description": "La personne est le responsable du projet (RESPONSABLE_NON_RETIRABLE)"},
        422: {"description": "Identifiant invalide (pas un UUID) ; valeur refusée par la base"},
    },
)
async def retirer(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    id_participant: Annotated[UUID, Path(alias="id_utilisateur")],
    projet: GetProjetAdministrable,
    seances: SeancesRequete,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> ParticipantRetrait:
    """Retire la personne : son accès cesse aussitôt, ses connexions sont fermées (4403), ses contributions restent."""
    resultat = await retirer_participant(depots, projet, id_utilisateur, id_participant)
    # Les tâches partent dans l'ordre, après la validation de la transaction. La première sort la personne de la
    # séance : les suivantes ne l'atteignent plus.
    acces = AccesRetire(id_projet=projet.id_projet, id_utilisateur=id_participant)
    taches.add_task(seances.notifier, projet.id_projet, acces)
    taches.add_task(seances.notifier, projet.id_projet, ParticipantRetire(id_utilisateur=id_participant))
    if resultat.main_liberee:
        liberation = MainLiberee(id_utilisateur=id_participant, motif="RETRAIT")
        taches.add_task(seances.notifier, projet.id_projet, liberation)
    taches.add_task(gardien.actualiser, projet.id_projet)  # sa prise ou sa demande de main a pu prendre fin
    return resultat


@router.put(
    "/projets/{id_projet}/responsable",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Transmettre le rôle de responsable (CU 1.3)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas le responsable du projet"},
        404: {"description": "Projet introuvable"},
        409: {
            "description": "Confirmation requise, rien n'est modifié. detail = {code: CONFIRMATION_REQUISE, message, "
            "nouveau_responsable: {...}, roles_ancien_apres: {...}}",
        },
        422: {
            "description": "Corps invalide ; se désigne soi-même (DEJA_RESPONSABLE) ; la personne ne participe pas au "
            "projet (NON_PARTICIPANT) ; valeur refusée par la base",
        },
    },
)
async def transmettre(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    transmission: Transmission,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetAdministrable,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> TransmissionFaite:
    """Transmet en deux appels : sans `confirme_transmission`, répond 409 avec les conséquences."""
    if transmission.id_utilisateur == id_utilisateur:
        raise HTTPException(
            status_code=422,
            detail={"code": "DEJA_RESPONSABLE", "message": "Vous êtes déjà le responsable du projet."},
        )
    nouveau, ancien = await transmettre_responsable(depots, projet, id_utilisateur, transmission)
    annonce = ResponsableTransmis(nouveau_responsable=nouveau, ancien_responsable=ancien)
    taches.add_task(seances.notifier, projet.id_projet, annonce)
    return TransmissionFaite(id_responsable=nouveau.id_utilisateur, ancien_responsable=ancien)
