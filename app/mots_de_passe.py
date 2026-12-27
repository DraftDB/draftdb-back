"""Empreinte des mots de passe (RG-02) : Argon2, sel aléatoire inclus, paramètres par défaut d'argon2-cffi."""

from argon2 import PasswordHasher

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
