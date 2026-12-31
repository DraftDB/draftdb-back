"""Messages du canal temps réel (WebSocket /api/projets/{id_projet}/temps-reel), en trames texte JSON."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter

from app.schemas.chartdb import Coordonnee, IdChartDB
from app.schemas.discussions import Discussion
from app.schemas.participants import Participant
from app.schemas.prise_de_main import EtatMain
from app.schemas.versions import VersionResume


class Authentification(BaseModel):
    """Premier message du client : le JWT d'accès, celui de l'en-tête Authorization des routes (CU 0.2)."""

    type: Literal["auth"]
    jeton_acces: str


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
    main: EtatMain


class ParticipantAjoute(BaseModel):
    type: Literal["participant_ajoute"] = "participant_ajoute"
    participant: Participant


class RolesModifies(BaseModel):
    """Nouveaux rôles d'un participant (CU 1.3) : l'état complet, à appliquer à toutes ses connexions."""

    type: Literal["roles_modifies"] = "roles_modifies"
    participant: Participant


class ResponsableTransmis(BaseModel):
    """Le rôle de responsable a changé de personne (CU 1.3) : l'état complet des deux participants."""

    type: Literal["responsable_transmis"] = "responsable_transmis"
    nouveau_responsable: Participant
    ancien_responsable: Participant


class AccesRetire(BaseModel):
    """À la personne retirée du projet (CU 1.4) : dernier message avant la fermeture de ses connexions (4403)."""

    type: Literal["acces_retire"] = "acces_retire"
    id_projet: UUID
    id_utilisateur: UUID


class ParticipantRetire(BaseModel):
    """Aux autres participants : cette personne ne fait plus partie du projet (CU 1.4)."""

    type: Literal["participant_retire"] = "participant_retire"
    id_utilisateur: UUID


MotifFinMain = Literal["RENDUE", "RETIREE", "DECONNEXION", "RETRAIT"]


class MainLiberee(BaseModel):
    """La personne n'a plus la main, et pourquoi (RG-28)."""

    type: Literal["main_liberee"] = "main_liberee"
    id_utilisateur: UUID
    motif: MotifFinMain


class MainModifiee(BaseModel):
    """Qui a la main et qui la demande : l'état complet, envoyé à chaque changement (CU 2.6 et 2.7)."""

    type: Literal["main_modifiee"] = "main_modifiee"
    main: EtatMain


class MainRefusee(BaseModel):
    """Le responsable a refusé la demande de main de cette personne (CU 2.6)."""

    type: Literal["main_refusee"] = "main_refusee"
    id_utilisateur: UUID


class VersionModifiee(BaseModel):
    """Le statut d'une version a changé (CU 3.4 et 3.5) : son état complet, sans l'instantané."""

    type: Literal["version"] = "version"
    version: VersionResume


class DiscussionModifiee(BaseModel):
    """Un fil vient de changer (CU 2.8 à 2.11) : son état complet, à toute la séance, auteur compris.

    Deux annonces proches peuvent arriver dans le désordre. Un fil ne fait que s'allonger : le client garde celle qui
    a le plus de messages.
    """

    type: Literal["discussion"] = "discussion"
    discussion: Discussion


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


# --- Messages éphémères : relayés aux autres connexions, jamais enregistrés ni garantis -----------------------


class _MessageClient(BaseModel):
    # Un champ inconnu est refusé : le serveur ne relaie que ce qu'il connaît.
    model_config = ConfigDict(extra="forbid")


class Presence(_MessageClient):
    """Élément sélectionné par l'auteur, ou null."""

    type: Literal["presence"]
    id_element: IdChartDB | None


class PositionTable(_MessageClient):
    id: IdChartDB
    x: Coordonnee
    y: Coordonnee


class Deplacement(_MessageClient):
    """Positions temporaires pendant un glisser. `numero_sequence` : dernier numéro appliqué par l'auteur."""

    type: Literal["deplacement"]
    numero_sequence: Annotated[StrictInt, Field(ge=0)]
    tables: list[PositionTable] = Field(min_length=1, max_length=50)


class Curseur(_MessageClient):
    type: Literal["curseur"]
    x: Coordonnee
    y: Coordonnee


MessageClient = Presence | Deplacement | Curseur
LECTEUR_MESSAGE: TypeAdapter[MessageClient] = TypeAdapter(Annotated[MessageClient, Field(discriminator="type")])


class _Relaye(BaseModel):
    """Le serveur ajoute l'auteur au message qu'il relaie."""

    id_connexion: UUID
    id_utilisateur: UUID


class PresenceRelayee(_Relaye):
    type: Literal["presence"] = "presence"
    id_element: str | None


class DeplacementRelaye(_Relaye):
    type: Literal["deplacement"] = "deplacement"
    numero_sequence: int
    tables: list[PositionTable]


class CurseurRelaye(_Relaye):
    type: Literal["curseur"] = "curseur"
    x: float
    y: float


CodeErreur = Literal["MESSAGE_INVALIDE", "TYPE_INCONNU", "MESSAGE_TROP_GROS", "DROIT_INSUFFISANT", "MAIN_DETENUE"]


class Erreur(BaseModel):
    """À l'auteur d'un message refusé ; la connexion reste ouverte."""

    type: Literal["erreur"] = "erreur"
    code: CodeErreur
    message: str
