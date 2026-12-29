"""Routes des comptes (CU 0.1 à 0.3). Le refresh token ne circule que dans un cookie HttpOnly, jamais dans le JSON."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response
from fastapi.responses import JSONResponse

from app.config import API_PREFIX, Settings, get_settings
from app.repositories import DepotsRequete
from app.schemas.comptes import ChangementMotDePasse, Connexion, Identifiants, Inscription
from app.security import IdentiteCourante
from app.services import auth
from app.services.auth import ConnexionOuverte, Refus

COOKIE_REFRESH = "draftdb_refresh"
CHEMIN_COOKIE = f"{API_PREFIX}/auth"  # le navigateur ne l'envoie qu'aux routes de ce fichier

router = APIRouter(prefix="/auth", tags=["Comptes"])

Reglages = Annotated[Settings, Depends(get_settings)]
RefreshToken = Annotated[str | None, Cookie(alias=COOKIE_REFRESH, include_in_schema=False)]


def _repondre_refus(refus: Refus) -> JSONResponse:
    """Une réponse, et non une HTTPException : la transaction est validée, l'échec reste compté (RG-03)."""
    return JSONResponse({"detail": refus.detail}, status_code=refus.statut, headers=refus.en_tetes)


def _remettre(reponse: Response, reglages: Settings, connexion: ConnexionOuverte) -> Connexion:
    """Pose le cookie du refresh token et renvoie le corps JSON. SameSite=Strict protège du CSRF."""
    reponse.set_cookie(
        COOKIE_REFRESH,
        connexion.refresh_token,
        max_age=reglages.refresh_inactivite_minutes * 60,
        path=CHEMIN_COOKIE,
        secure=reglages.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    reponse.headers["Cache-Control"] = "no-store"
    return connexion.corps


@router.post(
    "/inscription",
    status_code=201,
    summary="Créer un compte (CU 0.1)",
    responses={
        422: {"description": "Login ou mot de passe absent ou invalide, login déjà pris, valeur refusée par la base"},
    },
)
async def inscrire(requete: Inscription, depots: DepotsRequete, reglages: Reglages, reponse: Response) -> Connexion:
    """Crée un compte et ouvre sa première connexion : JWT d'accès dans le corps, refresh token dans un cookie.

    Route publique : le visiteur n'a pas encore de compte. Le nouveau compte ne participe à aucun projet (EX-08).
    """
    return _remettre(
        reponse,
        reglages,
        await auth.creer_compte(depots, reglages, requete.login, requete.mot_de_passe),
    )


@router.post(
    "/connexion",
    summary="S'authentifier (CU 0.2)",
    response_model=Connexion,
    responses={
        401: {"description": "Login inconnu ou mot de passe faux (même message) ; l'échec est enregistré"},
        422: {"description": "Corps invalide, valeur refusée par la base"},
        429: {"description": "Compte bloqué après 5 échecs successifs, avec la fin du blocage"},
    },
)
async def connecter(
    requete: Identifiants,
    depots: DepotsRequete,
    reglages: Reglages,
    reponse: Response,
) -> Connexion | JSONResponse:
    """Ouvre une connexion : JWT d'accès dans le corps, refresh token dans un cookie."""
    resultat = await auth.connecter(depots, reglages, requete.login, requete.mot_de_passe)
    return _repondre_refus(resultat) if isinstance(resultat, Refus) else _remettre(reponse, reglages, resultat)


@router.post(
    "/rafraichir",
    summary="Renouveler le JWT d'accès (CU 0.2)",
    response_model=Connexion,
    responses={401: {"description": "Cookie absent, refresh token inconnu, déjà utilisé, fermé ou expiré"}},
)
async def rafraichir(
    depots: DepotsRequete,
    reglages: Reglages,
    reponse: Response,
    refresh_token: RefreshToken = None,
) -> Connexion | JSONResponse:
    """Échange le refresh token du cookie contre un nouveau JWT et un nouveau refresh token (usage unique)."""
    resultat = await auth.rafraichir(depots, reglages, refresh_token)
    return _repondre_refus(resultat) if isinstance(resultat, Refus) else _remettre(reponse, reglages, resultat)


@router.post("/deconnexion", status_code=204, summary="Se déconnecter")
async def deconnecter(
    depots: DepotsRequete,
    reglages: Reglages,
    reponse: Response,
    refresh_token: RefreshToken = None,
) -> None:
    """Ferme la connexion de cet appareil et efface le cookie. Sans connexion ouverte, répond aussi 204."""
    await auth.deconnecter(depots, refresh_token)
    reponse.delete_cookie(
        COOKIE_REFRESH,
        path=CHEMIN_COOKIE,
        secure=reglages.cookie_secure,
        httponly=True,
        samesite="strict",
    )


@router.put(
    "/mot-de-passe",
    status_code=204,
    summary="Modifier son mot de passe (CU 0.3)",
    response_model=None,
    responses={
        401: {"description": "Utilisateur non identifié"},
        422: {"description": "Corps invalide, ou mot de passe actuel faux (l'échec est enregistré)"},
        429: {"description": "Compte bloqué après 5 échecs successifs"},
    },
)
async def changer_mot_de_passe(
    identite: IdentiteCourante,
    requete: ChangementMotDePasse,
    depots: DepotsRequete,
    reglages: Reglages,
) -> JSONResponse | None:
    """Remplace le mot de passe et ferme les autres connexions ; celle qui fait la demande reste ouverte."""
    refus = await auth.changer_mot_de_passe(
        depots,
        reglages,
        identite,
        requete.mot_de_passe_actuel,
        requete.nouveau_mot_de_passe,
    )
    return None if refus is None else _repondre_refus(refus)
