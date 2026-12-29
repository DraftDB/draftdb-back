"""Dépôt des utilisateurs (table `utilisateur`)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.sql.elements import ColumnElement

from app.modeles import Utilisateur
from app.repositories.base import Repository


class UtilisateurRepository(Repository):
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

    async def lire_pour_connexion(self, login: str) -> dict[str, Any] | None:
        """Compte de ce login, verrouillé jusqu'à la fin de la transaction, ou None s'il n'existe pas."""
        return await self._lire_verrouille(Utilisateur.login == login)

    async def lire_verrouille(self, id_utilisateur: UUID) -> dict[str, Any] | None:
        """Compte de cet identifiant, verrouillé jusqu'à la fin de la transaction, ou None s'il n'existe pas."""
        return await self._lire_verrouille(Utilisateur.id_utilisateur == id_utilisateur)

    async def _lire_verrouille(self, condition: ColumnElement[bool]) -> dict[str, Any] | None:
        """FOR UPDATE : des essais simultanés sont traités l'un après l'autre et ne dépassent pas le seuil (RG-03)."""
        requete = (
            select(
                Utilisateur.id_utilisateur,
                Utilisateur.login,
                Utilisateur.empreinte_mdp,
                Utilisateur.nb_echecs_connexion,
                Utilisateur.bloque_jusqu_au,
            )
            .where(condition)
            .with_for_update()
        )
        ligne = (await self._db.execute(requete)).mappings().first()
        return None if ligne is None else dict(ligne)

    async def enregistrer_essais(self, id_utilisateur: UUID, nb_echecs: int, bloque_jusqu_au: datetime | None) -> None:
        """Fixe le compteur d'échecs successifs et la fin du blocage (RG-03)."""
        await self._db.execute(
            update(Utilisateur)
            .where(Utilisateur.id_utilisateur == id_utilisateur)
            .values(nb_echecs_connexion=nb_echecs, bloque_jusqu_au=bloque_jusqu_au),
        )

    async def changer_empreinte(self, id_utilisateur: UUID, empreinte_mdp: str) -> None:
        """Remplace l'empreinte du mot de passe (CU 0.3)."""
        await self._db.execute(
            update(Utilisateur).where(Utilisateur.id_utilisateur == id_utilisateur).values(empreinte_mdp=empreinte_mdp),
        )

    async def id_par_login(self, login: str) -> UUID | None:
        """Identifiant du compte qui porte exactement ce login (casse et espaces compris), ou None."""
        return await self._db.scalar(select(Utilisateur.id_utilisateur).where(Utilisateur.login == login))
