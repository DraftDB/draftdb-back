"""Génération des scripts SQL (GenerateurSQL du dossier, § 3.3.5) : création (CU 3.7) et migration (CU 3.6).

Fonctions pures : un diagramme ChartDB en entrée, un script en sortie, sans base ni requête. Deux étapes :

1. `construction.construire` traduit le diagramme pour un SGBD : types, noms, clés, index, valeurs par défaut ;
2. `creation` écrit tout le schéma, `migration` ce qui sépare deux schémas construits.

Le même diagramme donne toujours le même texte.
"""

from app.generateur_sql.creation import creation
from app.generateur_sql.migration import migration
from app.generateur_sql.modele import Script

__all__ = ["Script", "creation", "migration"]
