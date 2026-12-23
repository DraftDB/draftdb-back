"""Concordance entre les modèles ORM (app/modeles) et la vraie base créée par db/01_schema.sql (DRAFTDB-130).

db/01_schema.sql est la source de vérité : si quelqu'un y change une table sans mettre à jour son modèle (ou
l'inverse), ces tests échouent et disent quelle table et quelle colonne divergent.
On compare, table par table : les colonnes, leur type PostgreSQL, leur nullabilité, la présence d'un défaut
côté base, la clé primaire et les clés étrangères (avec ON DELETE). Les CHECK et UNIQUE restent dans le SQL.
"""

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.modeles import Base

pytestmark = pytest.mark.integration

PG = postgresql.dialect()
TABLES_DU_SCHEMA = 19  # db/01_schema.sql, 5 domaines


@pytest.fixture
def inspecteur():
    """L'inspecteur de SQLAlchemy est synchrone : il lit le catalogue par une connexion psycopg à part (lecture seule)."""
    try:
        engine = create_engine(get_settings().database_url)
        connexion = engine.connect()
    except (OperationalError, ValidationError):
        pytest.skip("Base PostgreSQL indisponible : lancer docker compose up -d et créer le .env")
    yield inspect(connexion)
    connexion.close()
    engine.dispose()


def _type_pg(type_sql) -> str:
    """Type tel que PostgreSQL l'écrit : VARCHAR(50), TIMESTAMP WITH TIME ZONE, NUMERIC(8, 2)…"""
    return type_sql.compile(dialect=PG)


def test_un_modele_par_table_de_la_base(inspecteur):
    en_base = set(inspecteur.get_table_names())
    modeles = set(Base.metadata.tables)
    assert len(modeles) == TABLES_DU_SCHEMA
    assert modeles == en_base, f"sans modèle : {en_base - modeles} ; sans table : {modeles - en_base}"


@pytest.mark.parametrize("nom_table", sorted(Base.metadata.tables))
def test_colonnes_identiques(inspecteur, nom_table):
    modele = Base.metadata.tables[nom_table]
    en_base = {c["name"]: c for c in inspecteur.get_columns(nom_table)}
    assert list(modele.columns.keys()) == list(en_base), "mêmes colonnes, dans le même ordre"
    for colonne in modele.columns:
        reelle = en_base[colonne.name]
        lieu = f"{nom_table}.{colonne.name}"
        assert _type_pg(colonne.type) == _type_pg(reelle["type"]), f"type de {lieu}"
        assert colonne.nullable == reelle["nullable"], f"nullabilité de {lieu}"
        assert (colonne.server_default is not None) == (reelle["default"] is not None), f"défaut de {lieu}"


@pytest.mark.parametrize("nom_table", sorted(Base.metadata.tables))
def test_cles_identiques(inspecteur, nom_table):
    modele = Base.metadata.tables[nom_table]
    assert [c.name for c in modele.primary_key.columns] == inspecteur.get_pk_constraint(nom_table)[
        "constrained_columns"
    ], f"clé primaire de {nom_table}"
    cles_modele = {
        (tuple(e.parent.name for e in cle.elements), cle.referred_table.name, cle.ondelete)
        for cle in modele.foreign_key_constraints
    }
    cles_base = {
        (tuple(cle["constrained_columns"]), cle["referred_table"], cle["options"].get("ondelete"))
        for cle in inspecteur.get_foreign_keys(nom_table)
    }
    assert cles_modele == cles_base, f"clés étrangères de {nom_table}"
