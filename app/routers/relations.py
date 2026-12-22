from typing import Annotated

from fastapi import APIRouter, Path

from app.repositories import DepotsRequete
from app.routers.tables import GetProjetModifiable
from app.schemas.relations import RelationAjout, RelationAjoutee, RelationSupprimee
from app.security import CurrentUser
from app.services.relations import ajouter_relation, supprimer_relation

router = APIRouter(tags=["Relations"])


@router.post(
    "/projets/{id_projet}/relations",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    summary="Relier deux tables par une clé étrangère (CU 2.4)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "Ne participe pas au projet, ou n'est pas concepteur"},
        404: {"description": "Projet introuvable"},
        422: {
            "description": "Champ obligatoire absent (dont name), cardinalité invalide ; table ou colonne introuvable, "
            "supprimée ou hors table ; identifiant ou nom de relation déjà utilisé ; source = cible ; "
            "cible ni clé primaire ni unique ; valeur refusée par la base",
        },
    },
)
async def ajouter(
    projet: GetProjetModifiable,
    relation: RelationAjout,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> RelationAjoutee:
    """Ajoute la relation (source = colonne qui porte la clé étrangère, cible = colonne référencée).

    Les types incompatibles ou différents, une relation en double et une relation d'une table vers elle-même
    sont acceptés (201) avec un avertissement.
    """
    resultat = await ajouter_relation(depots, projet, id_utilisateur, relation)
    await depots.commit()  # un seul commit, ici (dossier, § 5.1.1) : jamais dans le service
    return resultat


@router.delete(
    "/projets/{id_projet}/relations/{id_relation}",  # ruff: ignore[fast-api-unused-path-parameter]
    summary="Supprimer une relation (suite du CU 2.4)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "Ne participe pas au projet, ou n'est pas concepteur"},
        404: {
            "description": "Projet introuvable, ou relation introuvable dans ce projet : inconnue, déjà supprimée, "
            "d'un autre projet ou masquée par la suppression de sa table ou de sa colonne (RG-15)",
        },
        422: {"description": "Identifiant de relation de plus de 25 caractères"},
    },
)
async def supprimer(
    projet: GetProjetModifiable,
    id_relation: Annotated[str, Path(min_length=1, max_length=25, description="Identifiant ChartDB de la relation")],
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> RelationSupprimee:
    """Retire la relation du schéma, en un seul appel (pas de confirmation), et inscrit l'opération de suppression."""
    resultat = await supprimer_relation(depots, projet, id_utilisateur, id_relation)
    await depots.commit()  # un seul commit, ici (dossier, § 5.1.1) : jamais dans le service
    return resultat
