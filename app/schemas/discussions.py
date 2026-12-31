"""Discussions rattachées à une table ou une colonne (CU 2.8 à 2.11) : requêtes et réponses."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, StringConstraints

from app.schemas.chartdb import IdChartDB

LONGUEUR_MAX_MESSAGE = 2000  # le dossier n'en fixe pas : point à valider

# RG-26 : un message n'est pas vide, une fois ses bords épurés.
Contenu = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGUEUR_MAX_MESSAGE)]

# Texte qui accompagne une clôture ou une réouverture : laissé vide, il vaut null.
ContenuFacultatif = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=LONGUEUR_MAX_MESSAGE)] | None,
    AfterValidator(lambda texte: texte or None),
]


class DiscussionOuverture(BaseModel):
    """Corps de l'ouverture : la table ou la colonne visée, et le premier message."""

    id_element: IdChartDB
    contenu: Contenu


class Reponse(BaseModel):
    """Corps d'une réponse dans un fil ouvert (CU 2.9)."""

    contenu: Contenu


class Cloture(BaseModel):
    """Corps d'une clôture (CU 2.10) : la décision prise, facultative mais recommandée."""

    decision: ContenuFacultatif = None


class Reouverture(BaseModel):
    """Corps d'une réouverture (CU 2.11) : sa raison, facultative."""

    raison: ContenuFacultatif = None


class ElementDiscute(BaseModel):
    """La table ou la colonne du fil, sous son nom actuel, ou son dernier nom si elle est supprimée (RG-25)."""

    nature: Literal["TABLE", "COLONNE"]
    nom: str
    nom_table: str | None  # table d'une colonne ; nul pour une table
    supprime: bool


class MessageDiscussion(BaseModel):
    id_message: UUID
    nature: Literal["MESSAGE", "CLOTURE", "REOUVERTURE"]
    contenu: str | None  # nul pour une clôture sans décision ou une réouverture sans raison
    date_envoi: datetime
    id_auteur: UUID
    auteur: str  # login, même si la personne a quitté le projet


class Discussion(BaseModel):
    """Un fil et tous ses messages, dans l'ordre d'envoi : l'auteur du fil est celui du premier."""

    id_discussion: UUID
    id_projet: UUID
    id_element: str
    element: ElementDiscute
    statut: Literal["OUVERTE", "REGLEE"]
    date_ouverture: datetime
    messages: list[MessageDiscussion]
