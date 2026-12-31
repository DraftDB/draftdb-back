"""Discussions rattachées à une table ou une colonne (CU 2.8 à 2.11, RG-25 à RG-27).

Une discussion n'est pas une modification du schéma : rien n'est numéroté, et la prise de main ne bloque pas (RG-29).
Le fil garde lui-même qui a écrit et quand : rien n'est inscrit au journal d'activité.
"""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ValeurRefusee
from app.schemas.discussions import Cloture, Discussion, DiscussionOuverture, MessageDiscussion, Reouverture, Reponse
from app.services.ecritures import refuser_ecriture


def _refus(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


async def lister_discussions(depots: Depots, id_projet: UUID) -> list[Discussion]:
    """Tous les fils du projet, réglés compris, y compris ceux d'un élément supprimé (EX-12)."""
    return [Discussion(**ligne) for ligne in await depots.discussions.lister(id_projet)]


def statut_d_apres(messages: list[MessageDiscussion]) -> Literal["OUVERTE", "REGLEE"]:
    """Statut laissé par la dernière clôture ou réouverture de ces messages, donnés dans l'ordre."""
    changements = [message.nature for message in messages if message.nature != "MESSAGE"]
    return "REGLEE" if changements and changements[-1] == "CLOTURE" else "OUVERTE"


async def lister_discussions_de_la_version(depots: Depots, id_projet: UUID, id_version: UUID) -> list[Discussion]:
    """Les fils tels qu'ils étaient à la date de la version : messages et statut d'alors (EX-13).

    L'élément garde son nom et son état d'aujourd'hui : ceux de l'époque sont dans le diagramme de la version.
    """
    date = await depots.versions.lire_date(id_projet, id_version)
    if date is None:
        raise _refus(404, "VERSION_INTROUVABLE", "Cette version n'existe pas dans ce projet.")
    fils = [Discussion(**ligne) for ligne in await depots.discussions.lister(id_projet, jusqu_au=date)]
    return [fil.model_copy(update={"statut": statut_d_apres(fil.messages)}) for fil in fils]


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


async def cloturer(
    depots: Depots,
    id_projet: UUID,
    id_discussion: UUID,
    id_auteur: UUID,
    cloture: Cloture,
) -> Discussion:
    """Marque un fil ouvert comme réglé (CU 2.10) : la clôture est un message du fil, avec la décision (RG-26)."""
    if await _statut_verrouille(depots, id_projet, id_discussion) == "REGLEE":
        raise _refus(409, "DISCUSSION_REGLEE", "Cette discussion est déjà réglée.")
    try:
        await depots.discussions.ajouter_message(id_discussion, id_auteur, cloture.decision, nature="CLOTURE")
    except (ContrainteViolee, ValeurRefusee) as erreur:
        await refuser_ecriture(depots, erreur, "Clôture refusée")
    await depots.discussions.changer_statut(id_discussion, "REGLEE")
    return await _relire(depots, id_projet, id_discussion)


async def rouvrir(
    depots: Depots,
    id_projet: UUID,
    id_discussion: UUID,
    id_auteur: UUID,
    reouverture: Reouverture,
) -> Discussion:
    """Rouvre un fil réglé (CU 2.11) : la décision notée à la clôture reste dans le fil (RG-26)."""
    if await _statut_verrouille(depots, id_projet, id_discussion) == "OUVERTE":
        raise _refus(409, "DISCUSSION_OUVERTE", "Cette discussion est déjà ouverte.")
    try:
        await depots.discussions.ajouter_message(id_discussion, id_auteur, reouverture.raison, nature="REOUVERTURE")
    except (ContrainteViolee, ValeurRefusee) as erreur:
        await refuser_ecriture(depots, erreur, "Réouverture refusée")
    await depots.discussions.changer_statut(id_discussion, "OUVERTE")
    return await _relire(depots, id_projet, id_discussion)
