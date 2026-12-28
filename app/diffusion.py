"""Accès des routes aux séances temps réel."""

from typing import Annotated

from fastapi import Depends
from starlette.requests import HTTPConnection

from app.services.temps_reel import GestionnaireSeances


def get_seances(connexion: HTTPConnection) -> GestionnaireSeances:
    """Le gestionnaire de l'application (`create_app`), pour une requête HTTP comme pour un WebSocket."""
    return connexion.app.state.seances


SeancesRequete = Annotated[GestionnaireSeances, Depends(get_seances)]
