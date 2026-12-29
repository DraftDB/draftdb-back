"""Comptes et connexions (CU 0.1 à 0.3) : inscription, connexion, rafraîchissement, déconnexion, mot de passe.

Les écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.

Un échec d'identifiants doit rester en base (compteur et journal, RG-03) alors que la réponse est une erreur. Une
`HTTPException` annulerait la transaction de la requête : ces échecs sont donc RENVOYÉS sous forme de `Refus`, que la
route transforme en réponse. Les refus qui n'écrivent rien passent par le même chemin.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.jetons import Identite, empreinte_refresh_token, nouveau_refresh_token, signer_jwt
from app.mots_de_passe import hacher_mot_de_passe, verifier_mot_de_passe
from app.repositories import ContrainteViolee, Depots, ValeurRefusee
from app.schemas.comptes import Connexion, UtilisateurConnecte

LOGIN_PRIS = "Compte refusé : ce login est déjà pris."
VALEUR_REFUSEE = "Demande refusée : une valeur n'est pas acceptée par la base (caractère NUL, par exemple)."
IDENTIFIANTS_INCORRECTS = "Login ou mot de passe incorrect."
CONNEXION_TERMINEE = "Connexion absente ou expirée : reconnectez-vous."


@dataclass(frozen=True)
class ConnexionOuverte:
    """Ce que la route remet au client : le corps JSON, et le refresh token pour le cookie."""

    corps: Connexion
    refresh_token: str = field(repr=False)


@dataclass(frozen=True)
class Refus:
    """Réponse d'erreur qui n'annule pas la transaction."""

    statut: int
    detail: str | dict[str, Any]
    en_tetes: dict[str, str] = field(default_factory=dict)


def _composer(
    reglages: Settings,
    utilisateur: dict[str, Any],
    id_session: UUID,
    refresh_token: str,
    maintenant: datetime,
) -> ConnexionOuverte:
    """Signe le JWT d'accès de la connexion et prépare la réponse."""
    expire_le = maintenant + timedelta(minutes=reglages.jwt_duree_minutes)
    id_utilisateur = utilisateur["id_utilisateur"]
    corps = Connexion(
        utilisateur=UtilisateurConnecte(id_utilisateur=id_utilisateur, login=utilisateur["login"]),
        jeton_acces=signer_jwt(reglages, id_utilisateur, id_session, maintenant, expire_le),
        jeton_acces_expire_le=expire_le,
    )
    return ConnexionOuverte(corps, refresh_token)


async def _ouvrir_connexion(depots: Depots, reglages: Settings, utilisateur: dict[str, Any]) -> ConnexionOuverte:
    """Écrit une connexion neuve (une ligne de `session` par appareil) et signe son JWT."""
    refresh_token = nouveau_refresh_token()
    maintenant = datetime.now(UTC)
    id_session = await depots.sessions.ouvrir(
        utilisateur["id_utilisateur"],
        empreinte_refresh_token(refresh_token),
        maintenant + timedelta(minutes=reglages.refresh_inactivite_minutes),
    )
    return _composer(reglages, utilisateur, id_session, refresh_token, maintenant)


async def creer_compte(depots: Depots, reglages: Settings, login: str, mot_de_passe: str) -> ConnexionOuverte:
    """Crée un compte et ouvre sa première connexion, sans passer par CU 0.2.

    Le compte, la connexion et l'événement CREATION_COMPTE forment un bloc indivisible (P4). Le login est contrôlé deux
    fois : avant l'écriture, et par la contrainte d'unicité de la base quand deux créations arrivent en même temps
    (RG-01). Lève 422 si le login est pris ou si la base refuse une valeur ; rien n'est alors écrit.
    """
    try:
        if await depots.utilisateurs.login_pris(login):
            raise HTTPException(status_code=422, detail=LOGIN_PRIS)
        # Argon2 est lent et occupe le processeur : le calcul se fait hors de la boucle d'événements.
        empreinte_mdp = await run_in_threadpool(hacher_mot_de_passe, mot_de_passe)
        utilisateur = await depots.utilisateurs.creer(login, empreinte_mdp)
    except ContrainteViolee as err:  # deux créations simultanées du même login : la seconde est refusée par la base
        await depots.rollback()
        raise HTTPException(status_code=422, detail=LOGIN_PRIS) from err
    except ValeurRefusee as err:
        await depots.rollback()
        raise HTTPException(status_code=422, detail=VALEUR_REFUSEE) from err
    connexion = await _ouvrir_connexion(depots, reglages, utilisateur)
    # Rien de sensible au journal : le login seul, jamais le mot de passe, son empreinte ni les jetons.
    await depots.historique.inscrire_evenement("CREATION_COMPTE", {"login": login}, utilisateur["id_utilisateur"])
    return connexion


def _refus_si_bloque(compte: dict[str, Any], maintenant: datetime) -> Refus | None:
    """429 tant que le blocage n'est pas terminé (RG-03) ; le mot de passe n'est alors pas vérifié."""
    fin = compte["bloque_jusqu_au"]
    if fin is None or fin <= maintenant:
        return None
    return Refus(
        429,
        {
            "code": "COMPTE_BLOQUE",
            "message": "Trop d'échecs successifs : ce compte est bloqué quelques minutes.",
            "bloque_jusqu_au": fin.isoformat(),
        },
        {"Retry-After": str(ceil((fin - maintenant).total_seconds()))},
    )


