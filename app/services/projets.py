"""Création d'un projet (CU 1.1, DRAFTDB-33).

Écrit avec les modèles ORM (DRAFTDB-130) : select() et db.add() sur les classes de app/modeles au lieu de text().
"""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from app.modeles import EvenementJournal, Participation, Projet
from app.schemas.projets import ProjetCree


def _inserer_projet(db: Session, id_utilisateur: UUID, nom: str, description: str | None) -> Projet:
    """Écrit le projet, la participation de son créateur puis l'événement CREATION_PROJET du journal.

    Chaque écriture est envoyée tout de suite (flush) : un refus de la base remonte chez l'appelant, dans son try.
    """
    projet = Projet(nom=nom, description=description, id_responsable=id_utilisateur)
    db.add(projet)
    db.flush()  # INSERT … RETURNING : la base fournit id_projet, type_base et numero_sequence (défauts)

    # RG-05 : le responsable participe à son projet. RG-06 : au moins un rôle -> concepteur,
    # pour pouvoir modifier le schéma (CU 2.1) dès la création.
    db.add(
        Participation(
            id_utilisateur=id_utilisateur,
            id_projet=projet.id_projet,
            est_concepteur=True,
            est_relecteur=False,
        ),
    )
    db.flush()

    db.add(
        EvenementJournal(
            nature="CREATION_PROJET",
            details={"nom": nom},
            id_utilisateur=id_utilisateur,
            id_projet=projet.id_projet,
        ),
    )
    db.flush()
    return projet


def creer_projet(db: Session, id_utilisateur: UUID, nom: str, description: str | None) -> ProjetCree:
    """Crée un projet vide dont l'utilisateur est le responsable et le concepteur.

    Trois écritures forment un bloc indivisible : le projet, la participation du créateur
    et l'événement du journal (P4). Cette fonction n'appelle pas commit() : c'est la route
    qui valide la transaction, une seule fois, à la fin (dossier, § 5.1.1).

    Le projet est « generic » (RG-11, P5) avec un numéro de séquence à 0 : ces valeurs sont les
    défauts de la table projet. Aucune ligne n'est écrite dans element_schema (RG-08) : un schéma
    vide ne stocke aucun élément.

    Renvoie la ligne du projet créé. Lève 422 si la base refuse une valeur (caractère NUL, par exemple).
    """
    try:
        if db.execute(select(Projet.nom).where(Projet.nom == nom)).first():
            raise HTTPException(
                status_code=422,
                detail="Projet refusé : une valeur n'est pas acceptée par la base (caractère NUL ou nom déjà existant)",
            )

        projet = _inserer_projet(db, id_utilisateur, nom, description)
    except DataError as err:  # valeur refusée par PostgreSQL : tout est annulé, rien n'est créé
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail="Projet refusé : une valeur n'est pas acceptée par la base (caractère NUL ou nom déjà existant).",
        ) from err
    return ProjetCree(  # les colonnes de l'ancien RETURNING = champs de ProjetCree
        id_projet=projet.id_projet,
        nom=projet.nom,
        description=projet.description,
        type_base=projet.type_base,
        numero_sequence=projet.numero_sequence,
    )
