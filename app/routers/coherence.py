from uuid import UUID

from fastapi import APIRouter

from app.repositories import DepotsRequete
from app.schemas.coherence import Coherence
from app.security import CurrentUser
from app.services.acces import charger_projet, exiger_participant
from app.services.coherence import verifier_coherence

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
async def verifier(id_projet: UUID, depots: DepotsRequete, id_utilisateur: CurrentUser) -> Coherence:
    """Parcourt tout le schéma et classe les problèmes en erreurs et avertissements. Réservé aux participants (EX-08).

    Le schéma n'est jamais modifié ni verrouillé : une prise de main n'empêche pas de vérifier. Seule une ligne est
    inscrite au journal d'activité.
    """
    projet = await charger_projet(depots, id_projet)
    await exiger_participant(depots, projet, id_utilisateur)
    return await verifier_coherence(depots, projet, id_utilisateur)
