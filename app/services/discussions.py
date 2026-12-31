"""Discussions rattachées à une table ou une colonne (CU 2.8 à 2.11, RG-25 à RG-27).

Une discussion n'est pas une modification du schéma : rien n'est numéroté, et la prise de main ne bloque pas (RG-29).
Le fil garde lui-même qui a écrit et quand : rien n'est inscrit au journal d'activité.
"""

from uuid import UUID

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ValeurRefusee
from app.schemas.discussions import Discussion, DiscussionOuverture, Reponse
from app.services.ecritures import refuser_ecriture


def _refus(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


async def lister_discussions(depots: Depots, id_projet: UUID) -> list[Discussion]:
    """Tous les fils du projet, réglés compris, y compris ceux d'un élément supprimé (EX-12)."""
    return [Discussion(**ligne) for ligne in await depots.discussions.lister(id_projet)]


async def _relire(depots: Depots, id_projet: UUID, id_discussion: UUID) -> Discussion:
    (ligne,) = await depots.discussions.lister(id_projet, id_discussion=id_discussion)
    return Discussion(**ligne)


async def ouvrir_discussion(
    depots: Depots,
    id_projet: UUID,
    id_auteur: UUID,
    ouverture: DiscussionOuverture,
) -> Discussion:
    """Ouvre un fil sur un élément actif du projet (CU 2.8). Un élément peut en porter plusieurs."""
    try:
        element = (await depots.schema.elements_existants([ouverture.id_element])).get(ouverture.id_element)
        if element is None or element["id_projet"] != id_projet or element["date_suppression"] is not None:
            raise _refus(404, "ELEMENT_INTROUVABLE", "Cette table ou cette colonne n'est pas dans le schéma.")
        id_discussion = await depots.discussions.ouvrir(ouverture.id_element, id_auteur, ouverture.contenu)
    except (ContrainteViolee, ValeurRefusee) as erreur:
        await refuser_ecriture(depots, erreur, "Discussion refusée")
    return await _relire(depots, id_projet, id_discussion)


async def _statut_verrouille(depots: Depots, id_projet: UUID, id_discussion: UUID) -> str:
    """Verrouille le fil et renvoie son statut ; 404 s'il est inconnu ou d'un autre projet."""
    statut = await depots.discussions.lire_statut(id_projet, id_discussion)
    if statut is None:
        raise _refus(404, "DISCUSSION_INTROUVABLE", "Cette discussion n'existe pas dans ce projet.")
    return statut


async def repondre(
    depots: Depots,
    id_projet: UUID,
    id_discussion: UUID,
    id_auteur: UUID,
    reponse: Reponse,
) -> Discussion:
    """Ajoute un message à un fil ouvert (CU 2.9), même si son élément a été supprimé (RG-25)."""
    if await _statut_verrouille(depots, id_projet, id_discussion) == "REGLEE":  # RG-27
        raise _refus(409, "DISCUSSION_REGLEE", "Cette discussion est réglée : la rouvrir pour y répondre.")
    try:
        await depots.discussions.ajouter_message(id_discussion, id_auteur, reponse.contenu)
    except (ContrainteViolee, ValeurRefusee) as erreur:
        await refuser_ecriture(depots, erreur, "Message refusé")
    return await _relire(depots, id_projet, id_discussion)
