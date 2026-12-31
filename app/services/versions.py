"""Versions du schéma : création d'une version nommée (CU 3.1), liste et consultation (CU 3.2).

Les lectures et écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from datetime import datetime
from uuid import UUID

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ErreurBase, ValeurRefusee
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.versions import VersionConsultee, VersionCreation, VersionCreee, VersionResume
from app.services.ecritures import refuser_valeur_rejetee


async def _verifier_nom_libre(depots: Depots, id_projet: UUID, nom: str) -> None:
    """RG-18 : le nom d'une version est unique dans le projet (la base le garantit aussi : uq_version_nom)."""
    if await depots.versions.nom_pris(id_projet, nom):
        raise HTTPException(status_code=422, detail=f"Une version du projet porte déjà le nom {nom!r} (RG-18).")


async def _prochain_numero(depots: Depots, id_projet: UUID) -> int:
    """RG-18 : numéro attribué par le serveur, qui ne revient jamais en arrière (aucune version n'est supprimée, P4).

    Le projet est verrouillé par l'appelant : deux créations simultanées ne reçoivent pas le même numéro.
    """
    dernier = await depots.versions.dernier_numero_nomme(id_projet)
    return (dernier or 0) + 1  # aucune version nommée : la première porte le numéro 1


async def _inserer_version(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    requete: VersionCreation,
    numero: int,
) -> tuple[UUID, datetime]:
    """Écrit la version nommée, au statut brouillon, puis l'événement VERSION du journal (RG-17, RG-19).

    Chaque écriture est envoyée tout de suite : un refus de la base remonte chez l'appelant, dans son try.
    """
    id_version, date_creation = await depots.versions.creer_nommee(
        id_projet=projet.id_projet,
        id_auteur=id_utilisateur,
        numero=numero,
        nom=requete.nom,
        description=requete.description,
        numero_sequence=projet.numero_sequence,  # le numéro courant, sans « + 1 » : aucune opération créée
        instantane=projet.diagramme,  # éléments actifs, au format ChartDB (P1, RG-15)
    )
    await depots.historique.inscrire_evenement(
        "VERSION",
        {"id_version": str(id_version), "numero": numero, "nom": requete.nom},
        id_utilisateur,
        projet.id_projet,
    )
    return id_version, date_creation


async def creer_version(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    requete: VersionCreation,
) -> VersionCreee:
    """Fige l'état courant du schéma sous un nom (RG-17, RG-18, RG-19).

    Le projet doit avoir été chargé avec verrouiller=True (RG-16) : son diagramme est alors celui du numéro de
    séquence courant. Écrit une ligne dans version et un événement VERSION dans evenement_journal, sans toucher
    à projet, operation ni element_schema : une version est une étiquette, pas une opération (RG-16, RG-17).
    Cette fonction n'appelle pas commit() : `get_session_async` valide la transaction, une seule fois, à la fin.

    Lève 422 si le nom est déjà pris ou si la base refuse une valeur (caractère NUL, par exemple) ; tout est annulé.
    """
    try:
        await _verifier_nom_libre(
            depots,
            projet.id_projet,
            requete.nom,
        )  # dans le try : un NUL y lève aussi ValeurRefusee
        numero = await _prochain_numero(depots, projet.id_projet)
        id_version, date_creation = await _inserer_version(depots, projet, id_utilisateur, requete, numero)
    except (ContrainteViolee, ValeurRefusee) as erreur:
        await refuser_valeur_rejetee(depots, erreur, "Version refusée")  # valeur refusée par PostgreSQL (NUL)
        raise HTTPException(  # nom ou numéro pris entre-temps : uq_version_nom, uq_version_numero (RG-18)
            status_code=422,
            detail=f"Une version du projet porte déjà le nom {requete.nom!r} (RG-18).",
        ) from erreur
    return VersionCreee(
        id_version=id_version,
        id_projet=projet.id_projet,
        nature="NOMMEE",
        numero=numero,
        nom=requete.nom,
        description=requete.description,
        statut="BROUILLON",
        numero_sequence=projet.numero_sequence,
        date_creation=date_creation,
        id_auteur=id_utilisateur,
    )


async def version_automatique(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> dict:
    """Fige l'état courant dans une version automatique (RG-22) et la renvoie avec son instantané.

    Le projet doit avoir été chargé avec verrouiller=True (RG-16). Le même état n'est figé qu'une fois : la version
    automatique qui porte déjà ce numéro de séquence est reprise.
    """
    id_version = await depots.versions.automatique_a_l_etat(projet.id_projet, projet.numero_sequence)
    if id_version is None:
        id_version = await depots.versions.creer_automatique(
            id_projet=projet.id_projet,
            id_auteur=id_utilisateur,
            numero_sequence=projet.numero_sequence,
            instantane=projet.diagramme,
        )
    version = await depots.versions.lire(projet.id_projet, id_version)
    if version is None:
        raise RuntimeError("Version automatique introuvable juste après sa création.")
    return version


async def lister_versions(depots: Depots, id_projet: UUID) -> list[VersionResume]:
    """Liste toutes les versions du projet, nommées et automatiques, sans leur instantané (CU 3.2).

    Triées de la plus récente à la plus ancienne : numéro de séquence, puis date (§ 4.10.10). Liste vide si le
    projet n'a aucune version. La participation est contrôlée par l'appelant (EX-08). Ne lit pas la colonne
    instantane (environ 1 Mo par version) et n'écrit rien : la liste n'est pas inscrite au journal.
    """
    return [VersionResume(**ligne) for ligne in await depots.versions.lister(id_projet)]


async def consulter_version(
    depots: Depots,
    id_projet: UUID,
    id_version: UUID,
    id_utilisateur: UUID,
) -> VersionConsultee:
    """Lit une version et son instantané, et inscrit la consultation au journal d'activité (CU 3.2).

    La version est cherchée par son identifiant ET son projet : celle d'un autre projet répond 404, comme une
    version inexistante, sans révéler son existence (§ 4.10.10). La participation est contrôlée par l'appelant.
    L'instantané est lu tel quel (RG-17) ; le schéma courant, version, operation et projet ne sont pas écrits.
    Une seule écriture : un événement CONSULTATION dans evenement_journal. Cette fonction n'appelle pas commit() :
    `get_session_async` valide la transaction, une seule fois, à la fin. Si l'inscription échoue, tout est annulé.
    """
    version = await depots.versions.lire(id_projet, id_version)
    if version is None:
        raise HTTPException(status_code=404, detail="Version introuvable.")
    try:
        await depots.historique.inscrire_evenement(
            "CONSULTATION",
            {"id_version": str(id_version), "numero": version["numero"], "nom": version["nom"]},
            id_utilisateur,
            id_projet,
        )
    except ErreurBase:
        await depots.rollback()  # la lecture et sa trace forment une seule transaction : rien ne reste
        raise
    diagramme = version.pop("instantane")  # l'instantané devient le diagramme de la réponse (P1)
    return VersionConsultee(**version, diagramme=diagramme)
