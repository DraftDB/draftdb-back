"""Versions du schéma : requêtes et réponses des routes /api/projets/{id_projet}/versions.

CU 3.1 (créer une version nommée) : VersionCreation, VersionCreee.
CU 3.2 (consulter une version antérieure) : VersionResume (liste), VersionConsultee (consultation).
CU 3.4 (soumettre une version à approbation) : VersionResume.
CU 3.5 (approuver ou refuser une version) : DecisionVersion, DecisionRendue.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints, model_validator

__all__ = [
    "DecisionRendue",
    "DecisionVersion",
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


Verdict = Literal["APPROUVEE", "REFUSEE"]


class DecisionVersion(BaseModel):
    """Corps de la requête : le verdict du relecteur et son motif, obligatoire pour un refus (CU 3.5, RG-20)."""

    verdict: Verdict
    motif: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None

    @model_validator(mode="after")
    def _motif_du_refus(self) -> Self:
        self.motif = self.motif or None  # un motif vide est un motif absent
        if self.verdict == "REFUSEE" and self.motif is None:
            raise ValueError("Un refus exige un motif (RG-20).")
        return self


class DecisionRendue(BaseModel):
    """Décision d'un relecteur sur une version : une seule par version, jamais modifiée (RG-20)."""

    verdict: Verdict
    motif: str | None
    date_decision: datetime
    id_relecteur: UUID
    relecteur: str  # son login, même s'il a quitté le projet (RG-07)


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
    decision: DecisionRendue | None = None  # nulle tant qu'aucun relecteur n'a décidé (CU 3.5)


class VersionConsultee(VersionResume):
    """Réponse 200 de la consultation (CU 3.2) : les informations de la version et son diagramme figé.

    diagramme est l'instantané enregistré, au format ChartDB (P1), lu tel quel sans rejouer le journal des
    opérations (RG-17). Les discussions de l'époque (EX-13) se lisent à part :
    GET …/discussions?id_version=….
    """

    diagramme: dict  # objet Diagram de ChartDB (P1)
