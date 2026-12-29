"""Empreinte des mots de passe (RG-02) : Argon2, sel aléatoire inclus, paramètres par défaut d'argon2-cffi."""

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

# RG-02 : 12 caractères au moins. La borne haute (128) est une proposition : elle limite le coût du calcul d'Argon2.
LONGUEUR_MIN_MOT_DE_PASSE = 12
LONGUEUR_MAX_MOT_DE_PASSE = 128

_HASHER = PasswordHasher()


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    """Empreinte Argon2 du mot de passe, sel inclus. Le mot de passe n'est ni conservé ni journalisé.

    Le calcul est volontairement lent et occupe le processeur : à appeler hors de la boucle d'événements
    (`await run_in_threadpool(hacher_mot_de_passe, …)`).
    """
    return _HASHER.hash(mot_de_passe)


@lru_cache
def _empreinte_factice() -> str:
    return _HASHER.hash("aucun-compte-ne-porte-ce-login")


def verifier_mot_de_passe(empreinte: str | None, mot_de_passe: str) -> bool:
    """Le mot de passe correspond-il à l'empreinte ? Aussi lent que le hachage : à appeler hors de la boucle.

    `empreinte` vaut None quand le login est inconnu : une vérification factice prend le même temps, pour que la durée
    de la réponse n'apprenne pas quels logins existent. Une empreinte illisible (ancien jeu d'essai) ne lève rien.
    """
    try:
        valable = _HASHER.verify(empreinte or _empreinte_factice(), mot_de_passe)
    except (Argon2Error, InvalidHashError):
        return False
    return valable and empreinte is not None
