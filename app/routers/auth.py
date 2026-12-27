from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.repositories import DepotsRequete
from app.schemas.comptes import CompteCree, Inscription
from app.services.auth import creer_compte

router = APIRouter(prefix="/auth", tags=["Comptes"])


@router.post(
    "/inscription",
    status_code=201,
    summary="Créer un compte (CU 0.1)",
    responses={
        422: {"description": "Login ou mot de passe absent ou invalide, login déjà pris, valeur refusée par la base"},
    },
)
async def inscrire(
    requete: Inscription,
    depots: DepotsRequete,
    reglages: Annotated[Settings, Depends(get_settings)],
) -> CompteCree:
    """Crée un compte et ouvre sa première connexion : le visiteur reçoit un JWT d'accès et un refresh token.

    Route publique : le visiteur n'a pas encore de compte. Le nouveau compte ne participe à aucun projet (EX-08).
    """
    return await creer_compte(depots, reglages, requete.login, requete.mot_de_passe)
