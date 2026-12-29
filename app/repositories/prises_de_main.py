"""Dépôt des prises de main (table `prise_de_main`)."""

from uuid import UUID

from sqlalchemy import func, update

from app.modeles import PriseDeMain
from app.repositories.base import Repository


class PriseDeMainRepository(Repository):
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

    async def annuler_demande(self, id_projet: UUID, id_demandeur: UUID) -> None:
        """Annule la demande de main en attente de cette personne dans le projet, s'il y en a une."""
        await self._db.execute(
            update(PriseDeMain)
            .where(
                PriseDeMain.id_projet == id_projet,
                PriseDeMain.id_demandeur == id_demandeur,
                PriseDeMain.statut == "DEMANDEE",
            )
            .values(statut="ANNULEE"),
        )
