"""Modèles ORM SQLAlchemy des 19 tables de db/01_schema.sql (DRAFTDB-130).

Ils décrivent les tables existantes sans les créer : db/01_schema.sql reste la source de vérité.
Importer depuis ce paquet (`from app.modeles import Version`) enregistre les 19 modèles dans Base.metadata.
"""

from app.modeles.base import Base
from app.modeles.collaboration import Discussion, Message, PriseDeMain
from app.modeles.comptes import EvenementJournal, Participation, Projet, SessionUtilisateur, Utilisateur
from app.modeles.historique import Decision, Operation, Version
from app.modeles.livraison import ImportDump, ScriptSql
from app.modeles.structure import Colonne, ColonneIndex, ElementSchema, IndexSchema, Relation, TableSchema

__all__ = [
    "Base",
    "Colonne",
    "ColonneIndex",
    "Decision",
    "Discussion",
    "ElementSchema",
    "EvenementJournal",
    "ImportDump",
    "IndexSchema",
    "Message",
    "Operation",
    "Participation",
    "PriseDeMain",
    "Projet",
    "Relation",
    "ScriptSql",
    "SessionUtilisateur",
    "TableSchema",
    "Utilisateur",
    "Version",
]
