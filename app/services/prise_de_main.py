"""Demander, attribuer et rendre la main (CU 2.6 et 2.7, RG-28, RG-29).

Toutes les écritures supposent le projet chargé avec verrou : deux réponses simultanées sont sérialisées, et une
modification du schéma ne peut pas passer pendant que la main change. L'index partiel de la base (une seule prise en
cours par projet) reste en secours. La table `prise_de_main` garde la trace de chaque demande (P4).
"""

from typing import NamedTuple
from uuid import UUID

from fastapi import HTTPException

from app.repositories import Depots
from app.schemas.prise_de_main import DemandeMain, EtatMain, PersonneMain
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.temps_reel import MainLiberee, MotifFinMain


class ChangementMain(NamedTuple):
    etat: EtatMain
    liberation: MainLiberee | None = None  # à annoncer : quelqu'un vient de perdre ou de rendre la main


def _refus(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


async def lire_etat(depots: Depots, id_projet: UUID) -> EtatMain:
    detenteur = await depots.prises_de_main.lire_detenteur(id_projet)
    return EtatMain(
        detenteur=None if detenteur is None else PersonneMain(**detenteur),
        demandes=[DemandeMain(**demande) for demande in await depots.prises_de_main.lister_demandes(id_projet)],
    )


async def _tracer_fin(
    depots: Depots,
    id_projet: UUID,
    id_detenteur: UUID,
    motif: MotifFinMain,
    id_acteur: UUID | None,
) -> MainLiberee:
    details = {"id_utilisateur_concerne": str(id_detenteur), "motif": motif}
    await depots.historique.inscrire_evenement("MAIN_LIBEREE", details, id_acteur, id_projet)
    return MainLiberee(id_utilisateur=id_detenteur, motif=motif)


async def _terminer(
    depots: Depots,
    id_projet: UUID,
    motif: MotifFinMain,
    id_acteur: UUID,
) -> MainLiberee | None:
    """Termine la prise en cours, s'il y en a une."""
    detenteur = await depots.prises_de_main.lire_detenteur(id_projet)
    if detenteur is None:
        return None
    await depots.prises_de_main.terminer(id_projet, detenteur["id_utilisateur"], motif)
    return await _tracer_fin(depots, id_projet, detenteur["id_utilisateur"], motif, id_acteur)


async def _attribuer(
    depots: Depots,
    id_projet: UUID,
    id_prise: UUID,
    id_demandeur: UUID,
    id_responsable: UUID,
) -> ChangementMain:
    """La prise en cours se termine d'abord, avec le motif RETIREE (RG-28), puis la nouvelle commence."""
    liberation = await _terminer(depots, id_projet, "RETIREE", id_responsable)
    await depots.prises_de_main.accepter(id_prise, id_responsable)
    details = {"id_utilisateur_concerne": str(id_demandeur)}
    await depots.historique.inscrire_evenement("MAIN_ATTRIBUEE", details, id_responsable, id_projet)
    return ChangementMain(await lire_etat(depots, id_projet), liberation)


async def demander_main(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> ChangementMain:
    """Inscrit la demande. Celle du responsable est acceptée aussitôt : il se répondrait à lui-même."""
    id_projet = projet.id_projet
    detenteur = await depots.prises_de_main.lire_detenteur(id_projet)
    if detenteur is not None and detenteur["id_utilisateur"] == id_utilisateur:
        raise _refus(409, "MAIN_DEJA_OBTENUE", "Vous avez déjà la main.")
    en_attente = {d["id_utilisateur"]: d["id_prise"] for d in await depots.prises_de_main.lister_demandes(id_projet)}
    est_responsable = id_utilisateur == projet.id_responsable
    if id_utilisateur in en_attente and not est_responsable:
        raise _refus(409, "DEMANDE_DEJA_FAITE", "Votre demande attend déjà la réponse du responsable.")
    # Une demande peut dater d'avant la transmission du rôle de responsable : elle est reprise.
    id_prise = en_attente.get(id_utilisateur) or await depots.prises_de_main.demander(id_projet, id_utilisateur)
    if est_responsable:
        return await _attribuer(depots, id_projet, id_prise, id_utilisateur, id_utilisateur)
    return ChangementMain(await lire_etat(depots, id_projet))


async def _lire_demande(depots: Depots, id_projet: UUID, id_prise: UUID) -> UUID:
    """Demandeur de cette demande, si elle attend encore une réponse."""
    demande = await depots.prises_de_main.lire_demande(id_projet, id_prise)
    if demande is None:
        raise _refus(404, "DEMANDE_INTROUVABLE", "Demande introuvable dans ce projet.")
    if demande["statut"] != "DEMANDEE":
        raise _refus(409, "DEMANDE_TRAITEE", "Cette demande a déjà reçu une réponse ou a été annulée.")
    return demande["id_demandeur"]


async def accepter_demande(depots: Depots, id_projet: UUID, id_responsable: UUID, id_prise: UUID) -> ChangementMain:
    """Attribue la main au demandeur ; elle est retirée à celui qui l'avait."""
    id_demandeur = await _lire_demande(depots, id_projet, id_prise)
    return await _attribuer(depots, id_projet, id_prise, id_demandeur, id_responsable)


async def refuser_demande(
    depots: Depots,
    id_projet: UUID,
    id_responsable: UUID,
    id_prise: UUID,
) -> tuple[EtatMain, UUID]:
    """Refuse la demande ; renvoie aussi le demandeur, à prévenir. La main ne change pas."""
    id_demandeur = await _lire_demande(depots, id_projet, id_prise)
    await depots.prises_de_main.refuser(id_prise, id_responsable)
    return await lire_etat(depots, id_projet), id_demandeur


async def annuler_demande(depots: Depots, id_projet: UUID, id_utilisateur: UUID) -> EtatMain:
    if not await depots.prises_de_main.annuler_demande(id_projet, id_utilisateur):
        raise _refus(404, "DEMANDE_INTROUVABLE", "Vous n'avez pas de demande en attente.")
    return await lire_etat(depots, id_projet)


async def liberer_main(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> ChangementMain:
    """Le détenteur rend la main (CU 2.7), ou le responsable la lui retire (CU 2.6)."""
    detenteur = await depots.prises_de_main.lire_detenteur(projet.id_projet)
    if detenteur is None:  # main déjà rendue (double clic) ou libérée pour absence : tout participant peut le savoir
        raise _refus(409, "MAIN_LIBRE", "Personne n'a la main.")
    rendue = detenteur["id_utilisateur"] == id_utilisateur
    if not rendue and id_utilisateur != projet.id_responsable:
        raise HTTPException(status_code=403, detail="Seul celui qui a la main ou le responsable peut la libérer.")
    liberation = await _terminer(depots, projet.id_projet, "RENDUE" if rendue else "RETIREE", id_utilisateur)
    return ChangementMain(await lire_etat(depots, projet.id_projet), liberation)


async def terminer_pour_absence(
    depots: Depots,
    id_projet: UUID,
    id_utilisateur: UUID,
) -> tuple[MainLiberee | None, bool]:
    """Libère la main de cette personne et annule sa demande. Le booléen dit si elle avait l'une ou l'autre."""
    liberation = None
    if await depots.prises_de_main.terminer(id_projet, id_utilisateur, "DECONNEXION"):
        liberation = await _tracer_fin(depots, id_projet, id_utilisateur, "DECONNEXION", None)
    annulee = await depots.prises_de_main.annuler_demande(id_projet, id_utilisateur)
    return liberation, annulee or liberation is not None


async def exiger_main(depots: Depots, id_projet: UUID, id_utilisateur: UUID) -> None:
    """409 si quelqu'un d'autre a la main (RG-29), responsable compris. À appeler avec le projet verrouillé."""
    detenteur = await depots.prises_de_main.lire_detenteur(id_projet)
    if detenteur is not None and detenteur["id_utilisateur"] != id_utilisateur:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "MAIN_DETENUE",
                "message": f"{detenteur['login']} a la main : le schéma est en lecture seule pour les autres.",
                "detenteur": PersonneMain(**detenteur).model_dump(mode="json"),
            },
        )
