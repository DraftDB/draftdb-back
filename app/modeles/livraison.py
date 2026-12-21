"""Domaine 4 : livraison et reprise de l'existant (db/01_schema.sql, dossier § 3.2, figure 18)."""
# pylint: disable=too-few-public-methods

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.modeles.base import Base


class ScriptSql(Base):
    """Script de création ou de migration produit pour un dialecte (RG-21) : version de départ si migration."""

    __tablename__ = "script_sql"

    id_script: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    nature: Mapped[str] = mapped_column(String(9))
    dialecte: Mapped[str] = mapped_column(String(10))
    nom_fichier: Mapped[str] = mapped_column(String(255))
    contenu: Mapped[str] = mapped_column(Text)
    pertes_signalees: Mapped[dict[str, Any] | None]
    date_generation: Mapped[datetime] = mapped_column(server_default=func.now())
    id_version_depart: Mapped[UUID | None] = mapped_column(ForeignKey("version.id_version"))
    id_version_arrivee: Mapped[UUID] = mapped_column(ForeignKey("version.id_version"))
    id_auteur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class ImportDump(Base):
    """Trace d'un import : caractéristiques du fichier et rapport, jamais son contenu (RG-24, P6).

    id_version_produite reste vide : l'import ne crée pas de version (CU 1.5, RG-17).
    """

    __tablename__ = "import_dump"

    id_import: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    nom_fichier: Mapped[str] = mapped_column(String(255))
    dialecte: Mapped[str] = mapped_column(String(10))
    taille_octets: Mapped[int] = mapped_column(BigInteger)
    date_import: Mapped[datetime] = mapped_column(server_default=func.now())
    nb_elements_crees: Mapped[int]
    rapport: Mapped[dict[str, Any]]
    id_projet: Mapped[UUID] = mapped_column(ForeignKey("projet.id_projet"))
    id_auteur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    id_version_produite: Mapped[UUID | None] = mapped_column(ForeignKey("version.id_version"))
