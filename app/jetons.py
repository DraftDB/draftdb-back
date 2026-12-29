"""Jetons de connexion : JWT d'accès signé et refresh token opaque (dossier de conception, CU 0.1 et CU 0.2).

- JWT d'accès : signé HS256 avec le secret du serveur (JWT_SECRET), de courte durée, jamais stocké. Il contient `sub`
  (identifiant de l'utilisateur), `sid` (identifiant de sa connexion) et `exp`. Il ne porte pas les rôles : les droits
  sur un projet sont relus en base à chaque action (EX-08).
- Refresh token : 256 bits aléatoires, remis une seule fois au client. La base n'en garde que l'empreinte SHA-256,
  déterministe, pour retrouver la connexion par l'index unique `uq_session_jeton`. Argon2 serait inutile ici.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import jwt

from app.config import Settings

ALGORITHME_JWT = "HS256"


@dataclass(frozen=True)
class Identite:
    """Ce que prouve un JWT d'accès : l'utilisateur (`sub`) et sa connexion (`sid`)."""

    id_utilisateur: UUID
    id_session: UUID


def nouveau_refresh_token() -> str:
    """Chaîne aléatoire de 256 bits (module `secrets`), encodée en texte sûr pour une URL."""
    return secrets.token_urlsafe(32)


def empreinte_refresh_token(refresh_token: str) -> str:
    """Empreinte SHA-256 (64 caractères hexadécimaux) : c'est la seule trace du refresh token en base."""
    return hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()


def signer_jwt(
    reglages: Settings,
    id_utilisateur: UUID,
    id_session: UUID,
    emis_le: datetime,
    expire_le: datetime,
) -> str:
    """JWT d'accès signé HS256 avec JWT_SECRET."""
    revendications = {
        "sub": str(id_utilisateur),
        "sid": str(id_session),
        "iat": int(emis_le.timestamp()),
        "exp": int(expire_le.timestamp()),
    }
    return jwt.encode(revendications, reglages.jwt_secret.get_secret_value(), algorithm=ALGORITHME_JWT)


def lire_jwt(reglages: Settings, jeton: str) -> Identite | None:
    """Identité portée par un JWT d'accès, ou None s'il est mal signé, expiré ou incomplet. Ne lit pas la base."""
    try:
        revendications = jwt.decode(
            jeton,
            reglages.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHME_JWT],  # liste fermée : un jeton « none » est refusé
            options={"require": ["exp", "sub", "sid"]},
        )
        return Identite(id_utilisateur=UUID(revendications["sub"]), id_session=UUID(revendications["sid"]))
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):  # les trois dernières : identifiant mal formé
        return None
