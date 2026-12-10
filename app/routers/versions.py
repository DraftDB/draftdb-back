from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.database import DBSession
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.versions import VersionCreation, VersionCreee
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant, exiger_responsable
from app.services.versions import creer_version

router = APIRouter(tags=["Versions"])


def projet_versionnable(
    id_projet: UUID,
    db: DBSession,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet en le verrouillant (RG-16), puis exige la participation (EX-08) et le rôle de responsable.

    C'est une dépendance pour que les droits soient contrôlés avant la validation du corps : l'ordre
    des réponses est 401, 403, puis 422 (dossier, § 4.9.7). Les deux cas de 403 restent distincts.
    """
    projet = charger_projet(db, id_projet, verrouiller=True)
    exiger_participant(db, projet, id_utilisateur)
    exiger_responsable(projet, id_utilisateur)
    return projet


GetProjetVersionnable = Annotated[ProjetOuvertComplet, Depends(projet_versionnable)]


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
def creer(
    requete: VersionCreation,
    db: DBSession,
    id_utilisateur: CurrentUser,
    projet: GetProjetVersionnable,
) -> VersionCreee:
    """Fige l'état courant du schéma sous un nom, au statut brouillon. La réponse ne contient pas l'instantané."""
    version = creer_version(db, projet, id_utilisateur, requete)
    db.commit()  # un seul commit, ici (dossier, § 5.1.1) : jamais dans le service
    return version
