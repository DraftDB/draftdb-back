"""Dépôt des prises de main (table `prise_de_main`)."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update

from app.modeles import PriseDeMain, Utilisateur
from app.repositories.base import Repository


class PriseDeMainRepository(Repository):
    async def lire_detenteur(self, id_projet: UUID) -> dict[str, Any] | None:
        """Identifiant et login de la personne qui a la main, ou None si elle est libre."""
        requete = (
            select(Utilisateur.id_utilisateur, Utilisateur.login)
            .join(PriseDeMain, PriseDeMain.id_demandeur == Utilisateur.id_utilisateur)
            .where(PriseDeMain.id_projet == id_projet, PriseDeMain.statut == "EN_COURS")
        )
        ligne = (await self._db.execute(requete)).mappings().first()
        return None if ligne is None else dict(ligne)

    async def lister_demandes(self, id_projet: UUID) -> list[dict[str, Any]]:
        """Demandes en attente d'une réponse, de la plus ancienne à la plus récente."""
        requete = (
            select(PriseDeMain.id_prise, PriseDeMain.date_demande, Utilisateur.id_utilisateur, Utilisateur.login)
            .join(Utilisateur, PriseDeMain.id_demandeur == Utilisateur.id_utilisateur)
            .where(PriseDeMain.id_projet == id_projet, PriseDeMain.statut == "DEMANDEE")
            .order_by(PriseDeMain.date_demande, PriseDeMain.id_prise)
        )
        return [dict(ligne) for ligne in (await self._db.execute(requete)).mappings()]

    async def lister_actives(self) -> list[tuple[UUID, UUID]]:
        """(projet, personne) de chaque main tenue ou demandée, tous projets confondus (démarrage du serveur)."""
        requete = (
            select(PriseDeMain.id_projet, PriseDeMain.id_demandeur)
            .where(PriseDeMain.statut.in_(("EN_COURS", "DEMANDEE")))
            .distinct()
        )
        return [(ligne.id_projet, ligne.id_demandeur) for ligne in await self._db.execute(requete)]

    async def demander(self, id_projet: UUID, id_demandeur: UUID) -> UUID:
        """Inscrit une demande (INSERT envoyé tout de suite) et renvoie son identifiant."""
        prise = PriseDeMain(id_projet=id_projet, id_demandeur=id_demandeur)
        self._db.add(prise)
        await self._db.flush()  # INSERT … RETURNING : statut et dates sont des défauts de la table
        return prise.id_prise

    async def lire_demande(self, id_projet: UUID, id_prise: UUID) -> dict[str, Any] | None:
        requete = select(PriseDeMain.id_demandeur, PriseDeMain.statut).where(
            PriseDeMain.id_projet == id_projet,
            PriseDeMain.id_prise == id_prise,
        )
        ligne = (await self._db.execute(requete)).mappings().first()
        return None if ligne is None else dict(ligne)

    async def accepter(self, id_prise: UUID, id_arbitre: UUID) -> None:
        """La prise commence. Celle qui était en cours doit déjà être terminée (index partiel de la base, RG-28)."""
        await self._db.execute(
            update(PriseDeMain)
            .where(PriseDeMain.id_prise == id_prise)
            .values(statut="EN_COURS", id_arbitre=id_arbitre, date_reponse=func.now(), date_debut=func.now()),
        )

    async def refuser(self, id_prise: UUID, id_arbitre: UUID) -> None:
        await self._db.execute(
            update(PriseDeMain)
            .where(PriseDeMain.id_prise == id_prise)
            .values(statut="REFUSEE", id_arbitre=id_arbitre, date_reponse=func.now()),
        )

    async def terminer(self, id_projet: UUID, id_demandeur: UUID, motif: str) -> bool:
        """Termine la prise de main en cours de cette personne dans le projet, avec son motif (RG-28).

        Renvoie faux si elle n'avait pas la main. La ligne est gardée (P4).
        """
        terminees = await self._db.execute(
            update(PriseDeMain)
            .where(
                PriseDeMain.id_projet == id_projet,
                PriseDeMain.id_demandeur == id_demandeur,
                PriseDeMain.statut == "EN_COURS",
            )
            .values(statut="TERMINEE", date_fin=func.now(), motif_fin=motif)
            .returning(PriseDeMain.id_prise),
        )
        return terminees.first() is not None

    async def annuler_demande(self, id_projet: UUID, id_demandeur: UUID) -> bool:
        """Annule la demande de main en attente de cette personne dans le projet ; faux s'il n'y en a pas."""
        annulees = await self._db.execute(
            update(PriseDeMain)
            .where(
                PriseDeMain.id_projet == id_projet,
                PriseDeMain.id_demandeur == id_demandeur,
                PriseDeMain.statut == "DEMANDEE",
            )
            .values(statut="ANNULEE")
            .returning(PriseDeMain.id_prise),
        )
        return annulees.first() is not None
