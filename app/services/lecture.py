"""Reconstitution du diagramme ChartDB à partir de l'état courant (DRAFTDB-41, CU 1.6).

Le dossier (§ 3.2.6) : à l'ouverture, le serveur reconstitue les DBTable (avec leurs fields
et indexes) et les relations à partir des tables du schéma. Les éléments supprimés
logiquement (date_suppression) ne sont pas renvoyés.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.schemas.projets import ProjetOuvertComplet


def _ms(date: datetime) -> int:
    return int(date.timestamp() * 1000)


def _sans_none(valeurs: dict) -> dict:
    return {cle: valeur for cle, valeur in valeurs.items() if valeur is not None}


_LIRE_TABLES = """SELECT t.*, e.date_creation FROM table_schema t
                  JOIN element_schema e ON e.id_element = t.id_element
                  WHERE e.id_projet = :p AND e.date_suppression IS NULL
                  ORDER BY e.date_creation, t.id_element"""
_LIRE_COLONNES = """SELECT c.*, e.date_creation FROM colonne c
                    JOIN element_schema e ON e.id_element = c.id_element
                    WHERE e.id_projet = :p AND e.date_suppression IS NULL
                    ORDER BY c.id_table, c.rang"""
_LIRE_INDEX = """SELECT i.* FROM index_schema i
                 JOIN element_schema e ON e.id_element = i.id_table
                 WHERE e.id_projet = :p AND e.date_suppression IS NULL
                 ORDER BY i.id_index"""
_LIRE_COLONNES_INDEX = """SELECT ci.* FROM colonne_index ci
                          JOIN index_schema i ON i.id_index = ci.id_index
                          JOIN element_schema e ON e.id_element = i.id_table
                          WHERE e.id_projet = :p AND e.date_suppression IS NULL
                          ORDER BY ci.id_index, ci.rang"""
# Relation visible (RG-15) : ses deux colonnes sont actives. Chaque filtre est facultatif (paramètre NULL).
_RELATIONS_VISIBLES = """SELECT r.*, cs.id_table AS id_table_source, cc.id_table AS id_table_cible, es.date_creation,
                                cs.nom AS nom_source, cs.type_donnee AS type_source,
                                cc.nom AS nom_cible, cc.type_donnee AS type_cible
                         FROM relation r
                         JOIN colonne cs ON cs.id_element = r.id_colonne_source
                         JOIN colonne cc ON cc.id_element = r.id_colonne_cible
                         JOIN element_schema es ON es.id_element = r.id_colonne_source
                         JOIN element_schema ec ON ec.id_element = r.id_colonne_cible
                         WHERE es.date_suppression IS NULL AND ec.date_suppression IS NULL
                           AND (CAST(:p AS UUID) IS NULL OR es.id_projet = :p)
                           AND (CAST(:t AS VARCHAR) IS NULL OR :t IN (cs.id_table, cc.id_table))
                           AND (CAST(:ids AS VARCHAR[]) IS NULL
                                OR r.id_colonne_source = ANY(:ids) OR r.id_colonne_cible = ANY(:ids))
                         ORDER BY r.id_relation"""


def lire(db: Session, requete: str, parametres: dict) -> Sequence[RowMapping]:
    """Exécute une requête de lecture (texte fixe, paramètres nommés) et renvoie ses lignes."""
    return db.execute(text(requete), parametres).mappings().all()


def relations_visibles(
    db: Session,
    *,
    id_projet: UUID | None = None,
    id_table: str | None = None,
    id_colonnes: list[str] | None = None,
) -> Sequence[RowMapping]:
    """Relations visibles dans le schéma courant (RG-15 : leurs deux colonnes ne sont pas supprimées).

    Filtres facultatifs et cumulables : le projet (par la colonne source), une table (source ou cible), des colonnes
    (source ou cible). Chaque ligne donne la relation, la table et le nom et le type de ses deux colonnes, et la date
    de création de la colonne source. Seule définition de la visibilité d'une relation pour la lecture du projet,
    les liens d'une table ou d'une colonne (409) et les avertissements de la modification d'une table.
    """
    return lire(db, _RELATIONS_VISIBLES, {"p": id_projet, "t": id_table, "ids": id_colonnes})


def _champs_par_table(colonnes: Sequence[RowMapping], visibles: dict[str, int]) -> dict[str, list]:
    """Champs ChartDB (P1) des colonnes des tables visibles, groupés par table, dans l'ordre de `rang`."""
    champs: dict[str, list] = {}
    for c in colonnes:
        if c["id_table"] not in visibles:
            continue
        champs.setdefault(c["id_table"], []).append(
            _sans_none({
                "id": c["id_element"],
                "name": c["nom"],
                "type": {"id": c["type_donnee"], "name": c["type_donnee"]},
                "primaryKey": c["cle_primaire"],
                "unique": c["est_unique"],
                "nullable": c["nullable"],
                "increment": c["auto_increment"],
                "characterMaximumLength": c["taille"],
                "precision": c["precision_num"],
                "scale": c["echelle"],
                "default": c["valeur_defaut"],
                "collation": c["interclassement"],
                "comments": c["commentaire"],
                "createdAt": _ms(c["date_creation"]),
            }),
        )
    return champs


