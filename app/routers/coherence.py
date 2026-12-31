from uuid import UUID

from fastapi import APIRouter

from app.repositories import DepotsRequete
from app.schemas.coherence import Coherence
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant
from app.services.coherence import verifier_schema

router = APIRouter(tags=["Cohérence"])


@router.get(
    "/projets/{id_projet}/coherence",
    summary="Vérifier la cohérence du schéma (CU 2.5)",
    responses={
        401: {"description": "Utilisateur non identifié"},
        403: {"description": "L'utilisateur ne participe pas au projet"},
        404: {"description": "Projet introuvable"},
    },
)
async def verifier_coherence(id_projet: UUID, depots: DepotsRequete, id_utilisateur: CurrentUser) -> Coherence:
    """Parcourt tout le schéma et classe les problèmes en erreurs et avertissements. Réservé aux participants (EX-08).

    Lecture seule : rien n'est écrit, le projet n'est pas verrouillé, et une prise de main n'empêche pas de vérifier.
    """
    projet = await charger_projet(depots, id_projet)
    await exiger_participant(depots, projet, id_utilisateur)
    rapport = verifier_schema(projet.diagramme)
    return Coherence(
        numero_sequence=projet.numero_sequence,
        erreurs=rapport.erreurs,
        avertissements=rapport.avertissements,
    )
