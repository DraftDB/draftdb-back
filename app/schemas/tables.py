"""Ajout d'une table (CU 2.1, DRAFTDB-42) : requête et réponse de POST /api/projets/{id_projet}/tables."""

from pydantic import BaseModel

from app.schemas.chartdb import DBTable

__all__ = ["TableAjout", "TableSupprimee"]


class TableAjout(DBTable):
    """Une table au format ChartDB (P1), dont les règles internes sont contrôlées avant toute écriture.

    Les règles qui se voient dans la table elle-même (noms, RG-10 entre colonnes, RG-12, RG-14) sont celles de
    DBTable, communes avec l'import. Ce qui dépend de la base (nom de table libre dans le projet, types admis
    selon le dialecte du projet, identifiants déjà utilisés ou à restaurer) est contrôlé par le service.
    """


class TableSupprimee(BaseModel):
    """Réponse de DELETE /api/projets/{id_projet}/tables/{id_table} quand la suppression est faite (CU 2.3)."""

    id_table: str
    numero_sequence: int
