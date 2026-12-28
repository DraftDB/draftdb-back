"""Dépôt des utilisateurs (table `utilisateur`)."""

from uuid import UUID

from sqlalchemy import select

from app.modeles import Utilisateur
from app.repositories.base import Repository


class UtilisateurRepository(Repository):
    async def existe(self, id_utilisateur: UUID) -> bool:
        """L'utilisateur existe-t-il ? (identification provisoire par l'en-tête X-User-Id)"""
        trouve = await self._db.scalar(
            select(Utilisateur.id_utilisateur).where(Utilisateur.id_utilisateur == id_utilisateur),
        )
        return trouve is not None

    async def id_par_login(self, login: str) -> UUID | None:
        """Identifiant du compte qui porte exactement ce login (casse et espaces compris), ou None."""
        return await self._db.scalar(select(Utilisateur.id_utilisateur).where(Utilisateur.login == login))
