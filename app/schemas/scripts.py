"""Scripts SQL : requêtes et réponses des routes /api/projets/{id_projet}/scripts (CU 3.7)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.avertissements import Avertissement

Dialecte = Literal["mysql", "postgresql"]


class ExportDemande(BaseModel):
    """Corps de l'export. Sans `id_version`, c'est l'état courant du schéma qui est exporté (RG-22)."""

    dialecte: Dialecte
    id_version: UUID | None = None


class ScriptGenere(BaseModel):
    """Le script tel qu'il est conservé (RG-21, RG-22), à télécharger sous `nom_fichier`."""

    id_script: UUID
    nature: Literal["CREATION", "MIGRATION"]
    dialecte: Dialecte
    nom_fichier: str
    contenu: str
    date_generation: datetime
    id_version_depart: UUID | None
    id_version_arrivee: UUID
    pertes: list[Avertissement]
    avertissements: list[Avertissement]  # ce qui diffère du schéma dessiné, faute d'équivalent dans le SGBD
