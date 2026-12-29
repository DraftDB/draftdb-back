"""DTO des comptes : création de compte, connexion et changement de mot de passe (CU 0.1 à 0.3)."""

from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints, model_validator

from app.mots_de_passe import LONGUEUR_MAX_MOT_DE_PASSE, LONGUEUR_MIN_MOT_DE_PASSE

Login = Annotated[str, StringConstraints(min_length=1, max_length=50)]  # RG-01 : VARCHAR(50) de la base
NouveauMotDePasse = Annotated[
    str,
    StringConstraints(min_length=LONGUEUR_MIN_MOT_DE_PASSE, max_length=LONGUEUR_MAX_MOT_DE_PASSE),  # RG-02
]
# Mot de passe à vérifier : pas de longueur minimale (il est juste ou faux), mais une borne qui limite le coût d'Argon2.
MotDePasseSaisi = Annotated[str, StringConstraints(min_length=1, max_length=LONGUEUR_MAX_MOT_DE_PASSE)]


class Inscription(BaseModel):
    """Corps de POST /api/auth/inscription (CU 0.1).

    La confirmation du mot de passe n'est pas envoyée : l'éditeur compare les deux saisies avant l'envoi.
    """

    login: Login
    mot_de_passe: NouveauMotDePasse


class Identifiants(BaseModel):
    """Corps de POST /api/auth/connexion (CU 0.2)."""

    login: Login
    mot_de_passe: MotDePasseSaisi


class ChangementMotDePasse(BaseModel):
    """Corps de PUT /api/auth/mot-de-passe (CU 0.3)."""

    mot_de_passe_actuel: MotDePasseSaisi
    nouveau_mot_de_passe: NouveauMotDePasse

    @model_validator(mode="after")
    def nouveau_different(self) -> Self:
        if self.nouveau_mot_de_passe == self.mot_de_passe_actuel:
            raise ValueError("Le nouveau mot de passe doit être différent de l'actuel.")
        return self


class UtilisateurConnecte(BaseModel):
    id_utilisateur: UUID
    login: str


class Connexion(BaseModel):
    """Réponse d'une connexion ouverte ou renouvelée. Le refresh token n'y est pas : il est dans un cookie HttpOnly."""

    utilisateur: UtilisateurConnecte
    jeton_acces: str  # JWT d'accès, de courte durée
    jeton_acces_expire_le: datetime
