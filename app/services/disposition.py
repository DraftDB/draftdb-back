"""Position, largeur et couleur des tables (CU 1.2 : indispensable au temps réel).

L'opération porte la position **enregistrée** : sans elle, renommer une table déplacée la remettrait à son ancienne
place chez tous les participants. Les lectures et les écritures passent par les dépôts.
"""

from uuid import UUID

from fastapi import HTTPException

from app.repositories import Depots, ErreurBase
from app.schemas.disposition import (
    PROPRIETES_DISPOSITION,
    DispositionModification,
    DispositionModifiee,
    DispositionTable,
)
from app.schemas.projets import ProjetOuvertComplet


def _disposition(table: dict) -> dict:
    """Disposition d'une table du diagramme ; `width` et `color` absents y valent null."""
    return {"id": table["id"], **{nom: table.get(nom) for nom in PROPRIETES_DISPOSITION}}


async def modifier_disposition(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    modification: DispositionModification,
) -> DispositionModifiee:
    """Enregistre la disposition des tables et inscrit **une** opération pour le geste (RG-16).

    `projet` a été chargé avec verrou et le rôle de concepteur est contrôlé (routers/tables.py) : son diagramme est
    l'état avant. Une table inconnue, supprimée ou d'un autre projet donne un 404, et rien n'est écrit.
    """
    actuelles = {t["id"]: _disposition(t) for t in projet.diagramme["tables"]}
    inconnues = [t.id for t in modification.tables if t.id not in actuelles]
    if inconnues:
        raise HTTPException(
            status_code=404,
            detail={"code": "TABLE_INTROUVABLE", "message": "Table introuvable dans ce projet.", "ids": inconnues},
        )

    avant = [actuelles[t.id] for t in modification.tables]
    apres = [{**actuelles[t.id], **t.changements()} for t in modification.tables]
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        await depots.schema.modifier_disposition(apres)
        operation = {
            "cible": "projet",
            "action": "modification",
            "id_entite": None,
            "avant": {"disposition": avant},
            "apres": {"disposition": apres},
        }
        await depots.historique.inscrire_operation(projet.id_projet, id_utilisateur, numero_sequence, operation)
    except ErreurBase:  # échec technique : tout est annulé, l'état précédent reste intact
        await depots.rollback()
        raise

    return DispositionModifiee(numero_sequence=numero_sequence, tables=[DispositionTable(**t) for t in apres])
