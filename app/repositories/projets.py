"""Dépôt des projets et de leurs participants (tables `projet` et `participation`)."""

from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update

from app.modeles import Participation, Projet
from app.repositories.base import Repository

# Toutes les colonnes de `projet` (l'ancien « SELECT * »), lues comme des valeurs et non comme un objet Projet :
# la ligne n'entre pas dans la session, et un second chargement relit toujours la base.
_COLONNES_PROJET = (
    Projet.id_projet,
    Projet.nom,
    Projet.description,
    Projet.date_creation,
    Projet.type_base,
    Projet.annexes,
    Projet.numero_sequence,
    Projet.id_responsable,
)


class ProjetRepository(Repository):
    async def lire(self, id_projet: UUID, *, verrouiller: bool = False) -> dict[str, Any] | None:
        """Ligne du projet, ou None s'il n'existe pas. verrouiller=True sérialise les écritures du projet (RG-16)."""
        requete = select(*_COLONNES_PROJET).where(Projet.id_projet == id_projet)
        if verrouiller:
            requete = requete.with_for_update()  # FOR UPDATE : sérialise les écritures (RG-16)
        ligne = (await self._db.execute(requete)).mappings().first()
        return None if ligne is None else dict(ligne)

    async def lister_pour(self, id_utilisateur: UUID) -> list[dict[str, Any]]:
        """Projets dont l'utilisateur est responsable ou participant (RG-05), du plus récent au plus ancien."""
        requete = (
            select(
                Projet.id_projet,
                Projet.nom,
                Projet.description,
                Projet.type_base,
                Projet.date_creation,
                (Projet.id_responsable == id_utilisateur).label("est_responsable"),
                func.coalesce(Participation.est_concepteur, False).label("est_concepteur"),
                func.coalesce(Participation.est_relecteur, False).label("est_relecteur"),
            )
            .outerjoin(
                Participation,
                and_(Participation.id_projet == Projet.id_projet, Participation.id_utilisateur == id_utilisateur),
            )
            .where(or_(Projet.id_responsable == id_utilisateur, Participation.id_utilisateur.is_not(None)))
            .order_by(Projet.date_creation.desc(), Projet.id_projet)
        )
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def nom_pris(self, nom: str) -> bool:
        """Un projet porte-t-il déjà ce nom ?"""
        return (await self._db.execute(select(Projet.nom).where(Projet.nom == nom))).first() is not None

    async def creer(self, nom: str, description: str | None, id_responsable: UUID) -> dict[str, Any]:
        """Écrit le projet (INSERT envoyé tout de suite) et renvoie ce que la base a fixé : identifiant et défauts.

        Le projet est « generic » avec un numéro de séquence à 0 : ce sont les défauts de la table (RG-11, P5).
        """
        projet = Projet(nom=nom, description=description, id_responsable=id_responsable)
        self._db.add(projet)
        await self._db.flush()  # INSERT … RETURNING : la base fournit id_projet, type_base et numero_sequence (défauts)
        return {
            "id_projet": projet.id_projet,
            "nom": projet.nom,
            "description": projet.description,
            "type_base": projet.type_base,
            "numero_sequence": projet.numero_sequence,
        }

    async def ajouter_participation(
        self,
        id_utilisateur: UUID,
        id_projet: UUID,
        *,
        est_concepteur: bool,
        est_relecteur: bool,
    ) -> None:
        """Inscrit l'utilisateur comme participant du projet, avec ses rôles (INSERT envoyé tout de suite)."""
        self._db.add(
            Participation(
                id_utilisateur=id_utilisateur,
                id_projet=id_projet,
                est_concepteur=est_concepteur,
                est_relecteur=est_relecteur,
            ),
        )
        await self._db.flush()

    async def est_participant(self, id_utilisateur: UUID, id_projet: UUID) -> bool:
        """L'utilisateur figure-t-il dans les participants du projet ?"""
        participe = (
            await self._db.execute(
                select(Participation.id_utilisateur).where(
                    Participation.id_utilisateur == id_utilisateur,
                    Participation.id_projet == id_projet,
                ),
            )
        ).first()
        return participe is not None

    async def est_concepteur(self, id_utilisateur: UUID, id_projet: UUID) -> bool:
        """L'utilisateur a-t-il le rôle de concepteur ? Faux s'il ne participe pas au projet."""
        return bool(
            await self._db.scalar(
                select(Participation.est_concepteur).where(
                    Participation.id_utilisateur == id_utilisateur,
                    Participation.id_projet == id_projet,
                ),
            ),
        )

    async def remplacer_apres_import(
        self,
        id_projet: UUID,
        *,
        annexes: dict,
        type_base: str,
        numero_sequence: int,
    ) -> None:
        """Enregistre ce que l'import a changé dans le projet : annexes ChartDB, dialecte et numéro de séquence."""
        await self._db.execute(
            update(Projet)
            .where(Projet.id_projet == id_projet)
            .values(annexes=annexes, type_base=type_base, numero_sequence=numero_sequence),
        )
