"""Identification de l'utilisateur courant.

Sprint 1 : pas d'authentification. L'identifiant de l'utilisateur est lu dans l'en-tête
X-User-Id (UUID d'un utilisateur existant). Quand le login (CU 0.2) sera développé,
seul le corps de get_current_user changera : les routes qui en dépendent n'auront
pas à être modifiées.
"""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException

from app.repositories import Depots, DepotsRequete


async def get_current_user(
    depots: DepotsRequete,
    x_user_id: str | None = Header(default=None, description="Provisoire : UUID de l'utilisateur"),
) -> UUID:
    return await identifier(depots, x_user_id)


async def identifier(depots: Depots, x_user_id: str | None) -> UUID:
    """Vérification commune aux routes et au canal temps réel : identifiant d'un utilisateur existant, sinon 401."""
    if x_user_id is None:
        raise HTTPException(status_code=401, detail="Utilisateur non identifié (en-tête X-User-Id manquant).")
    try:
        id_utilisateur = UUID(x_user_id)
    except ValueError as err:
        raise HTTPException(status_code=401, detail="Identifiant utilisateur invalide.") from err

    if not await depots.utilisateurs.existe(id_utilisateur):
        raise HTTPException(status_code=401, detail="Utilisateur inconnu.")
    return id_utilisateur


CurrentUser = Annotated[UUID, Depends(get_current_user)]