async def _compter_echec(depots: Depots, reglages: Settings, compte: dict[str, Any], details: dict[str, str]) -> None:
    """Ajoute un échec ; au seuil, bloque le compte et remet le compteur à 0 (RG-03)."""
    nb_echecs = compte["nb_echecs_connexion"] + 1
    fin = None
    if nb_echecs >= reglages.blocage_seuil:
        nb_echecs, fin = 0, datetime.now(UTC) + timedelta(minutes=reglages.blocage_minutes)
    await depots.utilisateurs.enregistrer_essais(compte["id_utilisateur"], nb_echecs, fin)
    await depots.historique.inscrire_evenement("CONNEXION_ECHOUEE", details, compte["id_utilisateur"])


async def connecter(
    depots: Depots,
    reglages: Settings,
    login: str,
    mot_de_passe: str,
) -> ConnexionOuverte | Refus:
    """Ouvre une connexion (CU 0.2). Ordre des contrôles : compte bloqué (429), puis identifiants (401).

    Un login inconnu et un mot de passe faux donnent la même réponse, dans un temps comparable.
    """
    try:
        compte = await depots.utilisateurs.lire_pour_connexion(login)
    except ValeurRefusee as err:
        await depots.rollback()
        raise HTTPException(status_code=422, detail=VALEUR_REFUSEE) from err
    if compte is not None and (refus := _refus_si_bloque(compte, datetime.now(UTC))):
        return refus

    empreinte = None if compte is None else compte["empreinte_mdp"]
    valable = await run_in_threadpool(verifier_mot_de_passe, empreinte, mot_de_passe)
    if compte is None:
        await depots.historique.inscrire_evenement("CONNEXION_ECHOUEE", {"login": login}, None)
        return Refus(401, IDENTIFIANTS_INCORRECTS)
    if not valable:
        await _compter_echec(depots, reglages, compte, {"login": login})
        return Refus(401, IDENTIFIANTS_INCORRECTS)

    await depots.utilisateurs.enregistrer_essais(compte["id_utilisateur"], 0, None)
    connexion = await _ouvrir_connexion(depots, reglages, compte)
    await depots.historique.inscrire_evenement("CONNEXION_REUSSIE", {"login": login}, compte["id_utilisateur"])
    return connexion


async def rafraichir(depots: Depots, reglages: Settings, refresh_token: str | None) -> ConnexionOuverte | Refus:
    """Échange un refresh token contre un nouveau JWT et un nouveau refresh token (rotation, usage unique)."""
    maintenant = datetime.now(UTC)
    connexion = None
    if refresh_token:
        connexion = await depots.sessions.lire_ouverte(empreinte_refresh_token(refresh_token), maintenant)
    if connexion is None:
        return Refus(401, CONNEXION_TERMINEE)
    nouveau = nouveau_refresh_token()
    await depots.sessions.renouveler(
        connexion["id_session"],
        empreinte_refresh_token(nouveau),
        maintenant,
        maintenant + timedelta(minutes=reglages.refresh_inactivite_minutes),
    )
    return _composer(reglages, connexion, connexion["id_session"], nouveau, maintenant)


async def deconnecter(depots: Depots, refresh_token: str | None) -> None:
    """Ferme la connexion de ce refresh token. Sans connexion ouverte, ne fait rien."""
    if not refresh_token:
        return
    maintenant = datetime.now(UTC)
    connexion = await depots.sessions.lire_ouverte(empreinte_refresh_token(refresh_token), maintenant)
    if connexion is not None:
        await depots.sessions.fermer(connexion["id_session"], maintenant)
        await depots.historique.inscrire_evenement(
            "DECONNEXION",
            {"login": connexion["login"]},
            connexion["id_utilisateur"],
        )


async def changer_mot_de_passe(
    depots: Depots,
    reglages: Settings,
    identite: Identite,
    actuel: str,
    nouveau: str,
) -> Refus | None:
    """Remplace le mot de passe et ferme les autres connexions du compte (CU 0.3). Renvoie None si c'est fait.

    Un mot de passe actuel faux compte comme un échec de connexion : même compteur, même blocage (RG-03).
    """
    compte = await depots.utilisateurs.lire_verrouille(identite.id_utilisateur)
    if compte is None:  # aucun compte n'est jamais supprimé : le jeton ne vient pas de cette base
        return Refus(401, CONNEXION_TERMINEE)
    if refus := _refus_si_bloque(compte, datetime.now(UTC)):
        return refus
    if not await run_in_threadpool(verifier_mot_de_passe, compte["empreinte_mdp"], actuel):
        details = {"login": compte["login"], "contexte": "changement_mot_de_passe"}
        await _compter_echec(depots, reglages, compte, details)
        return Refus(422, {"code": "MOT_DE_PASSE_ACTUEL_FAUX", "message": "Le mot de passe actuel est incorrect."})

    empreinte_mdp = await run_in_threadpool(hacher_mot_de_passe, nouveau)
    await depots.utilisateurs.changer_empreinte(identite.id_utilisateur, empreinte_mdp)
    await depots.utilisateurs.enregistrer_essais(identite.id_utilisateur, 0, None)
    await depots.sessions.fermer_les_autres(identite.id_utilisateur, identite.id_session, datetime.now(UTC))
    await depots.historique.inscrire_evenement(
        "CHANGEMENT_MDP",
        {"login": compte["login"]},
        identite.id_utilisateur,
    )
    return None
