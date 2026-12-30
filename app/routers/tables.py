from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path

from app.diffusion import DIFFUSION
from app.repositories import DepotsRequete
from app.schemas.avertissements import TableAjoutee
from app.schemas.modification_table import ModificationTable, SupprimerColonne, TableModifiee
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.tables import TableAjout, TableSupprimee
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_concepteur
from app.services.modification_table import modifier_table
from app.services.prise_de_main import exiger_main
from app.services.tables import ajouter_table, supprimer_table

router = APIRouter(tags=["Tables"])


async def projet_concepteur(
    id_projet: UUID,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
) -> ProjetOuvertComplet:
    """Charge le projet en le verrouillant (RG-16), puis exige le rôle de concepteur (RG-06, EX-08).

    C'est une dépendance pour que les droits soient contrôlés avant la validation du corps : l'ordre
    des réponses est 401, 403, puis 422 (dossier, § 4.4.2 et 4.4.11). Le verrou dure jusqu'à la fin
    de la transaction, c'est-à-dire jusqu'à la validation de la requête (`get_session_async`) ou à son annulation.
    """
    projet = await charger_projet(depots, id_projet, verrouiller=True)
    await exiger_concepteur(depots, projet, id_utilisateur)
    return projet


GetProjetConcepteur = Annotated[ProjetOuvertComplet, Depends(projet_concepteur)]


async def projet_modifiable(
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetConcepteur,
) -> ProjetOuvertComplet:
    """Exige en plus que personne d'autre n'ait la main (RG-29). À mettre sur toute route qui modifie le schéma."""
    await exiger_main(depots, projet.id_projet, id_utilisateur)
    return projet


GetProjetModifiable = Annotated[ProjetOuvertComplet, Depends(projet_modifiable)]


@router.post(
    "/projets/{id_projet}/tables",  # ruff: ignore[fast-api-unused-path-parameter]
    status_code=201,
    dependencies=DIFFUSION,
    summary="Ajouter une table au schéma du projet (CU 2.1)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas concepteur du projet"},
        404: {"description": "Projet introuvable"},
        422: {
            "description": "Type de colonne absent ou nom invalide ; nom déjà pris dans le projet (RG-10) ; "
            "identifiant ChartDB déjà utilisé (P3) ; valeur refusée par la base",
        },
    },
)
async def ajouter(
    table: TableAjout,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    projet: GetProjetModifiable,
) -> TableAjoutee:
    """Ajoute la table, ses colonnes et ses index. Une table sans clé primaire est acceptée, avec un avertissement."""
    return await ajouter_table(depots, projet, id_utilisateur, table)


@router.delete(
    "/projets/{id_projet}/tables/{id_table}",  # ruff: ignore[fast-api-unused-path-parameter]
    dependencies=DIFFUSION,
    summary="Supprimer une table du schéma du projet (CU 2.3)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas concepteur du projet"},
        404: {"description": "Projet ou table introuvable"},
        409: {
            "description": "Confirmation requise : rien n'est supprimé. detail = "
            "{code: CONFIRMATION_REQUISE, cles_etrangeres: [...], index: [...]}",
        },
        422: {"description": "Identifiant de table ou paramètre invalide"},
    },
)
async def supprimer(
    id_utilisateur: CurrentUser,
    depots: DepotsRequete,
    projet: GetProjetModifiable,
    id_table: Annotated[str, Path(min_length=1, max_length=25, description="Identifiant ChartDB de la table")],
    confirme_suppression: bool = False,
) -> TableSupprimee:
    """Sans confirmation : liste les liens de la table (409), rien n'est supprimé.
    Avec confirmation : suppression logique."""
    return await supprimer_table(depots, projet, id_utilisateur, id_table, confirme_suppression)


@router.patch(
    "/projets/{id_projet}/tables/{id_table}",  # ruff: ignore[fast-api-unused-path-parameter]
    dependencies=DIFFUSION,
    summary="Modifier une table ou l'une de ses colonnes (CU 2.2)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "N'est pas concepteur du projet"},
        404: {"description": "Projet, table ou colonne introuvable (ou déjà supprimée)"},
        409: {
            "description": "Suppression d'une colonne liée à une clé étrangère ou à un index, sans confirmation : "
            "rien n'est modifié. detail = {code: CONFIRMATION_REQUISE, cles_etrangeres: [...], index: [...]}",
        },
        422: {
            "description": "Changement invalide ; nom déjà pris (RG-10) ; type non admis (RG-11) ; clé primaire "
            "nullable (RG-12) ; identifiant de colonne déjà utilisé (P3) ; valeur refusée par la base",
        },
    },
)
async def modifier(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]  # pylint: disable=too-many-arguments,too-many-positional-arguments
    changement: ModificationTable,
    depots: DepotsRequete,
    id_utilisateur: CurrentUser,
    id_table: Annotated[str, Path(min_length=1, max_length=25, description="Identifiant ChartDB de la table")],
    projet: GetProjetModifiable,
    confirme_suppression: bool = False,
) -> TableModifiee:
    """Applique **un seul changement** (champ `nature`) et inscrit une opération avec l'état avant et après.

    `confirme_suppression=true` (query string) confirme la suppression d'une colonne liée (`supprimer_colonne`).
    """
    if isinstance(changement, SupprimerColonne) and confirme_suppression:
        changement = changement.model_copy(update={"confirme_suppression": True})
    return await modifier_table(depots, projet, id_utilisateur, id_table, changement)
