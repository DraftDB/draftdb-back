"""DTO des comptes : création de compte (CU 0.1)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.mots_de_passe import LONGUEUR_MAX_MOT_DE_PASSE, LONGUEUR_MIN_MOT_DE_PASSE

Login = Annotated[str, StringConstraints(min_length=1, max_length=50)]  # RG-01 : VARCHAR(50) de la base
MotDePasse = Annotated[
    str,
    StringConstraints(min_length=LONGUEUR_MIN_MOT_DE_PASSE, max_length=LONGUEUR_MAX_MOT_DE_PASSE),  # RG-02
]


class Inscription(BaseModel):
    """Corps de POST /api/auth/inscription (CU 0.1).

    La confirmation du mot de passe n'est pas envoyée : l'éditeur compare les deux saisies avant l'envoi.
    """

    login: Login
    mot_de_passe: MotDePasse


class UtilisateurCree(BaseModel):
    id_utilisateur: UUID
    login: str


class CompteCree(BaseModel):
    utilisateur: UtilisateurCree
    jeton_acces: str  # JWT d'accès, de courte durée
    jeton_acces_expire_le: datetime
    refresh_token: str  # remis une seule fois : le serveur n'en garde que l'empreinte
    refresh_token_expire_le: datetime
