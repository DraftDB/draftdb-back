"""Dépôt des discussions (tables `discussion` et `message`, CU 2.8 à 2.11)."""

from datetime import datetime
from itertools import groupby
from operator import itemgetter
from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import aliased

from app.modeles import Colonne, Discussion, ElementSchema, Message, TableSchema, Utilisateur
from app.repositories.base import Repository

_CHAMPS_MESSAGE = ("id_message", "nature", "contenu", "date_envoi", "id_auteur", "auteur")
_CHAMPS_ELEMENT = ("nature", "nom", "nom_table", "supprime")


class DiscussionRepository(Repository):
    async def lister(
        self,
        id_projet: UUID,
        *,
        id_discussion: UUID | None = None,
        jusqu_au: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Discussions du projet (ou une seule), de la plus ancienne à la plus récente, avec leurs messages.

        `jusqu_au` écarte les messages postérieurs, et donc les fils ouverts après ; `statut` reste celui d'aujourd'hui.

        L'élément est donné même supprimé (RG-25), et l'auteur même s'il a quitté le projet (RG-07). Une seule requête,
        une ligne par message : ni requête par discussion, ni statut lu à un autre instant que les messages.
        """
        table_parente = aliased(TableSchema)
        requete = (
            select(
                Discussion.id_discussion,
                Discussion.id_element,
                Discussion.statut,
                Discussion.date_ouverture,
                ElementSchema.id_projet,
                ElementSchema.nature.label("element_nature"),
                func.coalesce(TableSchema.nom, Colonne.nom).label("element_nom"),
                table_parente.nom.label("element_nom_table"),
                ElementSchema.date_suppression.is_not(None).label("element_supprime"),
                Message.id_message,
                Message.nature,
                Message.contenu,
                Message.date_envoi,
                Message.id_auteur,
                Utilisateur.login.label("auteur"),
            )
            .select_from(Discussion)
            .join(ElementSchema, ElementSchema.id_element == Discussion.id_element)
            .outerjoin(TableSchema, TableSchema.id_element == Discussion.id_element)
            .outerjoin(Colonne, Colonne.id_element == Discussion.id_element)
            .outerjoin(table_parente, table_parente.id_element == Colonne.id_table)
            .join(Message, Message.id_discussion == Discussion.id_discussion)
            .join(Utilisateur, Utilisateur.id_utilisateur == Message.id_auteur)
            .where(ElementSchema.id_projet == id_projet)
            .order_by(Discussion.date_ouverture, Discussion.id_discussion, Message.date_envoi, Message.id_message)
        )
        if id_discussion is not None:
            requete = requete.where(Discussion.id_discussion == id_discussion)
        if jusqu_au is not None:
            requete = requete.where(Message.date_envoi <= jusqu_au)
        lignes = (await self._db.execute(requete)).mappings()
        discussions = []
        for _, groupe in groupby(lignes, key=itemgetter("id_discussion")):
            messages = list(groupe)
            fil = messages[0]
            discussions.append({
                **{cle: fil[cle] for cle in ("id_discussion", "id_projet", "id_element", "statut", "date_ouverture")},
                "element": {cle: fil[f"element_{cle}"] for cle in _CHAMPS_ELEMENT},
                "messages": [{cle: message[cle] for cle in _CHAMPS_MESSAGE} for message in messages],
            })
        return discussions

    async def ouvrir(self, id_element: str, id_auteur: UUID, contenu: str) -> UUID:
        """Crée le fil et son premier message à la même date (INSERT immédiats) ; renvoie son identifiant."""
        discussion = Discussion(id_element=id_element)
        self._db.add(discussion)
        await self._db.flush()  # INSERT … RETURNING : identifiant, statut et date sont des défauts de la table
        message = Message(
            nature="MESSAGE",
            contenu=contenu,
            id_discussion=discussion.id_discussion,
            id_auteur=id_auteur,
        )
        self._db.add(message)
        await self._db.flush()
        return discussion.id_discussion

    async def lire_statut(self, id_projet: UUID, id_discussion: UUID) -> str | None:
        """Statut du fil, ou None s'il n'existe pas dans ce projet. Verrouille sa ligne jusqu'à la fin de la requête.

        Répondre et clôturer en même temps passent donc l'un après l'autre : le second lit le statut laissé par le
        premier (RG-27). L'élément et le projet ne sont pas verrouillés.
        """
        return await self._db.scalar(
            select(Discussion.statut)
            .join(ElementSchema, ElementSchema.id_element == Discussion.id_element)
            .where(Discussion.id_discussion == id_discussion, ElementSchema.id_projet == id_projet)
            .with_for_update(of=Discussion),
        )

    async def ajouter_message(
        self,
        id_discussion: UUID,
        id_auteur: UUID,
        contenu: str | None,
        *,
        nature: str = "MESSAGE",
    ) -> None:
        """Ajoute un message au fil, dont la ligne doit être verrouillée (INSERT envoyé tout de suite).

        La date est celle de l'écriture : now() donnerait le début de la transaction, avant l'attente du verrou, et le
        message pourrait se ranger avant ceux qu'il suit.
        """
        await self._db.execute(
            insert(Message).values(
                nature=nature,
                contenu=contenu,
                date_envoi=func.clock_timestamp(),
                id_discussion=id_discussion,
                id_auteur=id_auteur,
            ),
        )

    async def changer_statut(self, id_discussion: UUID, statut: str) -> None:
        """OUVERTE ou REGLEE (UPDATE envoyé tout de suite)."""
        await self._db.execute(
            update(Discussion).where(Discussion.id_discussion == id_discussion).values(statut=statut),
        )
