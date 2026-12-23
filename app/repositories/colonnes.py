"""Dépôt des colonnes d'une table (tables `element_schema` et `colonne`), pour la modification d'une table (CU 2.2)."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import InstrumentedAttribute

from app.modeles import Colonne, ElementSchema
from app.repositories.base import Repository

# Propriété de ModifierColonne -> attribut du modèle Colonne. Liste fermée : jamais de nom venu de la requête.
_COLONNES_MODIFIABLES: dict[str, InstrumentedAttribute] = {
    "type": Colonne.type_donnee,
    "character_maximum_length": Colonne.taille,
    "precision": Colonne.precision_num,
    "scale": Colonne.echelle,
    "nullable": Colonne.nullable,
    "unique": Colonne.est_unique,
    "increment": Colonne.auto_increment,
    "default": Colonne.valeur_defaut,
    "collation": Colonne.interclassement,
    "comments": Colonne.commentaire,
}
PROPRIETES_MODIFIABLES = frozenset(_COLONNES_MODIFIABLES)


class ColonneRepository(Repository):
    async def colonne_active(self, id_table: str, id_colonne: str) -> dict[str, Any] | None:
        """La colonne (toutes ses valeurs) si elle est active dans cette table, sinon None (inconnue, supprimée…).

        Renvoie une ligne et non un objet Colonne de la session : une mise à jour de la colonne ne la modifie pas,
        elle garde donc l'état avant le changement (utile à l'alerte RG-13).
        """
        ligne = (
            (
                await self._db.execute(
                    select(*Colonne.__table__.columns)
                    .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
                    .where(
                        Colonne.id_element == id_colonne,
                        Colonne.id_table == id_table,
                        ElementSchema.date_suppression.is_(None),
                    ),
                )
            )
            .mappings()
            .first()
        )
        return None if ligne is None else dict(ligne)

    async def nom_colonne_pris(self, id_table: str, id_colonne: str, nom: str) -> bool:
        """RG-10 : une autre colonne active de la table porte-t-elle ce nom (casse ignorée) ?"""
        prise = (
            await self._db.execute(
                select(Colonne.id_element)
                .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
                .where(
                    Colonne.id_table == id_table,
                    ElementSchema.date_suppression.is_(None),
                    Colonne.id_element != id_colonne,
                    func.lower(Colonne.nom) == func.lower(nom),
                ),
            )
        ).first()
        return prise is not None

    async def element_existe(self, id_element: str) -> bool:
        """Cet identifiant ChartDB est-il déjà utilisé (élément actif ou supprimé, de n'importe quel projet) ? (P3)"""
        return (
            await self._db.execute(select(ElementSchema.id_element).where(ElementSchema.id_element == id_element))
        ).first() is not None

    async def prochain_rang(self, id_table: str) -> int:
        """Rang de la prochaine colonne de la table : le plus grand rang existant + 1 (1 si aucune colonne)."""
        return (
            await self._db.execute(
                select(func.coalesce(func.max(Colonne.rang), 0) + 1).where(Colonne.id_table == id_table),
            )
        ).scalar_one()  # COALESCE : toujours une ligne et une valeur

    async def ajouter(self, id_projet: UUID, ligne: dict[str, Any]) -> None:
        """Insère l'élément et la colonne. `ligne` vient de `services.importer.ligne_colonne` (clé « id » en tête)."""
        valeurs = dict(ligne)
        id_colonne = valeurs.pop("id")
        # insert() exécuté par execute() : chaque INSERT part tout de suite, dans le try de l'appelant.
        await self._db.execute(
            insert(ElementSchema).values(id_element=id_colonne, nature="COLONNE", id_projet=id_projet),
        )
        await self._db.execute(insert(Colonne).values(id_element=id_colonne, **valeurs))

    async def renommer(self, id_colonne: str, nom: str) -> None:
        await self._db.execute(update(Colonne).where(Colonne.id_element == id_colonne).values(nom=nom))

    async def modifier(self, id_colonne: str, valeurs: dict[str, Any]) -> None:
        """Change les propriétés données de la colonne. Les clés sont celles de `PROPRIETES_MODIFIABLES`."""
        attributs = {_COLONNES_MODIFIABLES[propriete]: valeur for propriete, valeur in valeurs.items()}
        await self._db.execute(update(Colonne).where(Colonne.id_element == id_colonne).values(attributs))

    async def supprimer_logiquement(self, id_colonne: str) -> None:
        """RG-15, P4 : la colonne seule ; ses relations et ses index disparaissent du schéma courant avec elle."""
        await self._db.execute(
            update(ElementSchema).where(ElementSchema.id_element == id_colonne).values(date_suppression=func.now()),
        )

    async def definir_cle_primaire(self, id_table: str, ids_colonnes: list[str]) -> None:
        """Les colonnes données forment la clé primaire de la table ; les autres colonnes actives ne le sont plus.

        UPDATE colonne … FROM element_schema : seules les colonnes actives de la table sont touchées. Une liste vide
        donne faux partout (la table n'a plus de clé primaire).
        """
        await self._db.execute(
            update(Colonne)
            .where(
                ElementSchema.id_element == Colonne.id_element,
                ElementSchema.date_suppression.is_(None),
                Colonne.id_table == id_table,
            )
            .values(cle_primaire=Colonne.id_element.in_(ids_colonnes)),
        )
