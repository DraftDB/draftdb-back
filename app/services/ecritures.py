"""Refus communs aux services qui écrivent : valeur refusée par la base, contrainte violée.

Ces blocs étaient recopiés dans chaque service (tables, relations, modification de table, versions, import).
L'écriture de l'opération (RG-16) vit dans le dépôt de l'historique : `depots.historique.inscrire_operation`.
"""

from typing import NoReturn

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ValeurRefusee

VALEUR_REFUSEE = "une valeur n'est pas acceptée par la base (caractère NUL, par exemple)"
CONTRAINTE_VIOLEE = "contrainte du schéma violée"


def nom_contrainte(erreur: ContrainteViolee | ValeurRefusee) -> str | None:
    """Nom de la contrainte PostgreSQL violée, ou None si le pilote ne le donne pas."""
    return getattr(getattr(erreur.orig, "diag", None), "constraint_name", None)


def refuser_valeur_rejetee(depots: Depots, erreur: ContrainteViolee | ValeurRefusee, prefixe: str) -> None:
    """Annule la transaction ; si la base a refusé une valeur (DataError, caractère NUL par exemple), répond 422.

    Une IntegrityError est laissée à l'appelant, qui choisit son message (après ce rollback).
    `prefixe` ouvre le message : « Table refusée », « Version refusée »…
    """
    depots.rollback()
    if isinstance(erreur, ValeurRefusee):
        raise HTTPException(status_code=422, detail=f"{prefixe} : {VALEUR_REFUSEE}.") from erreur


def refuser_ecriture(
    depots: Depots,
    erreur: ContrainteViolee | ValeurRefusee,
    prefixe: str,
    cause: str = CONTRAINTE_VIOLEE,
) -> NoReturn:
    """Annule la transaction et répond 422 : valeur refusée par la base, ou contrainte du schéma violée.

    Une valeur refusée par la base donne un 422 avec rollback, jamais un 500 (CLAUDE.md, conventions de l'API).
    """
    refuser_valeur_rejetee(depots, erreur, prefixe)
    raise HTTPException(status_code=422, detail=f"{prefixe} : {cause} ({nom_contrainte(erreur)}).") from erreur
