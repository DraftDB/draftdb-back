"""Écritures communes aux services qui modifient le schéma : opération (RG-16) et refus de la base.

Ces blocs étaient recopiés dans chaque service (tables, relations, modification de table, versions, import).
"""

from typing import NoReturn
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

_INSERER_OPERATION = """INSERT INTO operation (numero_sequence, cible, action, id_entite, donnees_avant,
                                               donnees_apres, id_projet, id_auteur)
                        VALUES (:seq, :cible, :action, :id_entite, :avant, :apres, :p, :u)"""

# none_as_null : un état absent est enregistré à NULL (SQL), pas en valeur JSON « null ».
_JSON = JSONB(none_as_null=True)

VALEUR_REFUSEE = "une valeur n'est pas acceptée par la base (caractère NUL, par exemple)"
CONTRAINTE_VIOLEE = "contrainte du schéma violée"


def inscrire_operation(
    db: Session,
    id_projet: UUID,
    id_auteur: UUID,
    numero_sequence: int,
    details: dict,
) -> None:
    """RG-16 : numéro de séquence écrit dans `projet` et dans `operation`, dans la même transaction.

    `details` : `cible`, `action` et `id_entite` de l'opération, avec `avant` et/ou `apres` (état au format
    ChartDB, P1) ; une clé absente est enregistrée à NULL. Le projet doit avoir été chargé avec verrou.
    """
    db.execute(
        text("UPDATE projet SET numero_sequence = :seq WHERE id_projet = :p"),
        {"seq": numero_sequence, "p": id_projet},
    )
    db.execute(
        text(_INSERER_OPERATION).bindparams(bindparam("avant", type_=_JSON), bindparam("apres", type_=_JSON)),
        {"avant": None, "apres": None, **details, "seq": numero_sequence, "p": id_projet, "u": id_auteur},
    )


def nom_contrainte(erreur: IntegrityError | DataError) -> str | None:
    """Nom de la contrainte PostgreSQL violée, ou None si le pilote ne le donne pas."""
    return getattr(getattr(erreur.orig, "diag", None), "constraint_name", None)


def refuser_valeur_rejetee(db: Session, erreur: IntegrityError | DataError, prefixe: str) -> None:
    """Annule la transaction ; si la base a refusé une valeur (DataError, caractère NUL par exemple), répond 422.

    Une IntegrityError est laissée à l'appelant, qui choisit son message (après ce rollback).
    `prefixe` ouvre le message : « Table refusée », « Version refusée »…
    """
    db.rollback()
    if isinstance(erreur, DataError):
        raise HTTPException(status_code=422, detail=f"{prefixe} : {VALEUR_REFUSEE}.") from erreur


def refuser_ecriture(
    db: Session,
    erreur: IntegrityError | DataError,
    prefixe: str,
    cause: str = CONTRAINTE_VIOLEE,
) -> NoReturn:
    """Annule la transaction et répond 422 : valeur refusée par la base, ou contrainte du schéma violée.

    Une valeur refusée par la base donne un 422 avec rollback, jamais un 500 (CLAUDE.md, conventions de l'API).
    """
    refuser_valeur_rejetee(db, erreur, prefixe)
    raise HTTPException(status_code=422, detail=f"{prefixe} : {cause} ({nom_contrainte(erreur)}).") from erreur
