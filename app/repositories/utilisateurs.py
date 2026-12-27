"""Dépôt des utilisateurs (table `utilisateur`)."""

from typing import Any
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

    async def login_pris(self, login: str) -> bool:
        """Un compte porte-t-il déjà ce login ? (RG-01 : recherche exacte, la casse compte)"""
        return (await self._db.execute(select(Utilisateur.login).where(Utilisateur.login == login))).first() is not None

    async def creer(self, login: str, empreinte_mdp: str) -> dict[str, Any]:
        """Écrit le compte (INSERT envoyé tout de suite) et renvoie son identifiant et son login.

        Le compteur d'échecs démarre à 0 et le compte n'est pas bloqué : ce sont les défauts de la table (RG-03).
        L'unicité du login est garantie par `uq_utilisateur_login` : un doublon remonte en `ContrainteViolee`.
        """
        utilisateur = Utilisateur(login=login, empreinte_mdp=empreinte_mdp)
        self._db.add(utilisateur)
        await self._db.flush()  # INSERT … RETURNING : la base fournit id_utilisateur et les défauts
        return {"id_utilisateur": utilisateur.id_utilisateur, "login": utilisateur.login}
