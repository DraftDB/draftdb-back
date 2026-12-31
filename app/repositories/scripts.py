"""Dépôt des scripts SQL générés (table `script_sql`)."""

# pylint: disable=too-few-public-methods

from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, null

from app.modeles import ScriptSql
from app.repositories.base import Repository


class ScriptRepository(Repository):
    async def enregistrer(  # ruff: ignore[too-many-arguments]  # pylint: disable=too-many-arguments
        self,
        *,
        id_version_arrivee: UUID,
        id_auteur: UUID,
        dialecte: str,
        nom_fichier: str,
        contenu: str,
        id_version_depart: UUID | None = None,
        pertes: list[dict] | None = None,
    ) -> tuple[UUID, datetime]:
        """Conserve un script (RG-22) ; renvoie (id_script, date_generation), fournis par la base.

        Avec une version de départ, c'est une migration (RG-21) : ses pertes sont gardées, même s'il n'y en a aucune.
        """
        ligne = (
            await self._db.execute(
                insert(ScriptSql)
                .values(
                    nature="CREATION" if id_version_depart is None else "MIGRATION",
                    dialecte=dialecte,
                    nom_fichier=nom_fichier,
                    contenu=contenu,
                    id_version_depart=id_version_depart,
                    id_version_arrivee=id_version_arrivee,
                    pertes_signalees=null() if pertes is None else pertes,
                    id_auteur=id_auteur,
                )
                .returning(ScriptSql.id_script, ScriptSql.date_generation),
            )
        ).one()
        return ligne.id_script, ligne.date_generation
