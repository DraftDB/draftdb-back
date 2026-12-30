"""Accès des routes aux séances temps réel."""

from typing import Annotated
from uuid import UUID

from fastapi import BackgroundTasks, Depends
from starlette.requests import HTTPConnection

from app.repositories import DepotsRequete
from app.services.gardien_main import GardienMain
from app.services.temps_reel import GestionnaireSeances


def get_seances(connexion: HTTPConnection) -> GestionnaireSeances:
    """Le gestionnaire de l'application (`create_app`), pour une requête HTTP comme pour un WebSocket."""
    return connexion.app.state.seances


SeancesRequete = Annotated[GestionnaireSeances, Depends(get_seances)]


def get_gardien(connexion: HTTPConnection) -> GardienMain:
    """Le gardien de la main de l'application (`create_app`)."""
    return connexion.app.state.gardien


GardienRequete = Annotated[GardienMain, Depends(get_gardien)]


async def diffuser_operations(  # ruff: ignore[unused-async] : `add_task` doit rester dans la boucle d'événements
    id_projet: UUID,
    depots: DepotsRequete,
    seances: SeancesRequete,
    taches: BackgroundTasks,
) -> None:
    """Programme la diffusion des opérations de la requête. À mettre sur toute route qui modifie le schéma.

    La liste est vide à ce stade et remplie par la route : la tâche la lit après la validation de la transaction.
    Si la route refuse ou si la validation échoue, la tâche ne part pas.
    """
    taches.add_task(seances.diffuser, id_projet, depots.historique.operations)


DIFFUSION = [Depends(diffuser_operations)]
