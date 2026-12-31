"""Dépôt des versions du schéma (table `version`) et de leur décision (table `decision`)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, Select, func, insert, select, update
from sqlalchemy.orm import InstrumentedAttribute, aliased

from app.modeles import Decision, Utilisateur, Version
from app.repositories.base import Repository

_Soumetteur = aliased(Utilisateur)
_Relecteur = aliased(Utilisateur)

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
    Version.date_soumission,
    Version.id_soumetteur,
    _Soumetteur.login.label("soumetteur"),
)
_COLONNES_DECISION = (
    Decision.verdict,
    Decision.motif,
    Decision.date_decision,
    Decision.id_relecteur,
    _Relecteur.login.label("relecteur"),
)


def _selection(*en_plus: InstrumentedAttribute) -> Select:
    """Versions avec le login de leur soumetteur et leur décision, s'il y en a (une seule par version, RG-20)."""
    return (
        select(*_COLONNES_RESUME, *_COLONNES_DECISION, *en_plus)
        .outerjoin(_Soumetteur, _Soumetteur.id_utilisateur == Version.id_soumetteur)
        .outerjoin(Decision, Decision.id_version == Version.id_version)
        .outerjoin(_Relecteur, _Relecteur.id_utilisateur == Decision.id_relecteur)
    )


def _version(ligne: RowMapping) -> dict[str, Any]:
    """Regroupe les colonnes de la décision sous la clé `decision`, nulle si la version n'est pas décidée."""
    version = dict(ligne)
    decision = {colonne.key: version.pop(colonne.key) for colonne in _COLONNES_DECISION}
    return {**version, "decision": None if decision["verdict"] is None else decision}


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
                    _selection()
                    .where(Version.id_projet == id_projet)
                    .order_by(Version.numero_sequence.desc(), Version.date_creation.desc()),
                )
            )
            .mappings()
            .all()
        )
        return [_version(ligne) for ligne in lignes]

    async def lire_date(self, id_projet: UUID, id_version: UUID) -> datetime | None:
        """Date de création de la version, sans charger son instantané ; None si elle n'est pas dans ce projet."""
        return await self._db.scalar(
            select(Version.date_creation).where(Version.id_version == id_version, Version.id_projet == id_projet),
        )

    async def lire(
        self,
        id_projet: UUID,
        id_version: UUID,
        *,
        avec_instantane: bool = True,
    ) -> dict[str, Any] | None:
        """Version cherchée par identifiant ET projet ; None si elle n'existe pas dans ce projet.

        Sans son instantané (environ 1 Mo) quand l'appelant n'en a pas besoin.
        """
        selection = _selection(Version.instantane) if avec_instantane else _selection()
        ligne = (
            (
                await self._db.execute(
                    selection.where(Version.id_version == id_version, Version.id_projet == id_projet),
                )
            )
            .mappings()
            .first()
        )
        return None if ligne is None else _version(ligne)

    async def soumettre(self, id_version: UUID, id_soumetteur: UUID) -> None:
        """Passe la version en attente et note qui l'a soumise et quand (RG-19). L'appelant a vérifié le statut."""
        await self._db.execute(
            update(Version)
            .where(Version.id_version == id_version)
            .values(statut="EN_ATTENTE", date_soumission=func.now(), id_soumetteur=id_soumetteur),
        )

    async def decider(self, id_version: UUID, id_relecteur: UUID, verdict: str, motif: str | None) -> None:
        """Inscrit la décision et donne son verdict pour statut à la version (RG-20). L'appelant a vérifié le statut.

        La base refuse une seconde décision sur la même version (uq_decision_version).
        """
        await self._db.execute(
            insert(Decision).values(id_version=id_version, id_relecteur=id_relecteur, verdict=verdict, motif=motif),
        )
        await self._db.execute(update(Version).where(Version.id_version == id_version).values(statut=verdict))
