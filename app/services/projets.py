"""Création d'un projet (CU 1.1, DRAFTDB-33).

Les écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from uuid import UUID

from fastapi import HTTPException

from app.repositories import Depots, ValeurRefusee
from app.schemas.projets import ProjetCree


def _inserer_projet(depots: Depots, id_utilisateur: UUID, nom: str, description: str | None) -> dict:
    """Écrit le projet, la participation de son créateur puis l'événement CREATION_PROJET du journal.

    Chaque écriture est envoyée tout de suite : un refus de la base remonte chez l'appelant, dans son try.
    """
    projet = depots.projets.creer(nom, description, id_utilisateur)

    # RG-05 : le responsable participe à son projet. RG-06 : au moins un rôle -> concepteur,
    # pour pouvoir modifier le schéma (CU 2.1) dès la création.
    depots.projets.ajouter_participation(id_utilisateur, projet["id_projet"], est_concepteur=True, est_relecteur=False)

    depots.historique.inscrire_evenement("CREATION_PROJET", {"nom": nom}, id_utilisateur, projet["id_projet"])
    return projet


def creer_projet(depots: Depots, id_utilisateur: UUID, nom: str, description: str | None) -> ProjetCree:
    """Crée un projet vide dont l'utilisateur est le responsable et le concepteur.

    Trois écritures forment un bloc indivisible : le projet, la participation du créateur
    et l'événement du journal (P4). Cette fonction n'appelle pas commit() : la transaction
    est validée une seule fois, à la fin de la requête, par `get_db` (dossier, § 5.1.1).

    Le projet est « generic » (RG-11, P5) avec un numéro de séquence à 0 : ces valeurs sont les
    défauts de la table projet. Aucune ligne n'est écrite dans element_schema (RG-08) : un schéma
    vide ne stocke aucun élément.

    Renvoie la ligne du projet créé. Lève 422 si la base refuse une valeur (caractère NUL, par exemple).
    """
    try:
        if depots.projets.nom_pris(nom):
            raise HTTPException(
                status_code=422,
                detail="Projet refusé : une valeur n'est pas acceptée par la base (caractère NUL ou nom déjà existant)",
            )

        projet = _inserer_projet(depots, id_utilisateur, nom, description)
    except ValeurRefusee as err:  # valeur refusée par PostgreSQL : tout est annulé, rien n'est créé
        depots.rollback()
        raise HTTPException(
            status_code=422,
            detail="Projet refusé : une valeur n'est pas acceptée par la base (caractère NUL ou nom déjà existant).",
        ) from err
    return ProjetCree(**projet)  # les champs de ProjetCree sont ceux que le dépôt renvoie
