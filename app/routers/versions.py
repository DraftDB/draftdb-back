from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends

from app.diffusion import SeancesRequete
from app.repositories import DepotsRequete
from app.routers.tables import GetProjetConcepteur
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.temps_reel import VersionModifiee
from app.schemas.versions import DecisionVersion, VersionConsultee, VersionCreation, VersionCreee, VersionResume
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant, exiger_relecteur, exiger_responsable
from app.services.versions import (
    consulter_version,
    creer_version,
    decider_version,
    lister_versions,
    soumettre_version,
)

router = APIRouter(tags=["Versions"])


async def projet_versionnable(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet en le verrouillant (RG-16), puis exige la participation (EX-08) et le rôle de responsable.

    C'est une dépendance pour que les droits soient contrôlés avant la validation du corps : l'ordre
    des réponses est 401, 403, puis 422 (dossier, § 4.9.7). Les deux cas de 403 restent distincts.
    """
    projet = await charger_projet(depots, id_projet, verrouiller=True)
    await exiger_participant(depots, projet, id_utilisateur)
    exiger_responsable(projet, id_utilisateur)
    return projet


GetProjetVersionnable = Annotated[ProjetOuvertComplet, Depends(projet_versionnable)]


async def projet_consultable(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet (sans verrou : lecture seule), puis exige la participation (EX-08, RG-05).

    Tout participant peut consulter les versions, quel que soit son rôle (§ 4.10.10). L'ordre des réponses
    est 401, 403, puis 404 pour la version (§ 4.10.7).
    """
    projet = await charger_projet(depots, id_projet)
    await exiger_participant(depots, projet, id_utilisateur)
    return projet


GetProjetConsultable = Annotated[ProjetOuvertComplet, Depends(projet_consultable)]


async def projet_a_relire(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet en le verrouillant (une seule décision par version, RG-20), puis exige le rôle de relecteur."""
    projet = await charger_projet(depots, id_projet, verrouiller=True)
    await exiger_relecteur(depots, projet, id_utilisateur)
    return projet


GetProjetARelire = Annotated[ProjetOuvertComplet, Depends(projet_a_relire)]


@router.post(
    "/projets/{id_projet}/versions",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Créer une version nommée (CU 3.1)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "Ne participe pas au projet, ou n'en est pas le responsable"},
        404: {"description": "Projet introuvable"},
        422: {
            "description": "Nom ou description absent ou invalide ; nom déjà pris dans le projet ; "
            "valeur refusée par la base",
        },
    },
)
async def creer(
    requete: VersionCreation,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetVersionnable,
) -> VersionCreee:
    """Fige l'état courant du schéma sous un nom, au statut brouillon. La réponse ne contient pas l'instantané."""
    return await creer_version(depots, projet, id_utilisateur, requete)


@router.get(
    "/projets/{id_projet}/versions",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Lister les versions du projet (CU 3.2)",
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
) -> list[VersionResume]:
    """Renvoie les versions nommées et automatiques, de la plus récente à la plus ancienne, sans instantané.

    Liste vide si le projet n'a aucune version. Rien n'est écrit : la liste n'est pas inscrite au journal.
    """
    return await lister_versions(depots, projet.id_projet)


@router.get(
    "/projets/{id_projet}/versions/{id_version}",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Consulter une version antérieure (CU 3.2)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "L'utilisateur ne participe pas au projet"},
        404: {"description": "Version introuvable, ou appartenant à un autre projet"},
        422: {"description": "Identifiant de projet ou de version invalide (pas un UUID)"},
    },
)
async def consulter(
    id_version: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConsultable,
) -> VersionConsultee:
    """Renvoie la version et son diagramme figé (format ChartDB), en lecture seule ; trace un événement CONSULTATION.

    La lecture et l'inscription au journal forment une seule transaction. Le schéma courant, les versions et le
    journal des opérations ne sont jamais modifiés.
    """
    return await consulter_version(depots, projet.id_projet, id_version, id_utilisateur)


@router.post(
    "/projets/{id_projet}/versions/{id_version}/soumission",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Soumettre une version à approbation (CU 3.4)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas concepteur du projet"},
        404: {"description": "Projet introuvable ; version introuvable, ou appartenant à un autre projet"},
        409: {
            "description": "N'est pas une version nommée au statut brouillon (STATUT_INVALIDE) ; "
            "le projet n'a aucun relecteur (AUCUN_RELECTEUR)",
        },
        422: {"description": "Identifiant de projet ou de version invalide (pas un UUID)"},
    },
)
async def soumettre(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_version: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConcepteur,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> VersionResume:
    """Passe la version en attente et prévient la séance. Le schéma n'est pas modifié : la main ne bloque pas."""
    version = await soumettre_version(depots, projet.id_projet, id_version, id_utilisateur)
    # La tâche part après la validation de la transaction : rien n'est annoncé si elle échoue.
    taches.add_task(seances.notifier, projet.id_projet, VersionModifiee(version=version))
    return version


@router.post(
    "/projets/{id_projet}/versions/{id_version}/decision",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Approuver ou refuser une version (CU 3.5)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas relecteur du projet"},
        404: {"description": "Projet introuvable ; version introuvable, ou appartenant à un autre projet"},
        409: {"description": "La version n'est pas en attente : non soumise, ou déjà décidée (STATUT_INVALIDE)"},
        422: {
            "description": "Verdict absent ou inconnu ; refus sans motif (RG-20) ; motif de plus de 1000 caractères ; "
            "valeur refusée par la base",
        },
    },
)
async def decider(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    id_version: UUID,
    requete: DecisionVersion,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetARelire,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> VersionResume:
    """Enregistre la décision, définitive, et prévient la séance. Seule une version approuvée pourra être migrée."""
    version = await decider_version(depots, projet.id_projet, id_version, id_utilisateur, requete)
    taches.add_task(seances.notifier, projet.id_projet, VersionModifiee(version=version))
    return version
