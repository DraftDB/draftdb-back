"""Écritures communes aux services qui modifient le schéma : opération (RG-16) et refus de la base.

Ces blocs étaient recopiés dans chaque service (tables, relations, modification de table, versions, import).
L'opération est écrite avec les modèles ORM (DRAFTDB-130) : update() et insert() au lieu de text().
"""

from typing import NoReturn
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import insert, update
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.modeles import Operation, Projet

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
    Les deux écritures passent par db.execute() : elles partent tout de suite, dans le try de l'appelant.
    """
    db.execute(update(Projet).where(Projet.id_projet == id_projet).values(numero_sequence=numero_sequence))
    # Les colonnes JSONB des modèles ont none_as_null : un état absent (None) est un NULL SQL, pas un JSON « null ».
    db.execute(
        insert(Operation).values(
            numero_sequence=numero_sequence,
            cible=details["cible"],
            action=details["action"],
            id_entite=details["id_entite"],
            donnees_avant=details.get("avant"),
            donnees_apres=details.get("apres"),
            id_projet=id_projet,
            id_auteur=id_auteur,
        ),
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
