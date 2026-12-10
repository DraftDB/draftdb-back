"""Création d'une version nommée (CU 3.1) : requête et réponse de POST /api/projets/{id_projet}/versions."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

__all__ = ["DescriptionVersion", "NomVersion", "VersionCreation", "VersionCreee"]

# Longueurs de db/01_schema.sql (version.nom VARCHAR(100), version.description VARCHAR(500)) : le dossier V1.5
# ne les précise pas (§ 4.9.12, point à valider).
NomVersion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
DescriptionVersion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class VersionCreation(BaseModel):
    """Corps de la requête : le nom et la description, rien d'autre (P2 : le serveur construit l'instantané).

    RG-18 : le nom est obligatoire (unicité contrôlée par le service), la description est obligatoire.
    """

    nom: NomVersion
    description: DescriptionVersion


class VersionCreee(BaseModel):
    """Réponse 201 : la version créée, sans son instantané (§ 4.9.10)."""

    id_version: UUID
    id_projet: UUID
    nature: str  # « NOMMEE »
    numero: int  # 1, 2, 3… propre au projet (RG-18)
    nom: str
    description: str
    statut: str  # « BROUILLON » à la création (RG-19)
    numero_sequence: int  # numéro de séquence du projet à cet instant (RG-16, RG-17)
    date_creation: datetime
    id_auteur: UUID
