"""Dépôt des connexions (table `session`) : une ligne par appareil connecté."""

# pylint: disable=too-few-public-methods

from datetime import datetime
from uuid import UUID

from app.modeles import SessionUtilisateur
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
