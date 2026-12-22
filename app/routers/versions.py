from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.repositories import DepotsRequete
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.versions import VersionConsultee, VersionCreation, VersionCreee, VersionResume
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant, exiger_responsable
from app.services.versions import consulter_version, creer_version, lister_versions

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
    version = await creer_version(depots, projet, id_utilisateur, requete)
    await depots.commit()  # un seul commit, ici (dossier, § 5.1.1) : jamais dans le service
    return version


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
    version = await consulter_version(depots, projet.id_projet, id_version, id_utilisateur)
    await depots.commit()  # un seul commit, ici (dossier, § 5.1.1) : jamais dans le service
    return version
