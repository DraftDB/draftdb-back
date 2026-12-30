"""État de la main d'un projet (CU 2.6 et 2.7) : les réponses des routes et ce que diffuse le canal."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class PersonneMain(BaseModel):
    id_utilisateur: UUID
    login: str


class DemandeMain(PersonneMain):
    """Demande en attente de la réponse du responsable."""

    id_prise: UUID
    date_demande: datetime


class EtatMain(BaseModel):
    detenteur: PersonneMain | None = None  # nul : la main est libre
    demandes: list[DemandeMain] = []  # de la plus ancienne à la plus récente
