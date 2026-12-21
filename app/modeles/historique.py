"""Domaine 3 : historique, versions et approbation (db/01_schema.sql, dossier § 3.2, figure 17)."""
# pylint: disable=too-few-public-methods

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.modeles.base import Base


class Operation(Base):
    """Modification élémentaire du schéma, numérotée par le serveur dans l'ordre d'arrivée (RG-16).

    id_entite n'a pas de clé étrangère : l'objet a pu être supprimé depuis (RG-29).
    """

    __tablename__ = "operation"

    id_operation: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    numero_sequence: Mapped[int] = mapped_column(BigInteger)
    cible: Mapped[str] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(15))
    id_entite: Mapped[str | None] = mapped_column(String(25))
    donnees_avant: Mapped[dict[str, Any] | None]
    donnees_apres: Mapped[dict[str, Any] | None]
    horodatage: Mapped[datetime] = mapped_column(server_default=func.now())
    id_projet: Mapped[UUID] = mapped_column(ForeignKey("projet.id_projet"))
    id_auteur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class Version(Base):
    """Version du schéma, NOMMEE ou AUTOMATIQUE, avec son instantané au format ChartDB (RG-17 à RG-19).

    Une version AUTOMATIQUE n'a ni numéro ni statut (contrainte ck_version_selon_nature de la base).
    """

    __tablename__ = "version"

    id_version: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    nature: Mapped[str] = mapped_column(String(11))
    numero: Mapped[int | None]
    nom: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))
    statut: Mapped[str | None] = mapped_column(String(10))
    numero_sequence: Mapped[int] = mapped_column(BigInteger)  # dernière opération incluse
    instantane: Mapped[dict[str, Any]]  # diagramme complet au format ChartDB (P1)
    date_creation: Mapped[datetime] = mapped_column(server_default=func.now())
    date_soumission: Mapped[datetime | None]
    id_projet: Mapped[UUID] = mapped_column(ForeignKey("projet.id_projet"))
    id_auteur: Mapped[UUID | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    id_soumetteur: Mapped[UUID | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class Decision(Base):
    """Décision d'un relecteur sur une version : une seule par version, motif obligatoire en cas de refus (RG-20)."""

    __tablename__ = "decision"

    id_decision: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    verdict: Mapped[str] = mapped_column(String(9))
    motif: Mapped[str | None] = mapped_column(String(1000))
    date_decision: Mapped[datetime] = mapped_column(server_default=func.now())
    id_version: Mapped[UUID] = mapped_column(ForeignKey("version.id_version"))
    id_relecteur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
