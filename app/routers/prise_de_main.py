from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel

from app.diffusion import GardienRequete
from app.repositories import DepotsRequete
from app.routers.participants import GetProjetAdministrable
from app.routers.tables import GetProjetConcepteur
from app.schemas.prise_de_main import EtatMain
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.temps_reel import MainRefusee
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant
from app.services.gardien_main import GardienMain
from app.services.prise_de_main import (
    accepter_demande,
    annuler_demande,
    demander_main,
    liberer_main,
    refuser_demande,
)

router = APIRouter(tags=["Prise de main"])


async def projet_participant(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet en le verrouillant, puis exige la participation (EX-08)."""
    projet = await charger_projet(depots, id_projet, verrouiller=True)
    await exiger_participant(depots, projet, id_utilisateur)
    return projet


GetProjetParticipant = Annotated[ProjetOuvertComplet, Depends(projet_participant)]

_REFUS: dict[int | str, dict[str, Any]] = {
    401: {"description": "Utilisateur non identifié"},
    404: {"description": "Projet introuvable"},
}
_REFUS_REPONSE = _REFUS | {
    403: {"description": "N'est pas le responsable du projet"},
    404: {"description": "Projet introuvable, ou demande introuvable (DEMANDE_INTROUVABLE)"},
    409: {"description": "Demande déjà acceptée, refusée ou annulée (DEMANDE_TRAITEE)"},
}


def _annoncer(
    taches: BackgroundTasks,
    gardien: GardienMain,
    id_projet: UUID,
    evenement: BaseModel | None = None,
) -> None:
    """Après la validation : l'événement (perte de la main, refus), puis le nouvel état."""
    if evenement is not None:
        taches.add_task(gardien.seances.notifier, id_projet, evenement)
    taches.add_task(gardien.actualiser, id_projet)


@router.post(
    "/projets/{id_projet}/main/demandes",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Demander la main (CU 2.6)",
    responses=_REFUS
    | {
        403: {"description": "N'est pas concepteur du projet"},
        409: {"description": "A déjà la main (MAIN_DEJA_OBTENUE) ou une demande en attente (DEMANDE_DEJA_FAITE)"},
    },
)
async def demander(
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConcepteur,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> EtatMain:
    """La demande attend la réponse du responsable. Le responsable, lui, obtient la main aussitôt."""
    changement = await demander_main(depots, projet, id_utilisateur)
    _annoncer(taches, gardien, projet.id_projet, changement.liberation)
    return changement.etat


@router.delete(
    "/projets/{id_projet}/main/demandes/moi",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Annuler sa demande de main (CU 2.6)",
    responses=_REFUS
    | {
        403: {"description": "Ne participe pas au projet"},
        404: {"description": "Projet introuvable, ou aucune demande en attente (DEMANDE_INTROUVABLE)"},
    },
)
async def annuler(
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetParticipant,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> EtatMain:
    etat = await annuler_demande(depots, projet.id_projet, id_utilisateur)
    _annoncer(taches, gardien, projet.id_projet)
    return etat


@router.post(
    "/projets/{id_projet}/main/demandes/{id_prise}/acceptation",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Accepter une demande de main (CU 2.6)",
    responses=_REFUS_REPONSE,
)
async def accepter(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_prise: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetAdministrable,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> EtatMain:
    """Donne la main au demandeur. Si quelqu'un l'avait, elle lui est retirée."""
    changement = await accepter_demande(depots, projet.id_projet, id_utilisateur, id_prise)
    _annoncer(taches, gardien, projet.id_projet, changement.liberation)
    return changement.etat


@router.post(
    "/projets/{id_projet}/main/demandes/{id_prise}/refus",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Refuser une demande de main (CU 2.6)",
    responses=_REFUS_REPONSE,
)
async def refuser(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_prise: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetAdministrable,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> EtatMain:
    etat, id_demandeur = await refuser_demande(depots, projet.id_projet, id_utilisateur, id_prise)
    _annoncer(taches, gardien, projet.id_projet, MainRefusee(id_utilisateur=id_demandeur))
    return etat


@router.delete(
    "/projets/{id_projet}/main",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Rendre la main (CU 2.7), ou la retirer (CU 2.6)",
    responses=_REFUS
    | {
        403: {"description": "N'a pas la main et n'est pas le responsable du projet"},
        409: {"description": "Personne n'a la main (MAIN_LIBRE)"},
    },
)
async def liberer(
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetParticipant,
    gardien: GardienRequete,
    taches: BackgroundTasks,
) -> EtatMain:
    """Celui qui a la main la rend ; le responsable peut la lui retirer. Rien n'est perdu : tout est déjà enregistré."""
    changement = await liberer_main(depots, projet, id_utilisateur)
    _annoncer(taches, gardien, projet.id_projet, changement.liberation)
    return changement.etat
