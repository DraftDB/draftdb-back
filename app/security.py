"""Identification de l'utilisateur courant par son JWT d'accès (CU 0.2, EX-08).

Le JWT est vérifié sans lire la base : signature, date et contenu. Il dit QUI appelle ; les droits sur un projet sont
relus en base à chaque requête (`app/services/acces.py`).
"""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.jetons import Identite, lire_jwt

# auto_error=False : c'est nous qui répondons, avec le même 401 dans tous les cas.
_BEARER = HTTPBearer(auto_error=False, description="JWT d'accès renvoyé par /api/auth/connexion")


def identifier(reglages: Settings, jeton: str | None) -> Identite:
    """Identité d'un JWT d'accès, sinon 401. Commune aux routes et au futur canal temps réel (§ 5.3.3)."""
    identite = None if jeton is None else lire_jwt(reglages, jeton)
    if identite is None:
        raise HTTPException(
            status_code=401,
            detail="Utilisateur non identifié : jeton d'accès absent, invalide ou expiré.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return identite


# Les deux dépendances sont `async` sans rien attendre : sinon FastAPI les lancerait dans un fil d'exécution à part.
async def get_identite(  # ruff: ignore[unused-async]
    reglages: Annotated[Settings, Depends(get_settings)],
    autorisation: Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER)],
) -> Identite:
    return identifier(reglages, None if autorisation is None else autorisation.credentials)


IdentiteCourante = Annotated[Identite, Depends(get_identite)]


async def get_current_user(identite: IdentiteCourante) -> UUID:  # ruff: ignore[unused-async]
    return identite.id_utilisateur


CurrentUser = Annotated[UUID, Depends(get_current_user)]
