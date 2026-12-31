"""Aides des tests de génération SQL (CU 3.6 et 3.7) : petits diagrammes ChartDB et exécution dans PostgreSQL."""

from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest

from app.config import get_settings


def colonne(id_, type_="int", nom=None, **extra) -> dict:
    return {
        "id": id_,
        "name": nom or id_,
        "type": {"id": type_, "name": type_},
        "primaryKey": False,
        "unique": False,
        "nullable": True,
        "increment": False,
        **extra,
    }


def cle(id_="id", type_="int", nom=None, **extra) -> dict:
    return colonne(id_, type_, nom, primaryKey=True, nullable=False, **extra)


def table(id_, *colonnes, nom=None, indexes=(), **extra) -> dict:
    return {"id": id_, "name": nom or id_, "isView": False, "fields": list(colonnes), "indexes": list(indexes), **extra}


def index(id_, *colonnes, nom=None, **extra) -> dict:
    return {"id": id_, "name": nom or id_, "unique": False, "fieldIds": list(colonnes), "isPrimaryKey": False, **extra}


def relation(id_, source, cible, cardinalites=("many", "one")) -> dict:
    """`source` et `cible` sont des couples (table, colonne)."""
    return {
        "id": id_,
        "name": id_,
        "sourceTableId": source[0],
        "sourceFieldId": source[1],
        "targetTableId": cible[0],
        "targetFieldId": cible[1],
        "sourceCardinality": cardinalites[0],
        "targetCardinality": cardinalites[1],
    }


def diagramme(*tables, relations=(), source="generic", types=()) -> dict:
    return {
        "databaseType": source,
        "tables": list(tables),
        "relationships": list(relations),
        "customTypes": list(types),
    }


def boutique() -> dict:
    """Un schéma complet : types variés, clé composite, cycle, index, valeurs par défaut, énumération, commentaires."""
    return diagramme(
        table(
            "t_client",
            cle("cl_id", "bigserial", "id"),
            colonne("cl_nom", "varchar", "nom", characterMaximumLength="100", nullable=False, default="l'inconnu"),
            colonne("cl_mail", "varchar", "Mail", unique=True),
            colonne("cl_cree", "timestamptz", "cree_le", default="now()", nullable=False),
            colonne("cl_actif", "boolean", "actif", default="true"),
            colonne("cl_statut", "statut", "statut", default="'nouveau'::statut"),
            colonne("cl_prefs", "jsonb", "prefs", default="'{}'::jsonb"),
            colonne("cl_parrain", "bigint", "parrain_id"),
            colonne("cl_favori", "uuid", "commande_favorite"),
            nom="client",
            comments="Clients de l'entreprise",
            indexes=[index("i_nom", "cl_nom", "cl_cree", nom="ix_client_nom"), index("i_p", "cl_prefs", type="gin")],
        ),
        table(
            "t_cmd",
            cle("cmd_id", "uuid", "id", default="gen_random_uuid()"),
            colonne("cmd_client", "bigint", "client_id", nullable=False),
            colonne("cmd_total", "numeric", "total", precision=10, scale=2, default="0", comments="TTC"),
            nom="order",
        ),
        table(
            "t_ligne",
            cle("li_cmd", "uuid", "commande_id"),
            cle("li_rang", "smallint", "rang"),
            colonne("li_note", "text", "note"),
            nom="ligne",
            schema="vente",
        ),
        relations=[
            relation("fk_parrain", ("t_client", "cl_parrain"), ("t_client", "cl_id")),
            relation("fk_favorite", ("t_client", "cl_favori"), ("t_cmd", "cmd_id")),
            relation("fk_cmd_client", ("t_client", "cl_id"), ("t_cmd", "cmd_client"), ("one", "many")),
            relation("fk_ligne_cmd", ("t_ligne", "li_cmd"), ("t_cmd", "cmd_id")),
        ],
        source="postgresql",
        types=[{"id": "ct", "name": "statut", "kind": "enum", "values": ["nouveau", "l'ancien"]}],
    )


@contextmanager
def base_vide():
    """Connexion psycopg à une base PostgreSQL neuve, supprimée à la fin : le script y est exécuté pour de vrai."""
    reglages = get_settings()
    acces = {
        "host": reglages.postgres_host,
        "port": reglages.postgres_port,
        "user": reglages.postgres_user,
        "password": reglages.postgres_password,
    }
    try:
        admin = psycopg.connect(**acces, dbname=reglages.postgres_db, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError:
        pytest.skip("Base PostgreSQL indisponible")
    nom = f"script_{uuid4().hex[:12]}"
    with admin:
        admin.execute(f'CREATE DATABASE "{nom}"')
        try:
            with psycopg.connect(**acces, dbname=nom, autocommit=True) as connexion:
                yield connexion
        finally:
            admin.execute(f'DROP DATABASE "{nom}" WITH (FORCE)')