def _index_par_table(
    index: Sequence[RowMapping],
    colonnes_index: Sequence[RowMapping],
    visibles: dict[str, int],
    ids_colonnes: set[str],
) -> dict[str, list]:
    """Index ChartDB (P1) des tables visibles, groupés par table ; `fieldIds` ne garde que les colonnes visibles."""
    colonnes_de_index: dict[str, list[str]] = {}
    for ci in colonnes_index:
        if ci["id_colonne"] in ids_colonnes:
            colonnes_de_index.setdefault(ci["id_index"], []).append(ci["id_colonne"])

    index_par_table: dict[str, list] = {}
    for i in index:
        if i["id_table"] not in visibles:
            continue
        index_par_table.setdefault(i["id_table"], []).append(
            _sans_none({
                "id": i["id_index"],
                "name": i["nom"],
                "unique": i["est_unique"],
                "fieldIds": colonnes_de_index.get(i["id_index"], []),
                "type": i["type_index"],
                "isPrimaryKey": i["est_cle_primaire"],
                "createdAt": visibles[i["id_table"]],
            }),
        )
    return index_par_table


def _tables(
    tables: Sequence[RowMapping],
    visibles: dict[str, int],
    champs_par_table: dict[str, list],
    index_par_table: dict[str, list],
) -> list[dict]:
    """DBTable ChartDB (P1), avec leurs champs et leurs index."""
    return [
        _sans_none({
            "id": t["id_element"],
            "name": t["nom"],
            "schema": t["schema_sql"],
            "x": float(t["position_x"]),
            "y": float(t["position_y"]),
            "width": None if t["largeur"] is None else float(t["largeur"]),
            "color": t["couleur"],
            "isView": t["est_vue"],
            "comments": t["commentaire"],
            "fields": champs_par_table.get(t["id_element"], []),
            "indexes": index_par_table.get(t["id_element"], []),
            "createdAt": visibles[t["id_element"]],
        })
        for t in tables
    ]


def _relations(relations: Sequence[RowMapping], visibles: dict[str, int]) -> list[dict]:
    """DBRelationship ChartDB (P1) dont les deux tables sont visibles."""
    return [
        {
            "id": r["id_relation"],
            "name": r["nom"],
            "sourceTableId": r["id_table_source"],
            "targetTableId": r["id_table_cible"],
            "sourceFieldId": r["id_colonne_source"],
            "targetFieldId": r["id_colonne_cible"],
            "sourceCardinality": r["cardinalite_source"],
            "targetCardinality": r["cardinalite_cible"],
            "createdAt": _ms(r["date_creation"]),
        }
        for r in relations
        if r["id_table_source"] in visibles and r["id_table_cible"] in visibles
    ]


def reconstituer_diagramme(db: Session, projet: ProjetOuvertComplet | RowMapping) -> dict:
    """Diagramme ChartDB (P1) de l'état courant du projet : éléments supprimés logiquement exclus (RG-15)."""
    p = {"p": projet.id_projet}
    tables = lire(db, _LIRE_TABLES, p)
    colonnes = lire(db, _LIRE_COLONNES, p)

    visibles = {t["id_element"]: _ms(t["date_creation"]) for t in tables}
    ids_colonnes = {c["id_element"] for c in colonnes if c["id_table"] in visibles}
    index_par_table = _index_par_table(
        lire(db, _LIRE_INDEX, p),
        lire(db, _LIRE_COLONNES_INDEX, p),
        visibles,
        ids_colonnes,
    )

    annexes = projet.annexes or {}
    cree = _ms(projet.date_creation)
    return {
        "id": str(projet.id_projet),
        "name": projet.nom,
        "databaseType": projet.type_base,
        "tables": _tables(tables, visibles, _champs_par_table(colonnes, visibles), index_par_table),
        "relationships": _relations(relations_visibles(db, id_projet=projet.id_projet), visibles),
        "areas": annexes.get("areas", []),
        "notes": annexes.get("notes", []),
        "customTypes": annexes.get("customTypes", []),
        "dependencies": annexes.get("dependencies", []),
        "createdAt": cree,
        "updatedAt": cree,
    }
