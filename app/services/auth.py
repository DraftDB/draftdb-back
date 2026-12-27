"""Création d'un compte (CU 0.1).

Les écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.jetons import empreinte_refresh_token, nouveau_refresh_token, signer_jwt
from app.mots_de_passe import hacher_mot_de_passe
from app.repositories import ContrainteViolee, Depots, ValeurRefusee
from app.schemas.comptes import CompteCree, UtilisateurCree

LOGIN_PRIS = "Compte refusé : ce login est déjà pris."
VALEUR_REFUSEE = "Compte refusé : une valeur n'est pas acceptée par la base (caractère NUL, par exemple)."


async def _inserer_compte(depots: Depots, reglages: Settings, login: str, mot_de_passe: str) -> CompteCree:
    """Écrit le compte, sa première connexion puis l'événement CREATION_COMPTE, et signe le JWT d'accès.

    Chaque écriture est envoyée tout de suite : un refus de la base remonte chez l'appelant, dans son try.
    """
    # Argon2 est lent et occupe le processeur : le calcul se fait hors de la boucle d'événements.
    empreinte_mdp = await run_in_threadpool(hacher_mot_de_passe, mot_de_passe)
    utilisateur = await depots.utilisateurs.creer(login, empreinte_mdp)

    refresh_token = nouveau_refresh_token()
    maintenant = datetime.now(UTC)
    refresh_expire_le = maintenant + timedelta(minutes=reglages.refresh_inactivite_minutes)
    id_session = await depots.sessions.ouvrir(
        utilisateur["id_utilisateur"],
        empreinte_refresh_token(refresh_token),
        refresh_expire_le,
    )

    jwt_expire_le = maintenant + timedelta(minutes=reglages.jwt_duree_minutes)
    jeton_acces = signer_jwt(reglages, utilisateur["id_utilisateur"], id_session, maintenant, jwt_expire_le)

    # Rien de sensible au journal : le login seul, jamais le mot de passe, son empreinte ni les jetons.
    await depots.historique.inscrire_evenement("CREATION_COMPTE", {"login": login}, utilisateur["id_utilisateur"])
    return CompteCree(
        utilisateur=UtilisateurCree(**utilisateur),
        jeton_acces=jeton_acces,
        jeton_acces_expire_le=jwt_expire_le,
        refresh_token=refresh_token,
        refresh_token_expire_le=refresh_expire_le,
    )


async def creer_compte(depots: Depots, reglages: Settings, login: str, mot_de_passe: str) -> CompteCree:
    """Crée un compte et ouvre sa première connexion : le visiteur reçoit ses jetons sans passer par CU 0.2.

    Trois écritures forment un bloc indivisible : le compte (avec l'empreinte Argon2 du mot de passe), la connexion
    (ligne de `session`, avec l'empreinte du refresh token) et l'événement CREATION_COMPTE du journal (P4). Cette
    fonction n'appelle pas commit() : la transaction est validée une seule fois, à la fin de la requête, par
    `get_session_async` (dossier, § 5.1.1).

    Le format du login et du mot de passe est déjà validé par Pydantic (422). Le login est contrôlé deux fois : avant
    l'écriture, et par la contrainte d'unicité de la base quand deux créations arrivent en même temps (RG-01).

    Lève 422 si le login est pris ou si la base refuse une valeur ; rien n'est alors écrit.
    """
    try:
        if await depots.utilisateurs.login_pris(login):
            raise HTTPException(status_code=422, detail=LOGIN_PRIS)
        return await _inserer_compte(depots, reglages, login, mot_de_passe)
    except ContrainteViolee as err:  # deux créations simultanées du même login : la seconde est refusée par la base
        await depots.rollback()
        raise HTTPException(status_code=422, detail=LOGIN_PRIS) from err
    except ValeurRefusee as err:  # valeur refusée par PostgreSQL : tout est annulé, rien n'est créé
        await depots.rollback()
        raise HTTPException(status_code=422, detail=VALEUR_REFUSEE) from err
