"""Dépôt de l'historique : opérations numérotées (RG-16) et journal d'activité."""

from uuid import UUID

from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modeles import EvenementJournal, Operation, Projet
from app.repositories.base import Repository


class HistoriqueRepository(Repository):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)
        # Opérations écrites par la requête, à diffuser après sa validation (app/diffusion.py).
        self.operations: list[dict] = []

    def _noter_operation(self, id_auteur: UUID, numero_sequence: int, details: dict, *, recharger: bool) -> None:
        self.operations.append(
            {
                "numero_sequence": numero_sequence,
                "cible": details["cible"],
                "action": details["action"],
                "id_entite": details.get("id_entite"),
                "id_auteur": id_auteur,
                "apres": details.get("apres"),
                "recharger": recharger,
            },
        )

    async def inscrire_operation(self, id_projet: UUID, id_auteur: UUID, numero_sequence: int, details: dict) -> None:
        """RG-16 : numéro de séquence écrit dans `projet` et dans `operation`, dans la même transaction.

        `details` : `cible`, `action` et `id_entite` de l'opération, avec `avant` et/ou `apres` (état au format
        ChartDB, P1) ; une clé absente est enregistrée à NULL. Le projet doit avoir été chargé avec verrou.
        `restauree` (ajout d'une table) signale aux clients que l'état complet n'est pas dans `apres`.
        Les deux écritures passent par execute() : elles partent tout de suite, dans le try de l'appelant.
        """
        await self._db.execute(
            update(Projet).where(Projet.id_projet == id_projet).values(numero_sequence=numero_sequence),
        )
        # Les colonnes JSONB des modèles ont none_as_null : un état absent (None) est un NULL SQL, pas un JSON « null ».
        await self._db.execute(
            insert(Operation).values(
                numero_sequence=numero_sequence,
                cible=details["cible"],
                action=details["action"],
                id_entite=details["id_entite"],
                donnees_avant=details.get("avant"),
                donnees_apres=details.get("apres"),
                id_projet=id_projet,
                id_auteur=id_auteur,
            ),
        )
        # Restaurer une table fait aussi réapparaître ses relations, absentes de l'opération : recharger.
        self._noter_operation(id_auteur, numero_sequence, details, recharger=details.get("restauree", False))

    async def inscrire_operation_import(
        self,
        id_projet: UUID,
        id_auteur: UUID,
        numero_sequence: int,
        resume: dict,
    ) -> None:
        """Opération « import » du projet (CU 1.5) : seul le résumé des éléments créés est conservé (RG-24).

        Le numéro de séquence du projet est mis à jour à part, par `ProjetRepository.remplacer_apres_import`.
        L'INSERT part tout de suite (flush) : un refus de la base remonte chez l'appelant, dans son try.
        """
        self._db.add(
            Operation(
                numero_sequence=numero_sequence,
                cible="projet",
                action="import",
                donnees_apres=resume,
                id_projet=id_projet,
                id_auteur=id_auteur,
            ),
        )
        await self._db.flush()
        details = {"cible": "projet", "action": "import", "apres": resume}
        self._noter_operation(id_auteur, numero_sequence, details, recharger=True)

    async def inscrire_evenement(
        self,
        nature: str,
        details: dict,
        id_utilisateur: UUID | None,
        id_projet: UUID | None = None,
    ) -> None:
        """Ajoute un événement au journal d'activité (CREATION_PROJET, CREATION_COMPTE, VERSION, IMPORT, CONSULTATION…).

        `id_projet` est omis pour un événement qui ne concerne aucun projet (CREATION_COMPTE) ;
        `id_utilisateur` vaut None pour un échec de connexion sur un login inconnu (CONNEXION_ECHOUEE).

        L'INSERT part tout de suite (flush) : un refus de la base remonte chez l'appelant, dans son try.
        """
        self._db.add(
            EvenementJournal(nature=nature, details=details, id_utilisateur=id_utilisateur, id_projet=id_projet),
        )
        await self._db.flush()
