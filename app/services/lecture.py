"""Reconstitution du diagramme ChartDB à partir de l'état courant (DRAFTDB-41, CU 1.6).

Le dossier (§ 3.2.6) : à l'ouverture, le serveur reconstitue les DBTable (avec leurs fields
et indexes) et les relations à partir des tables du schéma. Les éléments supprimés
logiquement (date_suppression) ne sont pas renvoyés.

Les lectures passent par les dépôts (app/repositories) : ce module ne fait que mettre en forme (P1).
"""

from collections.abc import Mapping, Sequence
from datetime import datetime

from app.repositories import Depots
from app.schemas.projets import ProjetOuvertComplet


def _ms(date: datetime) -> int:
    return int(date.timestamp() * 1000)


def _sans_none(valeurs: dict) -> dict:
    return {cle: valeur for cle, valeur in valeurs.items() if valeur is not None}


def _champs_par_table(colonnes: Sequence[Mapping], visibles: dict[str, int]) -> dict[str, list]:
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
    index: Sequence[Mapping],
    colonnes_index: Sequence[Mapping],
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
    tables: Sequence[Mapping],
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


def _relations(relations: Sequence[Mapping], visibles: dict[str, int]) -> list[dict]:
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


async def reconstituer_diagramme(depots: Depots, projet: ProjetOuvertComplet) -> dict:
    """Diagramme ChartDB (P1) de l'état courant du projet : éléments supprimés logiquement exclus (RG-15)."""
    tables = await depots.schema.lire_tables(projet.id_projet)
    colonnes = await depots.schema.lire_colonnes(projet.id_projet)

    visibles = {t["id_element"]: _ms(t["date_creation"]) for t in tables}
    ids_colonnes = {c["id_element"] for c in colonnes if c["id_table"] in visibles}
    index_par_table = _index_par_table(
        await depots.schema.lire_index(projet.id_projet),
        await depots.schema.lire_colonnes_index(projet.id_projet),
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
        "relationships": _relations(await depots.relations.visibles(id_projet=projet.id_projet), visibles),
        "areas": annexes.get("areas", []),
        "notes": annexes.get("notes", []),
        "customTypes": annexes.get("customTypes", []),
        "dependencies": annexes.get("dependencies", []),
        "createdAt": cree,
        "updatedAt": cree,
    }
