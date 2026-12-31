"""Scripts SQL à livrer : migration (CU 3.6) et export du schéma (CU 3.7).

Le texte est produit par app/generateur_sql, sans base.
"""

import re
import unicodedata
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException

from app.generateur_sql import Script, creation, migration
from app.repositories import Depots
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.scripts import Dialecte, ExportDemande, MigrationDemande, ScriptGenere
from app.services.coherence import verifier_schema
from app.services.versions import version_automatique

LONGUEUR_MAX_NOM = 80


def _pour_fichier(nom: str) -> str:
    """Nom sans accent, espace ni caractère spécial : « École 2 » donne « ecole-2 »."""
    ascii_ = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_)[:LONGUEUR_MAX_NOM].strip("-") or "projet"


def _repere(version: dict) -> str:
    """« v3 » pour une version nommée, « etat-12 » (numéro de séquence) pour une version automatique."""
    return f"v{version['numero']}" if version["numero"] else f"etat-{version['numero_sequence']}"


def _titre(version: dict) -> str:
    if version["numero"]:
        return f"version {version['numero']} ({version['nom']})"
    return f"version automatique, état n° {version['numero_sequence']}"


def _exiger_coherent(diagramme: dict, message: str) -> None:
    """422 pour un schéma dont le script échouerait : les erreurs de la vérification (CU 2.5) le disent."""
    erreurs = verifier_schema(diagramme).erreurs
    if erreurs:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "SCHEMA_INCOHERENT",
                "message": message,
                "erreurs": [erreur.model_dump() for erreur in erreurs],
            },
        )


def _exiger_exportable(diagramme: dict) -> None:
    """422 pour un schéma vide ou incohérent."""
    if not diagramme["tables"]:
        raise HTTPException(
            status_code=422,
            detail={"code": "SCHEMA_VIDE", "message": "Le schéma n'a aucune table : il n'y a rien à exporter."},
        )
    _exiger_coherent(diagramme, "Le script SQL échouerait : corriger d'abord les erreurs du schéma.")


async def _version_a_exporter(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    id_version: UUID | None,
) -> dict:
    """La version demandée, ou celle qui fige l'état courant (RG-22), une fois son schéma jugé exportable."""
    if id_version is None:
        _exiger_exportable(projet.diagramme)
        return await version_automatique(depots, projet, id_utilisateur)
    version = await _lire_version(depots, projet.id_projet, id_version)
    _exiger_exportable(version["instantane"])
    return version


async def _lire_version(depots: Depots, id_projet: UUID, id_version: UUID) -> dict:
    version = await depots.versions.lire(id_projet, id_version)
    if version is None:
        raise HTTPException(status_code=404, detail="Version introuvable.")
    return version


async def _conserver(  # ruff: ignore[too-many-arguments]  # pylint: disable=too-many-arguments
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    dialecte: Dialecte,
    script: Script,
    *,
    arrivee: dict,
    depart: dict | None = None,
) -> ScriptGenere:
    """Enregistre le script et l'inscrit au journal (RG-22, RG-30). Avec une version de départ, c'est une migration."""
    id_depart = depart["id_version"] if depart else None
    reperes = "-".join(_repere(version) for version in (depart, arrivee) if version)
    horodatage = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    nom_fichier = f"{_pour_fichier(projet.nom)}_{reperes}_{dialecte}_{horodatage}.sql"

    id_script, date_generation = await depots.scripts.enregistrer(
        id_version_depart=id_depart,
        id_version_arrivee=arrivee["id_version"],
        id_auteur=id_utilisateur,
        dialecte=dialecte,
        nom_fichier=nom_fichier,
        contenu=script.contenu,
        pertes=[perte.model_dump() for perte in script.pertes] if depart else None,
    )
    details = {
        "id_script": str(id_script),
        "id_version": str(arrivee["id_version"]),
        "dialecte": dialecte,
        "nom_fichier": nom_fichier,
    }
    if depart:
        details["id_version_depart"] = str(id_depart)
    await depots.historique.inscrire_evenement("EXPORT", details, id_utilisateur, projet.id_projet)
    return ScriptGenere(
        id_script=id_script,
        nature="MIGRATION" if depart else "CREATION",
        dialecte=dialecte,
        nom_fichier=nom_fichier,
        contenu=script.contenu,
        date_generation=date_generation,
        id_version_depart=id_depart,
        id_version_arrivee=arrivee["id_version"],
        pertes=script.pertes,
        avertissements=script.avertissements,
    )


async def exporter_schema(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    demande: ExportDemande,
) -> ScriptGenere:
    """Produit le script de création d'une version, le conserve et l'inscrit au journal (RG-21, RG-22, RG-30).

    Le projet est verrouillé et son responsable contrôlé par l'appelant. Le schéma n'est pas modifié : aucune opération.
    """
    version = await _version_a_exporter(depots, projet, id_utilisateur, demande.id_version)
    script = creation(version["instantane"], demande.dialecte, f"{projet.nom}, {_titre(version)}")
    return await _conserver(depots, projet, id_utilisateur, demande.dialecte, script, arrivee=version)


async def migrer_schema(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    demande: MigrationDemande,
) -> ScriptGenere:
    """Produit le script qui mène d'une version à une version approuvée (CU 3.6, RG-21, EX-15).

    Les opérations destructrices sont renvoyées en 409, sans rien écrire, tant qu'elles ne sont pas confirmées (EX-04).
    """
    if demande.id_version_depart == demande.id_version_arrivee:
        raise HTTPException(
            status_code=422,
            detail={"code": "VERSIONS_IDENTIQUES", "message": "Choisir deux versions différentes."},
        )
    depart = await _lire_version(depots, projet.id_projet, demande.id_version_depart)
    arrivee = await _lire_version(depots, projet.id_projet, demande.id_version_arrivee)
    if arrivee["statut"] != "APPROUVEE":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "VERSION_NON_APPROUVEE",
                "message": "Seule une version approuvée peut être migrée : celle d'arrivée ne l'est pas.",
            },
        )
    for version in (depart, arrivee):
        message = f"Le script SQL échouerait : le schéma de la {_titre(version)} contient des erreurs."
        _exiger_coherent(version["instantane"], message)
    titre = f"{projet.nom}, migration de la {_titre(depart)} à la {_titre(arrivee)}"
    script = migration(depart["instantane"], arrivee["instantane"], demande.dialecte, titre)
    if script.pertes and not demande.pertes_confirmees:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PERTES_A_CONFIRMER",
                "message": "Ce script supprime ou réduit des données : confirmer pour le produire.",
                "pertes": [perte.model_dump() for perte in script.pertes],
            },
        )
    return await _conserver(
        depots,
        projet,
        id_utilisateur,
        demande.dialecte,
        script,
        arrivee=arrivee,
        depart=depart,
    )
