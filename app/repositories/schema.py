"""Dépôt du schéma d'un projet : tables, colonnes et index (`element_schema`, `table_schema`, `colonne`,
`index_schema`, `colonne_index`).

Les relations (clés étrangères) ont leur propre dépôt : `relations.py`.
"""

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import Executable, delete, exists, func, insert, or_, select, update
from sqlalchemy.exc import DataError

from app.modeles import Colonne, ColonneIndex, ElementSchema, IndexSchema, Relation, TableSchema
from app.repositories.base import Repository, toutes_les_colonnes


@dataclass
class LignesSchema:
    """Lignes à insérer dans les tables du schéma, une liste de dictionnaires par table.

    Elles sont construites par `services.importer.construire_lignes` (traduction ChartDB -> lignes, fonction pure) et
    écrites par `SchemaRepository.inserer_lignes`.
    """

    elements: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    colonnes: list[dict] = field(default_factory=list)
    index: list[dict] = field(default_factory=list)
    colonnes_index: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)

    @property
    def nb_elements(self) -> int:
        return len(self.tables) + len(self.colonnes) + len(self.index) + len(self.relations)


# Les lignes de construire_lignes (services/importer.py) portent les noms des paramètres du SQL d'origine ; l'ORM
# attend les noms des attributs des modèles. Ces fonctions font la traduction, sans changer les valeurs.
def _attributs_element(e: dict) -> dict:
    return {"id_element": e["id"], "nature": e["nature"], "id_projet": e["projet"]}


def _attributs_table(t: dict) -> dict:
    return {
        "id_element": t["id"],
        "nom": t["nom"],
        "schema_sql": t["schema_sql"],
        "position_x": t["x"],
        "position_y": t["y"],
        "largeur": t["largeur"],
        "couleur": t["couleur"],
        "commentaire": t["commentaire"],
        "est_vue": t["est_vue"],
    }


def _attributs_colonne(c: dict, *, avec_table: bool = True) -> dict:
    """Sans `avec_table`, la table de la colonne n'est pas réécrite (mise à jour d'une colonne reprise)."""
    attributs = {"id_element": c["id"], **{k: v for k, v in c.items() if k not in {"id", "id_table"}}}
    if avec_table:
        attributs["id_table"] = c["id_table"]
    return attributs


def _attributs_index(i: dict, *, avec_table: bool = True) -> dict:
    """Sans `avec_table`, la table de l'index n'est pas réécrite (mise à jour d'un index repris)."""
    attributs = {"id_index": i["id"], **{k: v for k, v in i.items() if k not in {"id", "id_table"}}}
    if avec_table:
        attributs["id_table"] = i["id_table"]
    return attributs


def _attributs_relation(r: dict) -> dict:
    return {**{k: v for k, v in r.items() if k != "id"}, "id_relation": r["id"]}


