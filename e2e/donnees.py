"""Jeux de données et appels partagés par les tests e2e.

Les objets suivent le format JSON de ChartDB v1.20.1 (P1), décrit au § 4.4.5 et au § 5.5 du dossier
de conception. Les identifiants ChartDB viennent de la fixture ``i`` (25 caractères, propres au test).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx

Ids = Callable[[str], str]


def en_tete(id_utilisateur: UUID | str) -> dict[str, str]:
    """En-tête d'identification provisoire (X-User-Id)."""
    return {"X-User-Id": str(id_utilisateur)}


# ---------------------------------------------------------------------------------------------
# Objets ChartDB
# ---------------------------------------------------------------------------------------------


def colonne(id_: str, nom: str, type_: str = "int", **autres: Any) -> dict[str, Any]:
    c = {"id": id_, "name": nom, "type": {"id": type_, "name": type_}, "nullable": True}
    c.update(autres)
    return c


def cle(id_: str, nom: str = "id", type_: str = "int") -> dict[str, Any]:
    return colonne(id_, nom, type_, primaryKey=True, unique=True, nullable=False)


def index(id_: str, nom: str, *ids_colonnes: str, unique: bool = False, cle_primaire: bool = False) -> dict:
    return {"id": id_, "name": nom, "unique": unique, "fieldIds": list(ids_colonnes), "isPrimaryKey": cle_primaire}


def table(id_: str, nom: str, colonnes: list[dict], index_: list[dict] | None = None, **autres: Any) -> dict:
    t = {"id": id_, "name": nom, "x": 0, "y": 0, "isView": False, "fields": colonnes, "indexes": index_ or []}
    t.update(autres)
    return t


def table_commande(i: Ids, nom: str = "commande") -> dict:
    """Table A des cahiers de CU 2.1 : « commande », colonnes id (clé primaire), client_id et total, un index."""
    return table(
        i("t_cmd"),
        nom,
        [
            cle(i("c_cmd_id")),
            colonne(i("c_cmd_client"), "client_id", "int", nullable=False),
            colonne(i("c_cmd_total"), "total", "decimal", precision=10, scale=2),
        ],
        [index(i("i_cmd_client"), "ix_commande_client", i("c_cmd_client"))],
        x=300,
        y=40,
    )


def table_client(i: Ids) -> dict:
    """Table « client » : colonnes id (clé primaire), nom, email, dans cet ordre, et l'index de sa clé primaire."""
    return table(
        i("t_cli"),
        "client",
        [
            cle(i("c_cli_id")),
            colonne(i("c_cli_nom"), "nom", "varchar", characterMaximumLength="100", nullable=False),
            colonne(i("c_cli_email"), "email", "varchar", characterMaximumLength="255"),
        ],
        [index(i("i_cli_pk"), "client_pkey", i("c_cli_id"), unique=True, cle_primaire=True)],
        x=10,
        y=20,
    )


def relation_commande_client(i: Ids) -> dict:
    """Clé étrangère commande.client_id → client.id."""
    return {
        "id": i("r_cmd_cli"),
        "name": "fk_commande_client",
        "sourceTableId": i("t_cmd"),
        "sourceFieldId": i("c_cmd_client"),
        "targetTableId": i("t_cli"),
        "targetFieldId": i("c_cli_id"),
        "sourceCardinality": "many",
        "targetCardinality": "one",
    }


def diagramme_d1(i: Ids, *tables_en_plus: dict) -> dict:
    """Diagramme D1 des cahiers : « client » et « commande », une relation entre elles, des index."""
    return {
        "id": i("diag"),
        "name": "Boutique",
        "databaseType": "postgresql",
        "tables": [table_client(i), table_commande(i), *tables_en_plus],
        "relationships": [relation_commande_client(i)],
        "areas": [],
        "notes": [],
        "customTypes": [],
        "dependencies": [],
    }


def corps_import(diagramme: dict, confirme: bool = False, taille: int = 2048) -> dict:
    """Corps de la route d'import (§ 5.1.4) : fichier « dump.sql » PostgreSQL et un rapport d'une instruction non reprise."""
    return {
        "confirme_remplacement": confirme,
        "fichier": {"nom": "dump.sql", "dialecte": "postgresql", "taille_octets": taille},
        "diagramme": diagramme,
        "rapport": {"non_repris": [{"ligne": 42, "type": "INSERT", "raison": "instruction de données"}]},
    }


# ---------------------------------------------------------------------------------------------
# Appels (utilisés pour préparer un état ; chaque appel vérifie qu'il a réussi)
# ---------------------------------------------------------------------------------------------


def importer(api: httpx.Client, id_projet: UUID, utilisateur: UUID, diagramme: dict, confirme: bool = False) -> dict:
    r = api.post(f"/api/projets/{id_projet}/import", json=corps_import(diagramme, confirme), headers=en_tete(utilisateur))
    assert r.status_code == 201, f"Préparation : import refusé ({r.status_code}) : {r.text}"
    return r.json()


def ajouter_table(api: httpx.Client, id_projet: UUID, utilisateur: UUID, table_: dict) -> dict:
    r = api.post(f"/api/projets/{id_projet}/tables", json=table_, headers=en_tete(utilisateur))
    assert r.status_code == 201, f"Préparation : ajout de table refusé ({r.status_code}) : {r.text}"
    return r.json()


def supprimer_table(api: httpx.Client, id_projet: UUID, utilisateur: UUID, id_table: str) -> dict:
    r = api.delete(
        f"/api/projets/{id_projet}/tables/{id_table}",
        params={"confirme_suppression": True},
        headers=en_tete(utilisateur),
    )
    assert r.status_code == 200, f"Préparation : suppression refusée ({r.status_code}) : {r.text}"
    return r.json()


def ouvrir(api: httpx.Client, id_projet: UUID, utilisateur: UUID) -> dict:
    r = api.get(f"/api/projets/{id_projet}", headers=en_tete(utilisateur))
    assert r.status_code == 200, f"Ouverture du projet refusée ({r.status_code}) : {r.text}"
    return r.json()


def ids_de(liste: list) -> set[str]:
    """Identifiants d'une liste de liens (objets avec « id », ou identifiants bruts)."""
    return {x["id"] if isinstance(x, dict) else x for x in liste}
