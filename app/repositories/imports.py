"""Dépôt des imports de dump (table `import_dump`)."""

# pylint: disable=too-few-public-methods

from uuid import UUID

from sqlalchemy import insert

from app.modeles import ImportDump
from app.repositories.base import Repository


class ImportRepository(Repository):
    async def enregistrer(  # ruff: ignore[too-many-arguments]  # pylint: disable=too-many-arguments
        self,
        *,
        id_projet: UUID,
        id_auteur: UUID,
        nom_fichier: str,
        dialecte: str,
        taille_octets: int,
        nb_elements_crees: int,
        rapport: dict,
    ) -> UUID:
        """RG-24 : seules les caractéristiques du fichier et le rapport sont enregistrés, jamais le contenu du dump.

        Renvoie l'identifiant de l'import, fourni par la base.
        """
        return (
            await self._db.execute(
                insert(ImportDump)
                .values(
                    nom_fichier=nom_fichier,
                    dialecte=dialecte,
                    taille_octets=taille_octets,
                    nb_elements_crees=nb_elements_crees,
                    rapport=rapport,
                    id_projet=id_projet,
                    id_auteur=id_auteur,
                )
                .returning(ImportDump.id_import),
            )
        ).scalar_one()
