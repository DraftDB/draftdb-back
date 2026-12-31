"""Dépôt des versions du schéma (table `version`)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from app.modeles import Version
from app.repositories.base import Repository

# Colonnes de la liste : jamais l'instantané, environ 1 Mo par version (§ 4.10.10). La consultation lit en plus
# l'instantané. Les noms des attributs sont ceux des champs de VersionResume.
_COLONNES_RESUME = (
    Version.id_version,
    Version.id_projet,
    Version.nature,
    Version.numero,
    Version.nom,
    Version.description,
    Version.statut,
    Version.numero_sequence,
    Version.date_creation,
    Version.id_auteur,
)


class VersionRepository(Repository):
    async def nom_pris(self, id_projet: UUID, nom: str) -> bool:
        """RG-18 : une version du projet porte-t-elle déjà ce nom ?"""
        prise = await self._db.scalar(
            select(Version.id_version).where(Version.id_projet == id_projet, Version.nom == nom).limit(1),
        )
        return prise is not None

    async def dernier_numero_nomme(self, id_projet: UUID) -> int | None:
        """Plus grand numéro des versions nommées du projet, ou None s'il n'y en a aucune (RG-18)."""
        return await self._db.scalar(
            select(func.max(Version.numero)).where(Version.id_projet == id_projet, Version.nature == "NOMMEE"),
        )

    async def creer_nommee(  # ruff: ignore[too-many-arguments]  # pylint: disable=too-many-arguments
        self,
        *,
        id_projet: UUID,
        id_auteur: UUID,
        numero: int,
        nom: str,
        description: str,
        numero_sequence: int,
        instantane: dict,
    ) -> tuple[UUID, datetime]:
        """Écrit une version nommée au statut brouillon et renvoie (id_version, date_creation) fixés par la base.

        L'INSERT part tout de suite (flush) : un refus de la base remonte chez l'appelant, dans son try.
        """
        version = Version(
            nature="NOMMEE",
            numero=numero,
            nom=nom,
            description=description,
            statut="BROUILLON",
            numero_sequence=numero_sequence,
            instantane=instantane,
            id_projet=id_projet,
            id_auteur=id_auteur,
        )
        self._db.add(version)
        await self._db.flush()  # INSERT … RETURNING : la base fournit id_version et date_creation
        return version.id_version, version.date_creation

    async def creer_automatique(
        self,
        *,
        id_projet: UUID,
        id_auteur: UUID,
        numero_sequence: int,
        instantane: dict,
    ) -> UUID:
        """Écrit une version automatique : ni numéro, ni nom, ni statut (RG-18, RG-22)."""
        version = Version(
            nature="AUTOMATIQUE",
            numero_sequence=numero_sequence,
            instantane=instantane,
            id_projet=id_projet,
            id_auteur=id_auteur,
        )
        self._db.add(version)
        await self._db.flush()
        return version.id_version

    async def automatique_a_l_etat(self, id_projet: UUID, numero_sequence: int) -> UUID | None:
        """Version automatique qui fige déjà cet état du schéma (même numéro de séquence), s'il y en a une."""
        return await self._db.scalar(
            select(Version.id_version)
            .where(
                Version.id_projet == id_projet,
                Version.nature == "AUTOMATIQUE",
                Version.numero_sequence == numero_sequence,
            )
            .limit(1),
        )

    async def lister(self, id_projet: UUID) -> list[dict[str, Any]]:
        """Versions du projet, de la plus récente à la plus ancienne, sans leur instantané (§ 4.10.10)."""
        lignes = (
            (
                await self._db.execute(
                    select(*_COLONNES_RESUME)
                    .where(Version.id_projet == id_projet)
                    .order_by(Version.numero_sequence.desc(), Version.date_creation.desc()),
                )
            )
            .mappings()
            .all()
        )
        return [dict(ligne) for ligne in lignes]

    async def lire(self, id_projet: UUID, id_version: UUID) -> dict[str, Any] | None:
        """Version et son instantané, cherchés par identifiant ET projet ; None si elle n'existe pas dans ce projet."""
        ligne = (
            (
                await self._db.execute(
                    select(*_COLONNES_RESUME, Version.instantane).where(
                        Version.id_version == id_version,
                        Version.id_projet == id_projet,
                    ),
                )
            )
            .mappings()
            .first()
        )
        return None if ligne is None else dict(ligne)
