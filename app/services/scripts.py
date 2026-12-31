"""Scripts SQL à livrer : export du schéma (CU 3.7). Le texte est produit par app/generateur_sql, sans base."""

import re
import unicodedata
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException

from app.generateur_sql import creation
from app.repositories import Depots
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.scripts import ExportDemande, ScriptGenere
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
    return f"état n° {version['numero_sequence']}"


def _exiger_exportable(diagramme: dict) -> None:
    """422 pour un schéma vide, ou dont le script échouerait : les erreurs de la vérification (CU 2.5) le disent."""
    if not diagramme["tables"]:
        raise HTTPException(
            status_code=422,
            detail={"code": "SCHEMA_VIDE", "message": "Le schéma n'a aucune table : il n'y a rien à exporter."},
        )
    erreurs = verifier_schema(diagramme).erreurs
    if erreurs:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "SCHEMA_INCOHERENT",
                "message": "Le script SQL échouerait : corriger d'abord les erreurs du schéma.",
                "erreurs": [erreur.model_dump() for erreur in erreurs],
            },
        )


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
    version = await depots.versions.lire(projet.id_projet, id_version)
    if version is None:
        raise HTTPException(status_code=404, detail="Version introuvable.")
    _exiger_exportable(version["instantane"])
    return version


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
    horodatage = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    nom_fichier = f"{_pour_fichier(projet.nom)}_{_repere(version)}_{demande.dialecte}_{horodatage}.sql"

    id_script, date_generation = await depots.scripts.enregistrer_creation(
        id_version=version["id_version"],
        id_auteur=id_utilisateur,
        dialecte=demande.dialecte,
        nom_fichier=nom_fichier,
        contenu=script.contenu,
    )
    await depots.historique.inscrire_evenement(
        "EXPORT",
        {
            "id_script": str(id_script),
            "id_version": str(version["id_version"]),
            "dialecte": demande.dialecte,
            "nom_fichier": nom_fichier,
        },
        id_utilisateur,
        projet.id_projet,
    )
    return ScriptGenere(
        id_script=id_script,
        nature="CREATION",
        dialecte=demande.dialecte,
        nom_fichier=nom_fichier,
        contenu=script.contenu,
        date_generation=date_generation,
        id_version_depart=None,
        id_version_arrivee=version["id_version"],
        pertes=[],
        avertissements=script.avertissements,
    )
