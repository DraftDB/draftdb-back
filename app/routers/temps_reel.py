import asyncio
from contextlib import suppress
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.diffusion import GardienRequete
from app.repositories import FabriqueDepots, FabriqueDepotsRequete
from app.schemas.temps_reel import Authentification, Connecte
from app.security import identifier
from app.services.gardien_main import GardienMain
from app.services.prise_de_main import lire_etat
from app.services.temps_reel import (
    FERMETURE_NON_IDENTIFIE,
    Connexion,
    RefusCanalError,
    lire_acces,
)

DELAI_AUTH_S = 5

router = APIRouter(tags=["Temps réel"])


async def _recevoir_authentification(socket: WebSocket) -> str:
    """JWT d'accès porté par le premier message ; refuse (4401) s'il tarde ou s'il est mal formé."""
    try:
        async with asyncio.timeout(DELAI_AUTH_S):
            trame = await socket.receive()
    except TimeoutError as err:
        raise RefusCanalError(FERMETURE_NON_IDENTIFIE) from err
    if trame["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(trame.get("code", 1000))
    try:
        return Authentification.model_validate_json(trame.get("text") or "").jeton_acces
    except ValidationError as err:
        raise RefusCanalError(FERMETURE_NON_IDENTIFIE) from err


async def _identifier_participant(
    socket: WebSocket,
    id_projet: UUID,
    fabrique: FabriqueDepots,
    reglages: Settings,
) -> Connexion:
    """Contrôle le JWT du message `auth`, puis le projet et la participation, sur une session courte."""
    jeton = await _recevoir_authentification(socket)
    try:
        id_utilisateur = identifier(reglages, jeton).id_utilisateur
    except HTTPException as err:
        raise RefusCanalError(FERMETURE_NON_IDENTIFIE) from err
    async with fabrique.ouvrir() as depots:
        login, roles, _ = await lire_acces(depots, id_projet, id_utilisateur)
    return Connexion(
        socket,
        Connecte(id_connexion=uuid4(), id_utilisateur=id_utilisateur, login=login, **roles.model_dump()),
    )


async def _tenir_la_seance(
    socket: WebSocket,
    id_projet: UUID,
    fabrique: FabriqueDepots,
    gardien: GardienMain,
    reglages: Settings,
) -> None:
    """Fait entrer la connexion dans la séance du projet et l'y garde jusqu'à sa déconnexion."""
    seances = gardien.seances
    connexion = await _identifier_participant(socket, id_projet, fabrique, reglages)
    with seances.presence(id_projet, connexion):
        # Relecture APRÈS avoir rejoint la séance : une opération est soit dans le numéro lu, soit dans la file,
        # et les rôles ne peuvent pas être périmés.
        avant = connexion.connecte
        async with gardien.verrou(id_projet):  # l'état de la main lu ici n'est pas dépassé par une annonce
            async with fabrique.ouvrir() as depots:
                login, roles, numero_sequence = await lire_acces(depots, id_projet, avant.id_utilisateur)
                main = await lire_etat(depots, id_projet)
            if connexion.connecte is avant:  # sinon des rôles plus récents ont été annoncés pendant la relecture
                connexion.connecte = avant.model_copy(update={"login": login, **roles.model_dump()})
            seances.accueillir(id_projet, connexion, numero_sequence, main)
        while (trame := await socket.receive())["type"] != "websocket.disconnect":
            seances.recevoir(id_projet, connexion, trame.get("text"))


@router.websocket("/projets/{id_projet}/temps-reel")
async def temps_reel(
    socket: WebSocket,
    id_projet: UUID,
    fabrique: FabriqueDepotsRequete,
    gardien: GardienRequete,
    reglages: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Canal d'un projet (CU 1.2) : le serveur y pousse les nouvelles de la séance. Une connexion par onglet.

    La connexion est acceptée avant tout contrôle, sinon le navigateur ne voit pas le code de fermeture. Aucune
    session SQL ne reste ouverte pendant la séance : le pool n'est pas retenu par les WebSockets.
    Le JWT est vérifié à l'ouverture : son expiration ne ferme pas un canal ouvert, une reconnexion en exige un valable.
    """
    await socket.accept()
    try:
        await _tenir_la_seance(socket, id_projet, fabrique, gardien, reglages)
    except RefusCanalError as refus:
        with suppress(WebSocketDisconnect, RuntimeError):  # le client est peut-être déjà parti
            await socket.close(refus.code)
    except WebSocketDisconnect:
        pass
