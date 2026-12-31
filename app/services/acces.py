"""Accès au projet et droits de l'utilisateur (principe P2 : le serveur fait foi).

Les lectures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from uuid import UUID

from fastapi import HTTPException

from app.repositories import Depots
from app.schemas.projets import ProjetOuvertComplet
from app.services.lecture import reconstituer_diagramme


async def charger_projet(depots: Depots, id_projet: UUID, *, verrouiller: bool = False) -> ProjetOuvertComplet:
    """Renvoie la ligne du projet, ou répond 404. verrouiller=True sérialise les écritures du projet."""
    ligne = await depots.projets.lire(id_projet, verrouiller=verrouiller)
    if ligne is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    # Les colonnes de `projet` portent les noms des champs du modèle ; seul le diagramme est reconstitué (P1).
    projet = ProjetOuvertComplet.model_validate({**ligne, "diagramme": {}})
    projet.diagramme = await reconstituer_diagramme(depots, projet)
    return projet


async def exiger_participant(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur ne participe pas au projet (EX-08). Le responsable est toujours accepté."""
    if projet.id_responsable == id_utilisateur:
        return
    if not await depots.projets.est_participant(id_utilisateur, projet.id_projet):
        raise HTTPException(status_code=403, detail="Vous ne participez pas à ce projet.")


def exiger_responsable(projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur n'est pas le responsable du projet."""
    if projet.id_responsable != id_utilisateur:
        raise HTTPException(status_code=403, detail="Seul le responsable du projet peut effectuer cette action.")


async def exiger_concepteur(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur n'a pas le rôle de concepteur du projet (RG-06, matrice des droits § 2.5, EX-08).

    Le rôle se lit dans participation : qui ne participe pas au projet n'est pas concepteur.
    Le responsable n'est concepteur que s'il a ce rôle, que le CU 1.1 lui donne à la création.
    """
    if not await depots.projets.est_concepteur(id_utilisateur, projet.id_projet):
        raise HTTPException(status_code=403, detail="Seul un concepteur du projet peut modifier le schéma.")


async def exiger_relecteur(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> None:
    """403 si l'utilisateur n'a pas le rôle de relecteur du projet (RG-20, EX-15), responsable compris."""
    if not await depots.projets.est_relecteur(id_utilisateur, projet.id_projet):
        raise HTTPException(
            status_code=403,
            detail="Seul un relecteur du projet peut approuver ou refuser une version.",
        )
