"""Dépôt des utilisateurs (table `utilisateur`)."""

# pylint: disable=too-few-public-methods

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
