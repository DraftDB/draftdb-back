"""Versions du schéma : requêtes et réponses des routes /api/projets/{id_projet}/versions.

CU 3.1 (créer une version nommée) : VersionCreation, VersionCreee.
CU 3.2 (consulter une version antérieure) : VersionResume (liste), VersionConsultee (consultation).
CU 3.4 (soumettre une version à approbation) : VersionResume.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

__all__ = [
    "DescriptionVersion",
    "NomVersion",
    "VersionConsultee",
    "VersionCreation",
    "VersionCreee",
    "VersionResume",
]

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


class VersionResume(BaseModel):
    """Élément de la liste des versions (CU 3.2, § 4.10.4 « Liste légère ») : jamais l'instantané.

    Une version AUTOMATIQUE n'a ni numéro, ni nom, ni description, ni statut (RG-18, contrainte
    ck_version_selon_nature) et peut ne pas avoir d'auteur : ces champs sont donc facultatifs.
    """

    id_version: UUID
    id_projet: UUID
    nature: str  # « NOMMEE » ou « AUTOMATIQUE »
    numero: int | None  # 1, 2, 3… pour une version nommée (RG-18) ; nul pour une version automatique
    nom: str | None
    description: str | None
    statut: str | None  # BROUILLON, EN_ATTENTE, APPROUVEE ou REFUSEE (RG-19) ; nul pour une version automatique
    numero_sequence: int  # dernière opération incluse dans la version (RG-16, RG-17)
    date_creation: datetime
    id_auteur: UUID | None
    date_soumission: datetime | None = None  # nul tant que la version n'a pas été soumise (CU 3.4)
    id_soumetteur: UUID | None = None
    soumetteur: str | None = None  # son login, même s'il a quitté le projet (RG-07)


class VersionConsultee(VersionResume):
    """Réponse 200 de la consultation (CU 3.2) : les informations de la version et son diagramme figé.

    diagramme est l'instantané enregistré, au format ChartDB (P1), lu tel quel sans rejouer le journal des
    opérations (RG-17). Les discussions de l'époque (EX-13) ne sont pas encore jointes (CU 2.8 à 2.11).
    """

    diagramme: dict  # objet Diagram de ChartDB (P1)
