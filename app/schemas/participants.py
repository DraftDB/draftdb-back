"""Participants d'un projet : requêtes et réponses des routes /api/projets/{id_projet}/participants (CU 1.2, 1.3)."""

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
