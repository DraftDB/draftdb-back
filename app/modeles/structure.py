"""Domaine 2 : structure du schéma (db/01_schema.sql, dossier § 3.2, figure 16).

Identifiants ChartDB (VARCHAR(25)), fournis par le navigateur et jamais régénérés (P3) : aucun défaut côté base.
Spécialisation par clé primaire partagée : table_schema et colonne ont pour clé l'id de element_schema.
Seul element_schema porte date_suppression (P4, suppression logique).
"""
# pylint: disable=too-few-public-methods

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CHAR, ForeignKey, Numeric, SmallInteger, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.modeles.base import Base

ID_CHARTDB = String(25)
NOM_SQL = String(63)  # limite commune à MySQL et PostgreSQL (RG-10)


class ElementSchema(Base):
    """Table ou colonne du schéma conçu : nature TABLE ou COLONNE, date de suppression logique (P4)."""

    __tablename__ = "element_schema"

    id_element: Mapped[str] = mapped_column(ID_CHARTDB, primary_key=True)
    nature: Mapped[str] = mapped_column(String(7))
    date_creation: Mapped[datetime] = mapped_column(server_default=func.now())
    date_suppression: Mapped[datetime | None]
    id_projet: Mapped[UUID] = mapped_column(ForeignKey("projet.id_projet"))


class TableSchema(Base):
    """Table du schéma conçu (DBTable de ChartDB)."""

    __tablename__ = "table_schema"

    id_element: Mapped[str] = mapped_column(ID_CHARTDB, ForeignKey("element_schema.id_element"), primary_key=True)
    nom: Mapped[str] = mapped_column(NOM_SQL)
    schema_sql: Mapped[str | None] = mapped_column(NOM_SQL)
    position_x: Mapped[Decimal] = mapped_column(Numeric(8, 2), server_default=text("0"))
    position_y: Mapped[Decimal] = mapped_column(Numeric(8, 2), server_default=text("0"))
    largeur: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    couleur: Mapped[str | None] = mapped_column(CHAR(7))
    commentaire: Mapped[str | None] = mapped_column(Text)
    est_vue: Mapped[bool] = mapped_column(server_default=text("false"))


class Colonne(Base):
    """Colonne d'une table (DBField de ChartDB) ; rang = position dans fields, à partir de 1 (RG-12)."""

    __tablename__ = "colonne"

    id_element: Mapped[str] = mapped_column(ID_CHARTDB, ForeignKey("element_schema.id_element"), primary_key=True)
    nom: Mapped[str] = mapped_column(NOM_SQL)
    rang: Mapped[int] = mapped_column(SmallInteger)
    type_donnee: Mapped[str] = mapped_column(String(30))
    taille: Mapped[str | None] = mapped_column(String(10))
    precision_num: Mapped[int | None] = mapped_column(SmallInteger)
    echelle: Mapped[int | None] = mapped_column(SmallInteger)
    nullable: Mapped[bool] = mapped_column(server_default=text("true"))
    est_unique: Mapped[bool] = mapped_column(server_default=text("false"))
    cle_primaire: Mapped[bool] = mapped_column(server_default=text("false"))
    auto_increment: Mapped[bool] = mapped_column(server_default=text("false"))
    valeur_defaut: Mapped[str | None] = mapped_column(String(255))
    interclassement: Mapped[str | None] = mapped_column(NOM_SQL)
    commentaire: Mapped[str | None] = mapped_column(Text)
    id_table: Mapped[str] = mapped_column(ForeignKey("table_schema.id_element"))


class IndexSchema(Base):
    """Index d'une table (DBIndex de ChartDB)."""

    __tablename__ = "index_schema"

    id_index: Mapped[str] = mapped_column(ID_CHARTDB, primary_key=True)
    nom: Mapped[str] = mapped_column(NOM_SQL)
    est_unique: Mapped[bool] = mapped_column(server_default=text("false"))
    type_index: Mapped[str | None] = mapped_column(String(10))
    est_cle_primaire: Mapped[bool] = mapped_column(server_default=text("false"))
    id_table: Mapped[str] = mapped_column(ForeignKey("table_schema.id_element"))


class ColonneIndex(Base):
    """Colonne d'un index ; rang = position dans fieldIds (RG-14). Seule clé étrangère en ON DELETE CASCADE."""

    __tablename__ = "colonne_index"

    id_index: Mapped[str] = mapped_column(ForeignKey("index_schema.id_index", ondelete="CASCADE"), primary_key=True)
    id_colonne: Mapped[str] = mapped_column(ForeignKey("colonne.id_element"), primary_key=True)
    rang: Mapped[int] = mapped_column(SmallInteger)


class Relation(Base):
    """Clé étrangère entre deux colonnes (DBRelationship) : source = colonne qui porte la clé, cible = référencée."""

    __tablename__ = "relation"

    id_relation: Mapped[str] = mapped_column(ID_CHARTDB, primary_key=True)
    nom: Mapped[str] = mapped_column(NOM_SQL)
    cardinalite_source: Mapped[str] = mapped_column(String(4))  # one ou many (RG-13)
    cardinalite_cible: Mapped[str] = mapped_column(String(4))
    id_colonne_source: Mapped[str] = mapped_column(ForeignKey("colonne.id_element"))
    id_colonne_cible: Mapped[str] = mapped_column(ForeignKey("colonne.id_element"))
