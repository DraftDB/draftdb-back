"""Dépôt des scripts SQL générés (table `script_sql`)."""

# pylint: disable=too-few-public-methods

from datetime import datetime
from uuid import UUID

from sqlalchemy import insert

from app.modeles import ScriptSql
from app.repositories.base import Repository


class ScriptRepository(Repository):
    async def enregistrer_creation(  # pylint: disable=too-many-arguments
        self,
        *,
        id_version: UUID,
        id_auteur: UUID,
        dialecte: str,
        nom_fichier: str,
        contenu: str,
    ) -> tuple[UUID, datetime]:
        """Conserve un script de création (RG-22) ; renvoie (id_script, date_generation), fournis par la base."""
        ligne = (
            await self._db.execute(
                insert(ScriptSql)
                .values(
                    nature="CREATION",
                    dialecte=dialecte,
                    nom_fichier=nom_fichier,
                    contenu=contenu,
                    id_version_arrivee=id_version,
                    id_auteur=id_auteur,
                )
                .returning(ScriptSql.id_script, ScriptSql.date_generation),
            )
        ).one()
        return ligne.id_script, ligne.date_generation
