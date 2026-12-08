from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.tables import projet_modifiable
from app.schemas.relations import RelationAjout, RelationAjoutee
from app.security import get_current_user
from app.services.relations import ajouter_relation

router = APIRouter(tags=["Relations"])


@router.post(
    "/projets/{id_projet}/relations",
    status_code=201,
    response_model=RelationAjoutee,
    summary="Relier deux tables par une clé étrangère (CU 2.4)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "Ne participe pas au projet, ou n'est pas concepteur"},
        404: {"description": "Projet introuvable"},
        422: {"description": "Champ obligatoire absent (dont name), cardinalité invalide ; table ou colonne introuvable, "
                             "supprimée ou hors table ; identifiant ou nom de relation déjà utilisé ; source = cible ; "
                             "cible ni clé primaire ni unique ; valeur refusée par la base"},
    },
)
def ajouter(
    relation: RelationAjout,
    db: Session = Depends(get_db),
    id_utilisateur: UUID = Depends(get_current_user),
    projet=Depends(projet_modifiable),
):
    """Ajoute la relation (source = colonne qui porte la clé étrangère, cible = colonne référencée).

    Les types incompatibles ou différents, une relation en double et une relation d'une table vers elle-même
    sont acceptés (201) avec un avertissement.
    """
    resultat = ajouter_relation(db, projet, id_utilisateur, relation)
    db.commit()  # un seul commit, ici (dossier, § 5.1.1) : jamais dans le service
    return resultat
