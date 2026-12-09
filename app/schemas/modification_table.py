"""Modification d'une table (CU 2.2) : requête et réponse de PATCH /api/projets/{id_projet}/tables/{id_table}.

Un PATCH porte **un seul changement** (RG-16 : une modification, une opération). Le corps est un objet dont
le champ ``nature`` dit la nature du changement ; les autres champs sont ceux de cette nature (union discriminée).
Ce module ne vérifie que la forme du changement (422) ; ce qui dépend de la base (table et colonne existantes,
RG-10, RG-11, RG-12, confirmation) est contrôlé par le service.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.avertissements import Avertissement
from app.schemas.chartdb import DBField, DBFieldType, IdChartDB, Nom

__all__ = [
    "AjouterColonne",
    "ChampsColonne",
    "ModificationTable",
    "ModifierClePrimaire",
    "ModifierColonne",
    "RenommerColonne",
    "RenommerTable",
    "SupprimerColonne",
    "TableModifiee",
]


class _Changement(BaseModel):
    # Un champ inconnu est refusé : une faute de frappe ne doit pas être ignorée en silence.
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RenommerTable(_Changement):
    """Renommer la table ; son identifiant ChartDB ne change pas (RG-09)."""

    nature: Literal["renommer_table"]
    name: Nom


class AjouterColonne(_Changement):
    """Ajouter une colonne, décrite au format ChartDB (P1). Elle prend le dernier rang de la table."""

    nature: Literal["ajouter_colonne"]
    field: DBField


class RenommerColonne(_Changement):
    """Renommer une colonne ; son identifiant ChartDB ne change pas (RG-09)."""

    nature: Literal["renommer_colonne"]
    id_colonne: IdChartDB
    name: Nom


class ChampsColonne(_Changement):
    """Propriétés à modifier d'une colonne : seules les propriétés envoyées changent (les autres sont conservées).

    ``type``, ``nullable``, ``unique`` et ``increment`` ne peuvent pas être nuls ; les autres propriétés peuvent
    être envoyées à ``null`` pour être vidées. Au moins une propriété est exigée.
    """

    type: DBFieldType | None = None
    character_maximum_length: str | None = Field(None, alias="characterMaximumLength", max_length=10)
    precision: int | None = Field(None, ge=0, le=32767)
    scale: int | None = Field(None, ge=0, le=32767)
    nullable: bool | None = None
    unique: bool | None = None
    increment: bool | None = None
    default: str | None = Field(None, max_length=255)
    collation: str | None = Field(None, max_length=63)
    comments: str | None = None

    @model_validator(mode="after")
    def verifier_proprietes(self) -> Self:
        proprietes = self.model_fields_set
        if not proprietes:
            raise ValueError("Aucune propriété à modifier : envoyer au moins une propriété de la colonne.")
        for nom in ("type", "nullable", "unique", "increment"):
            if nom in proprietes and getattr(self, nom) is None:
                raise ValueError(f"La propriété {nom!r} ne peut pas être nulle.")
        return self


class ModifierColonne(_Changement):
    """Modifier des propriétés d'une colonne, regroupées dans ``champs`` (format du front)."""

    nature: Literal["modifier_colonne"]
    id_colonne: IdChartDB
    champs: ChampsColonne


class SupprimerColonne(_Changement):
    """Supprimer (logiquement, RG-15) une colonne. Une colonne liée à une clé étrangère ou à un index demande
    la confirmation du concepteur, faute de quoi le serveur répond 409 sans rien modifier.

    Le front envoie la confirmation en query string (``?confirme_suppression=true``) ; la route la reporte ici.
    Le champ du corps reste accepté par compatibilité."""

    nature: Literal["supprimer_colonne"]
    id_colonne: IdChartDB
    confirme_suppression: bool = False


class ModifierClePrimaire(_Changement):
    """Remplacer la clé primaire (RG-12) : les colonnes listées deviennent la clé primaire, les autres ne le sont plus.

    Une liste vide retire la clé primaire (la table reçoit alors un avertissement, pas un refus).
    """

    nature: Literal["changer_cle_primaire"]
    ids_colonnes: list[IdChartDB]

    @model_validator(mode="after")
    def verifier_doublons(self) -> Self:
        if len(set(self.ids_colonnes)) != len(self.ids_colonnes):
            raise ValueError("Une colonne figure deux fois dans la clé primaire.")
        return self


ModificationTable = Annotated[
    RenommerTable | AjouterColonne | RenommerColonne | ModifierColonne | SupprimerColonne | ModifierClePrimaire,
    Field(discriminator="nature"),
]


class TableModifiee(BaseModel):
    """Réponse 200 : la table modifiée, le numéro de séquence de l'opération et les alertes (EX-05)."""

    table: dict  # objet DBTable de ChartDB tel que le serveur le calcule après le changement (P1)
    numero_sequence: int
    # Liste, vide ou non : table sans clé primaire (RG-12), lien devenu incompatible (RG-13).
    # Elle prévient, ne bloque pas.
    avertissements: list[Avertissement]
    # Premier avertissement ou null : le front lit `avertissements`, sinon `avertissement`.
    avertissement: Avertissement | None = None
