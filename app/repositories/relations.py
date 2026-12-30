"""Dépôt des relations, c'est-à-dire des clés étrangères entre deux colonnes (table `relation`)."""

from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import aliased

from app.modeles import Colonne, ElementSchema, Relation, TableSchema
from app.repositories.base import Repository, toutes_les_colonnes


class RelationRepository(Repository):
    async def visibles(
        self,
        *,
        id_projet: UUID | None = None,
        id_table: str | None = None,
        id_colonnes: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Relations visibles dans le schéma courant (RG-15 : leurs deux colonnes ne sont pas supprimées).

        Filtres facultatifs et cumulables : le projet (par la colonne source), une table (source ou cible), des
        colonnes (source ou cible). Chaque ligne donne la relation, la table et le nom et le type de ses deux
        colonnes, et la date de création de la colonne source. Seule définition de la visibilité d'une relation pour
        la lecture du projet, les liens d'une table ou d'une colonne (409) et les avertissements de la modification
        d'une table.
        """
        source, cible = aliased(Colonne), aliased(Colonne)
        element_source, element_cible = aliased(ElementSchema), aliased(ElementSchema)
        requete = (
            select(
                *toutes_les_colonnes(Relation),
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
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def tables_actives(self, id_projet: UUID, ids_tables: list[str]) -> set[str]:
        """Parmi ces identifiants, ceux des tables qui existent, appartiennent au projet et ne sont pas supprimées."""
        return set(
            await self._db.scalars(
                select(TableSchema.id_element)
                .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
                .where(
                    TableSchema.id_element.in_(ids_tables),
                    ElementSchema.id_projet == id_projet,
                    ElementSchema.date_suppression.is_(None),
                ),
            ),
        )

    async def colonnes_pour_relation(self, id_projet: UUID, ids_colonnes: list[str]) -> dict[str, dict[str, Any]]:
        """Colonnes actives du projet parmi ces identifiants, avec ce que RG-13 demande de relire.

        Par identifiant de colonne : sa table (id_table, nom_table), son type, sa clé primaire et son unicité, et
        nb_cles, le nombre de colonnes clé primaire actives de sa table (plus d'une = clé primaire composite).
        """
        cle, element_cle = aliased(Colonne), aliased(ElementSchema)
        nb_cles = (  # sous-requête corrélée à la colonne lue (Colonne.id_table)
            select(func.count())
            .select_from(cle)
            .join(element_cle, element_cle.id_element == cle.id_element)
            .where(cle.id_table == Colonne.id_table, cle.cle_primaire, element_cle.date_suppression.is_(None))
            .scalar_subquery()
            .label("nb_cles")
        )
        lignes = (
            await self._db.execute(
                select(
                    Colonne.id_element,
                    Colonne.id_table,
                    Colonne.nom,
                    Colonne.type_donnee,
                    Colonne.cle_primaire,
                    Colonne.est_unique,
                    TableSchema.nom.label("nom_table"),
                    nb_cles,
                )
                .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
                .join(TableSchema, TableSchema.id_element == Colonne.id_table)
                .where(
                    Colonne.id_element.in_(ids_colonnes),
                    ElementSchema.id_projet == id_projet,
                    ElementSchema.date_suppression.is_(None),
                ),
            )
        ).mappings()
        return {ligne["id_element"]: dict(ligne) for ligne in lignes}

    async def existe(self, id_relation: str) -> bool:
        """Cet identifiant ChartDB de relation est-il déjà utilisé ? (P3)"""
        return (
            await self._db.scalar(select(Relation.id_relation).where(Relation.id_relation == id_relation)) is not None
        )

    async def nom_pris(self, id_projet: UUID, nom: str, *, sauf: str | None = None) -> bool:
        """RG-10 : une relation du projet porte-t-elle ce nom, casse ignorée ?

        `relation` n'a pas d'id_projet : on la rattache au projet par sa colonne source. Les relations masquées par la
        suppression logique de leur table comptent aussi, car elles réapparaissent si la table est restaurée (RG-09).
        `sauf` : la relation en cours de modification, qui garde le droit de porter son propre nom.
        """
        requete = (
            select(Relation.id_relation)
            .join(Colonne, Colonne.id_element == Relation.id_colonne_source)
            .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
            .where(ElementSchema.id_projet == id_projet, func.lower(Relation.nom) == func.lower(nom))
            .limit(1)
        )
        if sauf is not None:
            requete = requete.where(Relation.id_relation != sauf)
        return await self._db.scalar(requete) is not None

    async def en_double(self, id_colonne_source: str, id_colonne_cible: str, *, sauf: str | None = None) -> bool:
        """Une relation (autre que `sauf`) relie-t-elle déjà ce couple de colonnes, dans le même sens ?"""
        requete = (
            select(Relation.id_relation)
            .where(Relation.id_colonne_source == id_colonne_source, Relation.id_colonne_cible == id_colonne_cible)
            .limit(1)
        )
        if sauf is not None:
            requete = requete.where(Relation.id_relation != sauf)
        return await self._db.scalar(requete) is not None

    async def ajouter(self, ligne: dict[str, Any]) -> None:
        """Écrit la relation ; `ligne` vient de `services.importer.construire_lignes`. L'INSERT part tout de suite."""
        self._db.add(
            Relation(
                id_relation=ligne["id"],
                nom=ligne["nom"],
                cardinalite_source=ligne["cardinalite_source"],
                cardinalite_cible=ligne["cardinalite_cible"],
                id_colonne_source=ligne["id_colonne_source"],
                id_colonne_cible=ligne["id_colonne_cible"],
            ),
        )
        await self._db.flush()  # l'INSERT part ici : un refus de la base remonte chez l'appelant, dans son try

    async def visible(self, id_projet: UUID, id_relation: str) -> dict[str, Any] | None:
        """Relation au format ChartDB (P1) si elle est visible dans le schéma courant du projet, sinon None.

        Visible : ses deux colonnes et leurs tables appartiennent au projet et ne sont pas supprimées logiquement
        (RG-15), comme à l'ouverture du projet. Une relation inconnue, d'un autre projet ou masquée par la suppression
        de sa table ou de sa colonne est donc « introuvable », sans dire laquelle de ces raisons (ne rien révéler d'un
        autre projet).
        """
        # Colonnes source (cs) et cible (cc), leurs éléments (es, ec) et les éléments de leurs tables (ets, etc_).
        cs, cc = aliased(Colonne), aliased(Colonne)
        es, ec, ets, etc_ = (aliased(ElementSchema) for _ in range(4))
        ligne = (
            (
                await self._db.execute(
                    select(
                        Relation.id_relation,
                        Relation.nom,
                        Relation.cardinalite_source,
                        Relation.cardinalite_cible,
                        Relation.id_colonne_source,
                        Relation.id_colonne_cible,
                        cs.id_table.label("id_table_source"),
                        cc.id_table.label("id_table_cible"),
                    )
                    .join(cs, cs.id_element == Relation.id_colonne_source)
                    .join(cc, cc.id_element == Relation.id_colonne_cible)
                    .join(es, es.id_element == cs.id_element)
                    .join(ec, ec.id_element == cc.id_element)
                    .join(ets, ets.id_element == cs.id_table)
                    .join(etc_, etc_.id_element == cc.id_table)
                    .where(
                        Relation.id_relation == id_relation,
                        es.id_projet == id_projet,
                        ec.id_projet == id_projet,
                        es.date_suppression.is_(None),
                        ec.date_suppression.is_(None),
                        ets.date_suppression.is_(None),
                        etc_.date_suppression.is_(None),
                    ),
                )
            )
            .mappings()
            .first()
        )
        return None if ligne is None else dict(ligne)

    async def modifier(self, ligne: dict[str, Any]) -> None:
        """Remplace la relation `ligne["id"]` ; `ligne` a la même forme que pour `ajouter`. L'UPDATE part tout de suite.

        Les colonnes sont écrites aussi : une relation importée dans l'autre sens est remise dans celui du serveur.
        """
        await self._db.execute(
            update(Relation)
            .where(Relation.id_relation == ligne["id"])
            .values(
                nom=ligne["nom"],
                cardinalite_source=ligne["cardinalite_source"],
                cardinalite_cible=ligne["cardinalite_cible"],
                id_colonne_source=ligne["id_colonne_source"],
                id_colonne_cible=ligne["id_colonne_cible"],
            ),
        )

    async def supprimer(self, id_relation: str) -> None:
        """Retire la ligne de la relation (elle n'a pas de date de suppression). L'ordre part tout de suite."""
        await self._db.execute(delete(Relation).where(Relation.id_relation == id_relation))
