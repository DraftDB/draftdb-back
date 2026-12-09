import re
from typing import TYPE_CHECKING

from pydantic import BaseModel

from app.schemas.chartdb import DBTable
from app.schemas.mots_reserves import MOTS_RESERVES_MYSQL, MOTS_RESERVES_POSTGRESQL
from app.schemas.regles import compatibilite_types

if TYPE_CHECKING:
    from app.schemas.relations import RelationAjout
from app.schemas.tables import TableAjout

_IDENTIFIANT_SIMPLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class Avertissement(BaseModel):
    """Problème non bloquant, renvoyé avec la table ou l'import (EX-05)."""

    code: str
    message: str
    id_element: str | None = None  # identifiant ChartDB de la table ou de la colonne concernée


class TableAjoutee(BaseModel):
    table: dict  # objet DBTable de ChartDB tel qu'il est enregistré (P1)
    numero_sequence: int
    # Avertissement « table sans clé primaire » seulement (RG-12) : champ conservé pour le front existant.
    avertissement: Avertissement | None  # toujours présent dans la réponse : le client lit la même structure
    # Tous les avertissements non bloquants (EX-05) : clé primaire, mots réservés, noms à protéger.
    avertissements: list[Avertissement]
    # True si la table reprend l'identifiant d'une table supprimée du même projet (annuler, RG-09 précisée).
    restauree: bool


def _avertissement_nom(nom: str, nature: str, id_element: str) -> Avertissement | None:
    mot = nom.lower()
    sgbd = [s for s, mots in (("MySQL", MOTS_RESERVES_MYSQL), ("PostgreSQL", MOTS_RESERVES_POSTGRESQL)) if mot in mots]
    if sgbd:
        return Avertissement(
            code="NOM_RESERVE",
            id_element=id_element,
            message=f"Le nom de {nature} {nom!r} est un mot réservé de {' et de '.join(sgbd)} : "
            "il devra être protégé par des guillemets dans les scripts SQL.",
        )
    if not _IDENTIFIANT_SIMPLE.match(nom):
        return Avertissement(
            code="NOM_A_PROTEGER",
            id_element=id_element,
            message=f"Le nom de {nature} {nom!r} contient des caractères hors [A-Za-z0-9_] ou commence par un "
            "chiffre : il devra être protégé par des guillemets dans les scripts SQL.",
        )
    return None


def avertissement_cle_primaire(table: TableAjout) -> Avertissement | None:
    """EX-05, RG-12 : une table sans clé primaire est acceptée, avec un avertissement."""
    if any(champ.primary_key for champ in table.fields):
        return None
    return Avertissement(
        code="TABLE_SANS_CLE_PRIMAIRE",
        id_element=table.id,
        message=f"La table {table.name!r} n'a aucune colonne clé primaire (RG-12).",
    )


def avertissements_noms(table: DBTable) -> list[Avertissement]:
    """Avertissements sur les noms d'une table (objet DBTable) et de ses colonnes : mots réservés, noms à protéger."""
    candidats = [_avertissement_nom(table.name, "table", table.id)]
    candidats += [_avertissement_nom(champ.name, "colonne", champ.id) for champ in table.fields]
    return [a for a in candidats if a is not None]


def avertissements_table(table: TableAjout) -> list[Avertissement]:
    """Avertissements à l'ajout d'une table (CU 2.1) : clé primaire (RG-12), puis noms (RG-10)."""
    cle_primaire = avertissement_cle_primaire(table)
    return ([cle_primaire] if cle_primaire else []) + avertissements_noms(table)


def avertissements_relation(  # ruff: ignore[too-many-arguments]  # pylint: disable=too-many-arguments
    relation: "RelationAjout",
    type_source: str,
    type_cible: str,
    *,
    nom_source: str,
    nom_cible: str,
    en_double: bool,
) -> list[Avertissement]:
    """EX-05, RG-13 : avertissements non bloquants d'une relation (objet DBRelationship),
    la relation est créée quand même.

    Fonction pure : le service lui donne les types relus en base, les noms « table.colonne » de la source et de la
    cible, et le résultat de la recherche d'une relation en double. Ordre : type, relation en double, réflexive.
    """
    avertissements = []
    compatibilite = compatibilite_types(type_source, type_cible)
    if compatibilite == "incompatible":
        avertissements.append(
            Avertissement(
                code="TYPE_INCOMPATIBLE",
                id_element=relation.id,
                message=f"Les types de {nom_source} ({type_source!r}) et de "
                f"{nom_cible} ({type_cible!r}) sont incompatibles : la clé étrangère "
                "ne fonctionnera pas dans le script SQL (RG-13).",
            ),
        )
    elif compatibilite == "compatible":
        avertissements.append(
            Avertissement(
                code="TYPE_DIFFERENT",
                id_element=relation.id,
                message=f"Les types de {nom_source} ({type_source!r}) et de "
                f"{nom_cible} ({type_cible!r}) sont différents mais compatibles (RG-13).",
            ),
        )
    if en_double:
        avertissements.append(
            Avertissement(
                code="RELATION_EN_DOUBLE",
                id_element=relation.id,
                message="Une relation relie déjà ces deux colonnes dans le même sens.",
            ),
        )
    if relation.source_table_id == relation.target_table_id:
        avertissements.append(
            Avertissement(
                code="RELATION_REFLEXIVE",
                id_element=relation.id,
                message=f"La relation {nom_source} vers {nom_cible} relie une table à elle-même (hiérarchie) : "
                "elle est créée, vérifiez que c'est voulu.",
            ),
        )
    return avertissements
