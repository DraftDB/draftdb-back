"""Messages du canal temps réel (WebSocket /api/projets/{id_projet}/temps-reel), en trames texte JSON."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.participants import Participant


class Authentification(BaseModel):
    """Premier message du client (identification provisoire ; un « jeton » le remplacera avec le CU 0.2)."""

    type: Literal["auth"]
    id_utilisateur: str


class Roles(BaseModel):
    est_concepteur: bool
    est_relecteur: bool
    est_responsable: bool


class Connecte(Roles):
    """Une connexion à la séance : un onglet, et non un utilisateur."""

    id_connexion: UUID
    id_utilisateur: UUID
    login: str
    id_element: str | None = None  # élément sélectionné (présence)


class AuthOk(BaseModel):
    """Toujours le premier message du serveur. `connectes` compte aussi la connexion du destinataire."""

    type: Literal["auth_ok"] = "auth_ok"
    id_connexion: UUID
    numero_sequence: int
    roles: Roles
    connectes: list[Connecte]


class ParticipantAjoute(BaseModel):
    type: Literal["participant_ajoute"] = "participant_ajoute"
    participant: Participant


class OperationAppliquee(BaseModel):
    """Une modification validée du schéma, envoyée à toute la séance, auteur compris."""

    type: Literal["operation_appliquee"] = "operation_appliquee"
    numero_sequence: int
    cible: str
    action: str
    id_entite: str | None
    id_auteur: UUID
    recharger: bool  # le client doit refaire le GET : `apres` ne dit pas tout
    apres: dict | None  # état après, au format ChartDB (P1) ; nul pour une suppression


class ConnexionOuverte(BaseModel):
    type: Literal["connexion_ouverte"] = "connexion_ouverte"
    connexion: Connecte


class ConnexionFermee(BaseModel):
    type: Literal["connexion_fermee"] = "connexion_fermee"
    id_connexion: UUID
