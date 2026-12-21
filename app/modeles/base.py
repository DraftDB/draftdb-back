"""Classe de base des modèles ORM (DRAFTDB-130).

Les modèles DÉCRIVENT les tables de db/01_schema.sql, qui reste la source de vérité : l'API ne crée jamais les
tables (ni create_all(), ni Alembic). Les contraintes CHECK et UNIQUE ne sont pas recopiées ici : la base les
applique. tests/test_modeles.py vérifie que chaque modèle correspond colonne par colonne à la vraie base.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

# none_as_null : un Python None est enregistré à NULL (SQL), pas en valeur JSON « null » (comme services/ecritures.py).
JSON_NUL = JSONB(none_as_null=True)


class Base(DeclarativeBase):  # pylint: disable=too-few-public-methods
    """Base commune : toutes les dates sont des TIMESTAMPTZ, tous les dictionnaires des JSONB."""

    # Attribut de configuration lu par SQLAlchemy, jamais modifié : un dict de classe est donc sans risque ici.
    type_annotation_map = {  # ruff: ignore[mutable-class-default]
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSON_NUL,
    }
