"""Dépôt des connexions (table `session`) : une ligne par appareil connecté."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update

from app.modeles import SessionUtilisateur, Utilisateur
from app.repositories.base import Repository


class SessionRepository(Repository):
    async def ouvrir(
        self,
        id_utilisateur: UUID,
        empreinte_jeton: str,
        date_expiration: datetime,
    ) -> UUID:
        """Ouvre une connexion : seule l'empreinte du refresh token est écrite, jamais le jeton (P6).

        Renvoie l'identifiant de la connexion (claim `sid` du JWT d'accès). L'INSERT part tout de suite (flush).
        """
        connexion = SessionUtilisateur(
            id_utilisateur=id_utilisateur,
            empreinte_jeton=empreinte_jeton,
            date_expiration=date_expiration,
        )
        self._db.add(connexion)
        await self._db.flush()  # la base fournit id_session, date_ouverture et date_derniere_activite (défauts)
        return connexion.id_session

    async def lire_ouverte(self, empreinte_jeton: str, maintenant: datetime) -> dict[str, Any] | None:
        """Connexion ni fermée ni expirée portant ce jeton, avec son utilisateur, ou None.

        La ligne est verrouillée : deux rafraîchissements du même jeton ne peuvent pas réussir tous les deux.
        """
        requete = (
            select(SessionUtilisateur.id_session, Utilisateur.id_utilisateur, Utilisateur.login)
            .join(Utilisateur, Utilisateur.id_utilisateur == SessionUtilisateur.id_utilisateur)
            .where(
                SessionUtilisateur.empreinte_jeton == empreinte_jeton,
                SessionUtilisateur.date_fermeture.is_(None),
                SessionUtilisateur.date_expiration > maintenant,
            )
            .with_for_update(of=SessionUtilisateur)
        )
        ligne = (await self._db.execute(requete)).mappings().first()
        return None if ligne is None else dict(ligne)

    async def renouveler(
        self,
        id_session: UUID,
        empreinte_jeton: str,
        maintenant: datetime,
        date_expiration: datetime,
    ) -> None:
        """Rotation : remplace l'empreinte du refresh token et repousse l'expiration."""
        await self._db.execute(
            update(SessionUtilisateur)
            .where(SessionUtilisateur.id_session == id_session)
            .values(
                empreinte_jeton=empreinte_jeton,
                date_derniere_activite=maintenant,
                date_expiration=date_expiration,
            ),
        )

    async def fermer(self, id_session: UUID, maintenant: datetime) -> None:
        """Ferme une connexion ; la ligne est conservée (P4)."""
        await self._db.execute(
            update(SessionUtilisateur)
            .where(SessionUtilisateur.id_session == id_session)
            .values(date_fermeture=maintenant),
        )

    async def fermer_les_autres(self, id_utilisateur: UUID, id_session: UUID, maintenant: datetime) -> None:
        """Ferme toutes les connexions ouvertes du compte, sauf celle-ci (RG-03)."""
        await self._db.execute(
            update(SessionUtilisateur)
            .where(
                SessionUtilisateur.id_utilisateur == id_utilisateur,
                SessionUtilisateur.id_session != id_session,
                SessionUtilisateur.date_fermeture.is_(None),
            )
            .values(date_fermeture=maintenant),
        )
