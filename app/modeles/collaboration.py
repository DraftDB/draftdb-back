"""Domaine 5 : collaboration en séance (db/01_schema.sql, dossier § 3.2, figure 19)."""
# pylint: disable=too-few-public-methods

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.modeles.base import Base


class Discussion(Base):
    """Fil de discussion rattaché à l'identifiant d'une table ou d'une colonne, pas à son nom (RG-25, EX-12)."""

    __tablename__ = "discussion"

    id_discussion: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    statut: Mapped[str] = mapped_column(String(7), server_default=text("'OUVERTE'"))
    date_ouverture: Mapped[datetime] = mapped_column(server_default=func.now())
    id_element: Mapped[str] = mapped_column(ForeignKey("element_schema.id_element"))


class Message(Base):
    """Message d'une discussion : MESSAGE (contenu non vide, RG-26), CLOTURE ou REOUVERTURE."""

    __tablename__ = "message"

    id_message: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    nature: Mapped[str] = mapped_column(String(11))
    contenu: Mapped[str | None] = mapped_column(Text)
    date_envoi: Mapped[datetime] = mapped_column(server_default=func.now())
    id_discussion: Mapped[UUID] = mapped_column(ForeignKey("discussion.id_discussion"))
    id_auteur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class PriseDeMain(Base):
    """Demande et prise de main ; une seule EN_COURS par projet (RG-28, index partiel de la base)."""

    __tablename__ = "prise_de_main"

    id_prise: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    statut: Mapped[str] = mapped_column(String(10), server_default=text("'DEMANDEE'"))
    date_demande: Mapped[datetime] = mapped_column(server_default=func.now())
    date_reponse: Mapped[datetime | None]
    date_debut: Mapped[datetime | None]
    date_fin: Mapped[datetime | None]
    motif_fin: Mapped[str | None] = mapped_column(String(12))
    id_projet: Mapped[UUID] = mapped_column(ForeignKey("projet.id_projet"))
    id_demandeur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    id_arbitre: Mapped[UUID | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
