"""Accès au projet et droits de l'utilisateur (principe P2 : le serveur fait foi).

Requêtes écrites avec les modèles ORM (DRAFTDB-130) : select() sur les classes de app/modeles au lieu de text().
"""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modeles import Participation, Projet
from app.schemas.projets import ProjetOuvertComplet
from app.services.lecture import reconstituer_diagramme

# Toutes les colonnes de `projet` (l'ancien « SELECT * »), lues comme des valeurs et non comme un objet Projet :
# la ligne n'entre pas dans la session, et un second chargement relit toujours la base.
_COLONNES_PROJET = (
    Projet.id_projet,
    Projet.nom,
    Projet.description,
    Projet.date_creation,
    Projet.type_base,
    Projet.annexes,
    Projet.numero_sequence,
    Projet.id_responsable,
)


def charger_projet(db: Session, id_projet: UUID, *, verrouiller: bool = False) -> ProjetOuvertComplet:
    """Renvoie la ligne du projet, ou répond 404. verrouiller=True sérialise les écritures du projet."""
    requete = select(*_COLONNES_PROJET).where(Projet.id_projet == id_projet)
    if verrouiller:
        requete = requete.with_for_update()  # FOR UPDATE : sérialise les écritures (RG-16)
    projet = db.execute(requete).mappings().first()
    if projet is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    # Les colonnes de `projet` portent les noms des champs du modèle ; seul le diagramme est reconstitué (P1).
    return ProjetOuvertComplet.model_validate({**projet, "diagramme": reconstituer_diagramme(db, projet)})


def exiger_participant(db: Session, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur ne participe pas au projet (EX-08). Le responsable est toujours accepté."""
    if projet.id_responsable == id_utilisateur:
        return
    participe = db.execute(
        select(Participation.id_utilisateur).where(
            Participation.id_utilisateur == id_utilisateur,
            Participation.id_projet == projet.id_projet,
        ),
    ).first()
    if participe is None:
        raise HTTPException(status_code=403, detail="Vous ne participez pas à ce projet.")


def exiger_responsable(projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur n'est pas le responsable du projet."""
    if projet.id_responsable != id_utilisateur:
        raise HTTPException(status_code=403, detail="Seul le responsable du projet peut effectuer cette action.")


def exiger_concepteur(db: Session, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur n'a pas le rôle de concepteur du projet (RG-06, matrice des droits § 2.5, EX-08).

    Le rôle se lit dans participation : qui ne participe pas au projet n'est pas concepteur.
    Le responsable n'est concepteur que s'il a ce rôle, que le CU 1.1 lui donne à la création.
    """
    est_concepteur = db.scalar(
        select(Participation.est_concepteur).where(
            Participation.id_utilisateur == id_utilisateur,
            Participation.id_projet == projet.id_projet,
        ),
    )
    if not est_concepteur:
        raise HTTPException(status_code=403, detail="Seul un concepteur du projet peut modifier le schéma.")
