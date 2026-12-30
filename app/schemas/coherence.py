"""Vérification de cohérence (CU 2.5) : réponse de GET /api/projets/{id_projet}/coherence."""

from pydantic import BaseModel

from app.schemas.avertissements import Avertissement


class RapportCoherence(BaseModel):
    """Problèmes du schéma, chacun avec l'élément concerné. Deux listes vides : aucun problème."""

    erreurs: list[Avertissement]  # le script SQL échouerait
    avertissements: list[Avertissement]  # à regarder, sans être bloquant


class Coherence(RapportCoherence):
    numero_sequence: int  # l'état vérifié : numéro de la dernière opération du projet (RG-16)