class SchemaRepository(Repository):
    # --- Lecture de l'état courant (reconstitution du diagramme, CU 1.6) ---------------------------------------

    async def lire_tables(self, id_projet: UUID) -> list[dict[str, Any]]:
        """Tables actives du projet, avec la date de création de leur élément, dans l'ordre de création."""
        requete = (
            select(*toutes_les_colonnes(TableSchema), ElementSchema.date_creation)
            .select_from(TableSchema)
            .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
            .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
            .order_by(ElementSchema.date_creation, TableSchema.id_element)
        )
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def lire_colonnes(self, id_projet: UUID) -> list[dict[str, Any]]:
        """Colonnes actives du projet, avec la date de création de leur élément, par table et par rang."""
        requete = (
            select(*toutes_les_colonnes(Colonne), ElementSchema.date_creation)
            .select_from(Colonne)
            .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
            .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
            .order_by(Colonne.id_table, Colonne.rang)
        )
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def lire_index(self, id_projet: UUID) -> list[dict[str, Any]]:
        """Index des tables actives du projet : sa visibilité est celle de sa table."""
        requete = (
            select(*toutes_les_colonnes(IndexSchema))
            .join(ElementSchema, ElementSchema.id_element == IndexSchema.id_table)
            .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
            .order_by(IndexSchema.id_index)
        )
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def lire_colonnes_index(self, id_projet: UUID) -> list[dict[str, Any]]:
        """Colonnes des index des tables actives du projet, par index et par rang."""
        requete = (
            select(*toutes_les_colonnes(ColonneIndex))
            .join(IndexSchema, IndexSchema.id_index == ColonneIndex.id_index)
            .join(ElementSchema, ElementSchema.id_element == IndexSchema.id_table)
            .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
            .order_by(ColonneIndex.id_index, ColonneIndex.rang)
        )
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def compter_tables_actives(self, id_projet: UUID) -> int:
        """Nombre de tables non supprimées du projet (l'import demande confirmation pour remplacer un schéma)."""
        return (
            await self._db.execute(
                select(func.count())
                .select_from(ElementSchema)
                .where(
                    ElementSchema.id_projet == id_projet,
                    ElementSchema.nature == "TABLE",
                    ElementSchema.date_suppression.is_(None),
                ),
            )
        ).scalar_one()

    # --- Contrôles de l'ajout d'une table (CU 2.1) et de la modification (CU 2.2) --------------------------------

    async def nom_table_pris(
        self,
        id_projet: UUID,
        nom: str,
        schema_sql: str | None,
        *,
        sauf: str | None = None,
    ) -> bool:
        """RG-10 : une table active du projet porte-t-elle ce nom, dans le même schéma SQL, casse ignorée ?

        Le schéma SQL absent ou vide sont équivalents. `sauf` écarte une table (celle qu'on renomme).
        """
        requete = (
            select(TableSchema.id_element)
            .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
            .where(
                ElementSchema.id_projet == id_projet,
                ElementSchema.date_suppression.is_(None),
                func.lower(TableSchema.nom) == func.lower(nom),
                func.lower(func.coalesce(TableSchema.schema_sql, "")) == func.lower(schema_sql or ""),
            )
            .limit(1)
        )
        if sauf is not None:
            requete = requete.where(TableSchema.id_element != sauf)
        return (await self._db.execute(requete)).first() is not None

    async def elements_existants(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        """Éléments (tables et colonnes) déjà en base parmi ces identifiants, tous projets confondus (P3).

        Pour une colonne, `id_table` donne sa table ; pour une table, il est vide.
        """
        lignes = (
            await self._db.execute(
                select(
                    ElementSchema.id_element,
                    ElementSchema.nature,
                    ElementSchema.id_projet,
                    ElementSchema.date_suppression,
                    Colonne.id_table,
                )
                .outerjoin(Colonne, Colonne.id_element == ElementSchema.id_element)
                .where(ElementSchema.id_element.in_(ids)),
            )
        ).mappings()
        return {ligne["id_element"]: dict(ligne) for ligne in lignes}

    async def index_existants(self, ids_index: list[str]) -> list[tuple[str, str]]:
        """(identifiant de l'index, identifiant de sa table) pour ceux qui existent déjà en base (P3)."""
        requete = select(IndexSchema.id_index, IndexSchema.id_table).where(IndexSchema.id_index.in_(ids_index))
        return list((await self._db.execute(requete)).all())

    async def table_active(self, id_projet: UUID, id_table: str) -> bool:
        """La table figure-t-elle dans le schéma courant du projet (non supprimée) ?"""
        try:
            return (
                await self._db.scalar(
                    select(TableSchema.id_element)
                    .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
                    .where(
                        TableSchema.id_element == id_table,
                        ElementSchema.id_projet == id_projet,
                        ElementSchema.date_suppression.is_(None),
                    ),
                )
                is not None
            )
        except DataError:  # identifiant que la base refuse (NUL, par exemple) : aucune table n'en porte un
            await self._db.rollback()
            return False

    async def index_de_la_table(self, id_table: str, id_colonne: str | None = None) -> list[dict[str, Any]]:
        """Index de la table, ou seulement ceux qui contiennent cette colonne. Chaque ligne : id_index et nom."""
        requete = select(IndexSchema.id_index, IndexSchema.nom).where(IndexSchema.id_table == id_table)
        if id_colonne is not None:  # seulement les index qui contiennent la colonne
            requete = requete.where(
                exists().where(ColonneIndex.id_index == IndexSchema.id_index, ColonneIndex.id_colonne == id_colonne),
            )
        return [dict(ligne) for ligne in (await self._db.execute(requete.order_by(IndexSchema.id_index))).mappings()]

    async def index_masques(self, id_table: str) -> set[str]:
        """Index de la table qui portent une colonne supprimée : ils disparaissent du schéma avec elle (RG-15)."""
        return set(
            await self._db.scalars(
                select(IndexSchema.id_index)
                .distinct()
                .join(ColonneIndex, ColonneIndex.id_index == IndexSchema.id_index)
                .join(ElementSchema, ElementSchema.id_element == ColonneIndex.id_colonne)
                .where(IndexSchema.id_table == id_table, ElementSchema.date_suppression.is_not(None)),
            ),
        )

    # --- Écritures : import, ajout et restauration d'une table ---------------------------------------------------

    async def _executer(self, instruction: Executable, lignes: list[dict]) -> None:
        """Exécute un insert() ou un update() de l'ORM pour toutes les lignes d'un coup (rien si la liste est vide).

        Les lignes sont envoyées tout de suite (pas au flush) : un refus de la base remonte ici, dans le try de
        l'appelant. render_nulls : une valeur None est écrite NULL, au lieu d'être omise de l'INSERT par l'ORM (ce qui
        laisserait la base appliquer son défaut et couperait l'envoi en plusieurs lots).
        """
        if lignes:
            await self._db.execute(instruction, lignes, execution_options={"render_nulls": True})

    async def inserer_lignes(self, lignes: LignesSchema) -> None:
        """Insère les éléments, tables, colonnes, index, colonnes d'index et relations d'un coup (INSERT groupés)."""
        await self._executer(insert(ElementSchema), [_attributs_element(e) for e in lignes.elements])
        await self._executer(insert(TableSchema), [_attributs_table(t) for t in lignes.tables])
        await self._executer(insert(Colonne), [_attributs_colonne(c) for c in lignes.colonnes])
        await self._executer(insert(IndexSchema), [_attributs_index(i) for i in lignes.index])
        await self._executer(insert(ColonneIndex), lignes.colonnes_index)  # mêmes noms que les attributs du modèle
        await self._executer(insert(Relation), [_attributs_relation(r) for r in lignes.relations])

    async def supprimer_logiquement_projet(self, id_projet: UUID) -> None:
        """Supprime logiquement tous les éléments actifs du projet (remplacement par un import, P4)."""
        # synchronize_session=False : aucun élément n'est chargé dans la session, inutile de relire.
        await self._db.execute(
            update(ElementSchema)
            .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
            .values(date_suppression=func.now())
            .execution_options(synchronize_session=False),
        )

    async def restaurer(self, id_table: str, lignes: LignesSchema) -> None:
        """Table supprimée reprise (RG-09, RG-15 précisées) : le corps reçu devient l'état de la table.

        - La table et les colonnes reprises redeviennent actives (date_suppression vidée) et prennent les valeurs
          reçues ; les colonnes nouvelles sont insérées ; les anciennes colonnes absentes du corps restent supprimées.
        - Les index reçus remplacent ceux de l'ancienne table. Les anciens index absents du corps sont retirés : un
          index n'a pas d'historique propre, son état passé reste dans l'opération de suppression de la table.
        - Les relations ne sont pas dans le corps : celles dont les deux colonnes sont de nouveau actives
          réapparaissent, ce qui est le comportement attendu d'une annulation.

        Les mises à jour par clé primaire passent par update(Modèle) avec une liste de lignes (UPDATE … WHERE clé = …).
        """
        ids_colonnes = [c["id"] for c in lignes.colonnes]
        reprises = set(
            await self._db.scalars(
                select(Colonne.id_element).where(Colonne.id_table == id_table, Colonne.id_element.in_(ids_colonnes)),
            ),
        )
        await self._db.execute(
            update(ElementSchema)
            .where(ElementSchema.id_element.in_([id_table, *reprises]))
            .values(date_suppression=None),
        )
        await self._executer(update(TableSchema), [_attributs_table(t) for t in lignes.tables])
        await self._executer(
            update(Colonne),
            [_attributs_colonne(c, avec_table=False) for c in lignes.colonnes if c["id"] in reprises],
        )
        await self._executer(
            insert(ElementSchema),
            [_attributs_element(e) for e in lignes.elements if e["nature"] == "COLONNE" and e["id"] not in reprises],
        )
        await self._executer(
            insert(Colonne),
            [_attributs_colonne(c) for c in lignes.colonnes if c["id"] not in reprises],
        )

        ids_index = [i["id"] for i in lignes.index]
        await self._db.execute(  # anciens index absents du corps (colonne_index suit par ON DELETE CASCADE)
            delete(IndexSchema).where(IndexSchema.id_table == id_table, IndexSchema.id_index.not_in(ids_index)),
        )
        anciens = set(await self._db.scalars(select(IndexSchema.id_index).where(IndexSchema.id_table == id_table)))
        if anciens:
            await self._db.execute(delete(ColonneIndex).where(ColonneIndex.id_index.in_(anciens)))
        await self._executer(
            update(IndexSchema),
            [_attributs_index(i, avec_table=False) for i in lignes.index if i["id"] in anciens],
        )
        await self._executer(insert(IndexSchema), [_attributs_index(i) for i in lignes.index if i["id"] not in anciens])
        await self._executer(insert(ColonneIndex), lignes.colonnes_index)

    # --- Écritures : suppression d'une table (CU 2.3) -----------------------------------------------------------

    async def supprimer_logiquement_table(self, id_table: str) -> None:
        """Supprime logiquement la table et ses colonnes (RG-15, P4). Les colonnes déjà supprimées gardent leur date."""
        await self._db.execute(
            update(ElementSchema)
            .where(
                ElementSchema.date_suppression.is_(None),
                or_(
                    ElementSchema.id_element == id_table,
                    ElementSchema.id_element.in_(select(Colonne.id_element).where(Colonne.id_table == id_table)),
                ),
            )
            .values(date_suppression=func.now()),
        )

    # --- Disposition des tables --------------------------------------------------------------------------------

    async def modifier_disposition(self, dispositions: list[dict]) -> None:
        """Position, largeur et couleur de tables, en un envoi (`id`, `x`, `y`, `width`, `color`)."""
        await self._executer(
            update(TableSchema),
            [
                {
                    "id_element": d["id"],
                    "position_x": d["x"],
                    "position_y": d["y"],
                    "largeur": d["width"],
                    "couleur": d["color"],
                }
                for d in dispositions
            ],
        )

    # --- Modification d'une table (CU 2.2) ---------------------------------------------------------------------

    async def renommer_table(self, id_table: str, nom: str) -> None:
        await self._db.execute(update(TableSchema).where(TableSchema.id_element == id_table).values(nom=nom))
