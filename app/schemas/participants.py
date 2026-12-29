"""Participants d'un projet (CU 1.2 à 1.4) : requêtes et réponses des routes /participants et /responsable."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StrictBool, StringConstraints

# Longueur de db/01_schema.sql (utilisateur.login VARCHAR(50)). Aucun nettoyage : le login est comparé exactement.
Login = Annotated[str, StringConstraints(min_length=1, max_length=50)]


class Invitation(BaseModel):
    """Corps de POST : le compte à inviter et ses rôles (RG-06 : au moins un, contrôlé par le service).

    Les rôles sont des booléens stricts : « true » ou 1 sont refusés (422).
    """

    login: Login
    est_concepteur: StrictBool
    est_relecteur: StrictBool


class Participant(BaseModel):
    id_utilisateur: UUID
    login: str
    est_concepteur: bool
    est_relecteur: bool
    est_responsable: bool
    date_invitation: datetime


class ListeParticipants(BaseModel):
    """Réponse 200 de GET : le responsable en premier, puis les autres participants par login."""

    id_responsable: UUID
    participants: list[Participant]


class ModificationRoles(BaseModel):
    """Corps de PATCH : la nouvelle combinaison complète des rôles (RG-06 : au moins un, contrôlé par le service)."""

    est_concepteur: StrictBool
    est_relecteur: StrictBool


class ParticipantModifie(BaseModel):
    """Réponse 200 de PATCH."""

    participant: Participant
    main_liberee: bool  # vrai si une prise de main en cours a pris fin


class ParticipantRetrait(BaseModel):
    """Réponse 200 de DELETE (CU 1.4)."""

    id_utilisateur: UUID
    main_liberee: bool  # vrai si une prise de main en cours a pris fin


class Transmission(BaseModel):
    """Corps de PUT : le futur responsable, déjà participant ; sans confirmation, la route répond 409."""

    id_utilisateur: UUID
    confirme_transmission: StrictBool = False


class TransmissionFaite(BaseModel):
    """Réponse 200 de PUT : l'ancien responsable est rendu avec ses rôles après la transmission."""

    id_responsable: UUID
    ancien_responsable: Participant
