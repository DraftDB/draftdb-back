"""Domaine 1 : comptes, projets et journal (db/01_schema.sql, dossier § 3.2, figure 15)."""
# pylint: disable=too-few-public-methods

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, SmallInteger, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.modeles.base import Base


class Utilisateur(Base):
    """Compte de l'application : login unique (RG-01) et empreinte Argon2 du mot de passe."""

    __tablename__ = "utilisateur"

    id_utilisateur: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    login: Mapped[str] = mapped_column(String(50))
    empreinte_mdp: Mapped[str] = mapped_column(String(255))
    date_creation: Mapped[datetime] = mapped_column(server_default=func.now())
    nb_echecs_connexion: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    bloque_jusqu_au: Mapped[datetime | None]


class SessionUtilisateur(Base):
    """Connexion ouverte (table `session`) ; nommée ainsi pour ne pas masquer la Session de SQLAlchemy."""

    __tablename__ = "session"

    id_session: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    empreinte_jeton: Mapped[str] = mapped_column(String(255))
    date_ouverture: Mapped[datetime] = mapped_column(server_default=func.now())
    date_derniere_activite: Mapped[datetime] = mapped_column(server_default=func.now())
    date_expiration: Mapped[datetime]
    date_fermeture: Mapped[datetime | None]
    id_utilisateur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class Projet(Base):
    """Projet : son nom sert de nom au diagramme ChartDB ; numero_sequence est la dernière opération (RG-16)."""

    __tablename__ = "projet"

    id_projet: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    nom: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))
    date_creation: Mapped[datetime] = mapped_column(server_default=func.now())
    type_base: Mapped[str] = mapped_column(String(10), server_default=text("'generic'"))  # P5, RG-11
    annexes: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))  # format ChartDB (P1)
    numero_sequence: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    id_responsable: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class Participation(Base):
    """Rôles d'un utilisateur dans un projet, cumulables ; au moins un (RG-06, contrainte de la base)."""

    __tablename__ = "participation"

    id_utilisateur: Mapped[UUID] = mapped_column(ForeignKey("utilisateur.id_utilisateur"), primary_key=True)
    id_projet: Mapped[UUID] = mapped_column(ForeignKey("projet.id_projet"), primary_key=True)
    est_concepteur: Mapped[bool] = mapped_column(server_default=text("false"))
    est_relecteur: Mapped[bool] = mapped_column(server_default=text("false"))
    date_invitation: Mapped[datetime] = mapped_column(server_default=func.now())


class EvenementJournal(Base):
    """Événement du journal d'activité : nature en liste ouverte (CONNEXION_REUSSIE, VERSION, CONSULTATION…)."""

    __tablename__ = "evenement_journal"

    id_evenement: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    nature: Mapped[str] = mapped_column(String(40))
    horodatage: Mapped[datetime] = mapped_column(server_default=func.now())
    details: Mapped[dict[str, Any] | None]
    id_utilisateur: Mapped[UUID | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    id_projet: Mapped[UUID | None] = mapped_column(ForeignKey("projet.id_projet"))
