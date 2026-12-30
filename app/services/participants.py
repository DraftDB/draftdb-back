"""Participants d'un projet : inviter, lister (CU 1.2), modifier les rôles, transmettre le rôle (CU 1.3), retirer
(CU 1.4).

Les lectures et les écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ValeurRefusee
from app.schemas.participants import (
    Invitation,
    ListeParticipants,
    ModificationRoles,
    Participant,
    ParticipantModifie,
    ParticipantRetrait,
    Transmission,
)
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.temps_reel import MotifFinMain
from app.services.ecritures import nom_contrainte, refuser_ecriture


def _deja_participant() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": "DEJA_PARTICIPANT", "message": "Cette personne participe déjà au projet."},
    )


def _aucun_role() -> HTTPException:  # RG-06
    return HTTPException(
        status_code=422,
        detail={"code": "AUCUN_ROLE", "message": "Attribuez au moins un rôle : concepteur ou relecteur."},
    )


def _participant_introuvable() -> HTTPException:  # la personne est désignée par l'URL : 404
    return HTTPException(
        status_code=404,
        detail={"code": "PARTICIPANT_INTROUVABLE", "message": "Cette personne ne participe pas au projet."},
    )


async def _ecrire_invitation(
    depots: Depots,
    id_projet: UUID,
    id_responsable: UUID,
    invitation: Invitation,
) -> tuple[UUID, datetime]:
    """Cherche le compte, puis écrit la participation et l'événement ; renvoie l'invité et la date d'invitation.

    La recherche du login est faite ici, dans le try de l'appelant : la base peut refuser la valeur (caractère NUL).
    """
    id_invite = await depots.utilisateurs.id_par_login(invitation.login)
    if id_invite is None:
        raise HTTPException(
            status_code=422,  # le login est dans le corps : 404 est réservé à ce que désigne l'URL
            detail={"code": "UTILISATEUR_INCONNU", "message": "Aucun compte ne porte ce login."},
        )
    if await depots.projets.est_participant(id_invite, id_projet):
        raise _deja_participant()

    date_invitation = await depots.projets.ajouter_participation(
        id_invite,
        id_projet,
        est_concepteur=invitation.est_concepteur,
        est_relecteur=invitation.est_relecteur,
    )
    await depots.historique.inscrire_evenement(
        "INVITATION",
        {"id_utilisateur_invite": str(id_invite), **invitation.model_dump()},
        id_responsable,
        id_projet,
    )
    return id_invite, date_invitation


async def inviter_participant(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_responsable: UUID,
    invitation: Invitation,
) -> Participant:
    """Ajoute un compte existant au projet et trace l'événement INVITATION (P4).

    Le projet a été chargé avec verrou : deux invitations simultanées sont sérialisées. Le numéro de séquence ne
    change pas, le schéma n'étant pas modifié (RG-16).
    """
    if not (invitation.est_concepteur or invitation.est_relecteur):
        raise _aucun_role()
    try:
        id_invite, date_invitation = await _ecrire_invitation(depots, projet.id_projet, id_responsable, invitation)
    except (ContrainteViolee, ValeurRefusee) as err:
        if nom_contrainte(err) == "participation_pkey":  # en secours du verrou : la clé primaire refuse le doublon
            await depots.rollback()
            raise _deja_participant() from err
        await refuser_ecriture(depots, err, "Invitation refusée")

    return Participant(
        id_utilisateur=id_invite,
        login=invitation.login,
        est_concepteur=invitation.est_concepteur,
        est_relecteur=invitation.est_relecteur,
        est_responsable=False,  # le responsable participe déjà : il ne peut pas être invité
        date_invitation=date_invitation,
    )


async def lister_participants(depots: Depots, projet: ProjetOuvertComplet) -> ListeParticipants:
    lignes = await depots.projets.lister_participants(projet.id_projet, projet.id_responsable)
    return ListeParticipants(
        id_responsable=projet.id_responsable,
        participants=[
            Participant(**ligne, est_responsable=ligne["id_utilisateur"] == projet.id_responsable) for ligne in lignes
        ],
    )


async def _terminer_main(depots: Depots, id_projet: UUID, id_participant: UUID, motif: MotifFinMain) -> bool:
    """Termine la prise de main de la personne et annule sa demande (RG-28) ; vrai si elle avait la main."""
    liberee = await depots.prises_de_main.terminer(id_projet, id_participant, motif)
    await depots.prises_de_main.annuler_demande(id_projet, id_participant)
    return liberee


async def modifier_roles(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_responsable: UUID,
    id_participant: UUID,
    roles: ModificationRoles,
) -> ParticipantModifie:
    """Remplace les rôles d'un participant et trace l'événement CHANGEMENT_ROLES (RG-30, P4).

    La perte du rôle de concepteur termine la prise de main, dans la même transaction. Le numéro de séquence ne
    change pas, le schéma n'étant pas modifié (RG-16).
    """
    if not (roles.est_concepteur or roles.est_relecteur):
        raise _aucun_role()
    participation = await depots.projets.lire_participation(id_participant, projet.id_projet)
    if participation is None:
        raise _participant_introuvable()
    main_liberee = False
    try:
        await depots.projets.modifier_roles(id_participant, projet.id_projet, **roles.model_dump())
        if participation["est_concepteur"] and not roles.est_concepteur:
            main_liberee = await _terminer_main(depots, projet.id_projet, id_participant, "RETIREE")
        await depots.historique.inscrire_evenement(
            "CHANGEMENT_ROLES",
            {
                "id_utilisateur_concerne": str(id_participant),
                "avant": {cle: participation[cle] for cle in ("est_concepteur", "est_relecteur")},
                "apres": roles.model_dump(),
            },
            id_responsable,
            projet.id_projet,
        )
    except (ContrainteViolee, ValeurRefusee) as err:
        await refuser_ecriture(depots, err, "Changement de rôles refusé")

    return ParticipantModifie(
        participant=Participant(
            id_utilisateur=id_participant,
            login=participation["login"],
            **roles.model_dump(),
            est_responsable=id_participant == projet.id_responsable,
            date_invitation=participation["date_invitation"],
        ),
        main_liberee=main_liberee,
    )


async def retirer_participant(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_responsable: UUID,
    id_participant: UUID,
) -> ParticipantRetrait:
    """Retire la personne du projet et trace l'événement RETRAIT (RG-30, P4) ; ses contributions restent (RG-07).

    Sa prise de main prend fin dans la même transaction (RG-28). Le responsable n'est jamais retiré, pas même par
    lui-même : il doit d'abord transmettre son rôle. Le projet a été chargé avec verrou, donc une transmission
    simultanée ne peut pas désigner la personne entre le contrôle et la suppression. Le numéro de séquence ne change
    pas (RG-16).
    """
    participation = await depots.projets.lire_participation(id_participant, projet.id_projet)
    if participation is None:
        raise _participant_introuvable()
    if id_participant == projet.id_responsable:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "RESPONSABLE_NON_RETIRABLE",
                "message": "Le responsable ne peut pas être retiré : transmettez d'abord son rôle.",
            },
        )
    main_liberee = False
    try:
        main_liberee = await _terminer_main(depots, projet.id_projet, id_participant, "RETRAIT")
        await depots.projets.supprimer_participation(id_participant, projet.id_projet)
        await depots.historique.inscrire_evenement(
            "RETRAIT",
            {
                "id_utilisateur_concerne": str(id_participant),
                "login": participation["login"],
                "avant": {cle: participation[cle] for cle in ("est_concepteur", "est_relecteur")},
            },
            id_responsable,
            projet.id_projet,
        )
    except (ContrainteViolee, ValeurRefusee) as err:
        await refuser_ecriture(depots, err, "Retrait refusé")

    return ParticipantRetrait(id_utilisateur=id_participant, main_liberee=main_liberee)


async def transmettre_responsable(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_responsable: UUID,
    transmission: Transmission,
) -> tuple[Participant, Participant]:
    """Désigne le nouveau responsable (RG-04) et trace l'événement CHANGEMENT_ROLES ; renvoie (nouveau, ancien).

    Le nouveau garde ses rôles ; l'ancien reçoit celui de concepteur et garde celui de relecteur (RG-06). Sans
    confirmation : 409, rien n'est écrit. Le numéro de séquence ne change pas (RG-16).
    """
    id_nouveau = transmission.id_utilisateur
    nouveau = await depots.projets.lire_participation(id_nouveau, projet.id_projet)
    if nouveau is None:  # la personne est désignée par le corps : 422
        raise HTTPException(
            status_code=422,
            detail={"code": "NON_PARTICIPANT", "message": "Cette personne ne participe pas au projet."},
        )
    # Le responsable participe toujours à son projet (RG-05).
    ancien = cast(dict[str, Any], await depots.projets.lire_participation(id_responsable, projet.id_projet))
    roles_apres: dict[str, Any] = {"est_concepteur": True, "est_relecteur": ancien["est_relecteur"]}

    if not transmission.confirme_transmission:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUISE",
                "message": "Vous ne serez plus responsable du projet. Confirmez la transmission.",
                # Le détail d'une erreur n'est pas converti par FastAPI : un UUID brut donnerait un 500.
                "nouveau_responsable": {"id_utilisateur": str(id_nouveau), "login": nouveau["login"]},
                "roles_ancien_apres": roles_apres,
            },
        )
    try:
        await depots.projets.changer_responsable(projet.id_projet, id_nouveau)
        await depots.projets.modifier_roles(id_responsable, projet.id_projet, **roles_apres)
        await depots.historique.inscrire_evenement(
            "CHANGEMENT_ROLES",
            {
                "ancien_responsable": str(id_responsable),
                "nouveau_responsable": str(id_nouveau),
                "avant": {cle: ancien[cle] for cle in ("est_concepteur", "est_relecteur")},
                "apres": roles_apres,
            },
            id_responsable,
            projet.id_projet,
        )
    except (ContrainteViolee, ValeurRefusee) as err:
        await refuser_ecriture(depots, err, "Transmission refusée")

    return (
        Participant(id_utilisateur=id_nouveau, **nouveau, est_responsable=True),
        Participant(id_utilisateur=id_responsable, **(ancien | roles_apres), est_responsable=False),
    )
