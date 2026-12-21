"""Reconstitution du diagramme ChartDB à partir de l'état courant (DRAFTDB-41, CU 1.6).

Le dossier (§ 3.2.6) : à l'ouverture, le serveur reconstitue les DBTable (avec leurs fields
et indexes) et les relations à partir des tables du schéma. Les éléments supprimés
logiquement (date_suppression) ne sont pas renvoyés.

Requêtes écrites avec les modèles ORM (DRAFTDB-130) : select() sur les classes de app/modeles au lieu de text().
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, inspect, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session, aliased

from app.modeles import Base, Colonne, ColonneIndex, ElementSchema, IndexSchema, Relation, TableSchema
from app.schemas.projets import ProjetOuvertComplet


def _ms(date: datetime) -> int:
    return int(date.timestamp() * 1000)


def _sans_none(valeurs: dict) -> dict:
    return {cle: valeur for cle, valeur in valeurs.items() if valeur is not None}


def _colonnes(modele: type[Base]) -> list[InstrumentedAttribute]:
    """Toutes les colonnes d'un modèle (l'équivalent de « t.* »), lues comme des valeurs et non comme des objets.

    Les lignes n'entrent pas dans la session : une lecture faite après une écriture du même service relit la base.
    """
    return [getattr(modele, attribut.key) for attribut in inspect(modele).column_attrs]


def _lire_tables(db: Session, id_projet: UUID) -> Sequence[RowMapping]:
    """Tables actives du projet, avec la date de création de leur élément, dans l'ordre de création."""
    requete = (
        select(*_colonnes(TableSchema), ElementSchema.date_creation)
        .select_from(TableSchema)
        .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
        .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
        .order_by(ElementSchema.date_creation, TableSchema.id_element)
    )
    return db.execute(requete).mappings().all()


def _lire_colonnes(db: Session, id_projet: UUID) -> Sequence[RowMapping]:
    """Colonnes actives du projet, avec la date de création de leur élément, par table et par rang."""
    requete = (
        select(*_colonnes(Colonne), ElementSchema.date_creation)
        .select_from(Colonne)
        .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
        .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
        .order_by(Colonne.id_table, Colonne.rang)
    )
    return db.execute(requete).mappings().all()


def _lire_index(db: Session, id_projet: UUID) -> Sequence[RowMapping]:
    """Index des tables actives du projet : sa visibilité est celle de sa table."""
    requete = (
        select(*_colonnes(IndexSchema))
        .join(ElementSchema, ElementSchema.id_element == IndexSchema.id_table)
        .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
        .order_by(IndexSchema.id_index)
    )
    return db.execute(requete).mappings().all()


def _lire_colonnes_index(db: Session, id_projet: UUID) -> Sequence[RowMapping]:
    """Colonnes des index des tables actives du projet, par index et par rang."""
    requete = (
        select(*_colonnes(ColonneIndex))
        .join(IndexSchema, IndexSchema.id_index == ColonneIndex.id_index)
        .join(ElementSchema, ElementSchema.id_element == IndexSchema.id_table)
        .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
        .order_by(ColonneIndex.id_index, ColonneIndex.rang)
    )
    return db.execute(requete).mappings().all()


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
    source, cible = aliased(Colonne), aliased(Colonne)
    element_source, element_cible = aliased(ElementSchema), aliased(ElementSchema)
    requete = (
        select(
            *_colonnes(Relation),
            source.id_table.label("id_table_source"),
            cible.id_table.label("id_table_cible"),
            element_source.date_creation,
            source.nom.label("nom_source"),
            source.type_donnee.label("type_source"),
            cible.nom.label("nom_cible"),
            cible.type_donnee.label("type_cible"),
        )
        .select_from(Relation)
        .join(source, source.id_element == Relation.id_colonne_source)
        .join(cible, cible.id_element == Relation.id_colonne_cible)
        .join(element_source, element_source.id_element == Relation.id_colonne_source)
        .join(element_cible, element_cible.id_element == Relation.id_colonne_cible)
        .where(element_source.date_suppression.is_(None), element_cible.date_suppression.is_(None))
        .order_by(Relation.id_relation)
    )
    # Chaque filtre n'est ajouté que s'il est donné (l'ancien « paramètre NULL » de la requête SQL).
    if id_projet is not None:
        requete = requete.where(element_source.id_projet == id_projet)
    if id_table is not None:
        requete = requete.where(or_(source.id_table == id_table, cible.id_table == id_table))
    if id_colonnes is not None:
        requete = requete.where(
            or_(Relation.id_colonne_source.in_(id_colonnes), Relation.id_colonne_cible.in_(id_colonnes)),
        )
    return db.execute(requete).mappings().all()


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
    tables = _lire_tables(db, projet.id_projet)
    colonnes = _lire_colonnes(db, projet.id_projet)

    visibles = {t["id_element"]: _ms(t["date_creation"]) for t in tables}
    ids_colonnes = {c["id_element"] for c in colonnes if c["id_table"] in visibles}
    index_par_table = _index_par_table(
        _lire_index(db, projet.id_projet),
        _lire_colonnes_index(db, projet.id_projet),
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
