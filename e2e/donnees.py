"""Jeux de données et appels partagés par les tests e2e.

Les objets suivent le format JSON de ChartDB v1.20.1 (P1), décrit au § 4.4.5 et au § 5.5 du dossier
de conception. Les identifiants ChartDB viennent de la fixture ``i`` (25 caractères, propres au test).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import httpx
import jwt
from websockets.sync.client import connect

Ids = Callable[[str], str]


# JWT d'accès des comptes créés pendant la session, par identifiant (rempli par `Base.creer_utilisateur`).
JETONS: dict[UUID, str] = {}


def jeton_de(id_utilisateur: UUID | str) -> str:
    """JWT d'accès reçu à l'inscription du compte.

    Pour un identifiant sans compte, un JWT bien formé mais signé avec un autre secret : le serveur doit le refuser.
    """
    jeton = JETONS.get(UUID(str(id_utilisateur)))
    if jeton is None:
        revendications = {"sub": str(id_utilisateur), "sid": str(id_utilisateur), "iat": 0, "exp": 4102444800}
        jeton = jwt.encode(revendications, "secret-inconnu-du-serveur-0123456789", algorithm="HS256")
    return jeton


def en_tete(id_utilisateur: UUID | str) -> dict[str, str]:
    """En-tête d'identification des routes HTTP."""
    return {"Authorization": f"Bearer {jeton_de(id_utilisateur)}"}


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


# ---------------------------------------------------------------------------------------------
# Jeu de données P1 des cahiers de recette du sprint 2 (CU 2.2, 2.4, 3.1)
# ---------------------------------------------------------------------------------------------


def _cle_composite(id_: str, nom: str, type_: str = "int") -> dict[str, Any]:
    """Colonne d'une clé primaire COMPOSITE : clé primaire, non nullable, mais pas unique à elle seule.

    Distincte de ``cle`` : RG-13 refuse une colonne de clé primaire composite comme cible d'une relation
    (elle n'est pas unique seule). Mettre ``unique`` à vrai ici ferait passer ce refus inaperçu.
    """
    return colonne(id_, nom, type_, primaryKey=True, unique=False, nullable=False)


def table_p1_clients(i: Ids) -> dict:
    """P1 · « clients » : id_client (clé primaire int), nom (varchar(50)), email (varchar(100) unique)."""
    return table(
        i("p_cli"),
        "clients",
        [
            cle(i("c_cli_id"), "id_client"),
            colonne(i("c_cli_nom"), "nom", "varchar", characterMaximumLength="50"),
            colonne(i("c_cli_mail"), "email", "varchar", characterMaximumLength="100", unique=True),
        ],
        x=10,
        y=20,
    )


def table_p1_commandes(i: Ids) -> dict:
    """P1 · « commandes » : id_commande (clé primaire), id_client, date_commande, montant, index idx_commandes_date."""
    return table(
        i("p_cmd"),
        "commandes",
        [
            cle(i("c_cmd_id"), "id_commande"),
            colonne(i("c_cmd_cli"), "id_client", "int"),
            colonne(i("c_cmd_date"), "date_commande", "date"),
            colonne(i("c_cmd_mnt"), "montant", "decimal", precision=10, scale=2),
        ],
        [index(i("x_cmd_date"), "idx_commandes_date", i("c_cmd_date"))],
        x=300,
        y=20,
    )


def table_p1_produits(i: Ids) -> dict:
    """P1 · « produits » : id_produit (clé primaire), libelle (varchar(100))."""
    return table(
        i("p_prd"),
        "produits",
        [cle(i("c_prd_id"), "id_produit"), colonne(i("c_prd_lib"), "libelle", "varchar", characterMaximumLength="100")],
        x=600,
        y=20,
    )


def table_p1_lignes(i: Ids) -> dict:
    """P1 · « lignes_commande » : clé primaire COMPOSITE (id_commande, id_produit), quantite."""
    return table(
        i("p_lig"),
        "lignes_commande",
        [
            _cle_composite(i("c_lig_cmd"), "id_commande"),
            _cle_composite(i("c_lig_prd"), "id_produit"),
            colonne(i("c_lig_qte"), "quantite", "int"),
        ],
        x=600,
        y=240,
    )


def table_p1_categories(i: Ids) -> dict:
    """P1 · « categories » : id_categorie (clé primaire), id_parent (hiérarchie, relation réflexive)."""
    return table(
        i("p_cat"),
        "categories",
        [cle(i("c_cat_id"), "id_categorie"), colonne(i("c_cat_par"), "id_parent", "int")],
        x=10,
        y=240,
    )


def relation_p1_commandes_clients(i: Ids) -> dict:
    """P1 · « fk_commandes_clients » : commandes.id_client (many) vers clients.id_client (one)."""
    return {
        "id": i("r_cmd_cli"),
        "name": "fk_commandes_clients",
        "sourceTableId": i("p_cmd"),
        "sourceFieldId": i("c_cmd_cli"),
        "targetTableId": i("p_cli"),
        "targetFieldId": i("c_cli_id"),
        "sourceCardinality": "many",
        "targetCardinality": "one",
    }


def diagramme_p1(i: Ids) -> dict:
    """Jeu de données P1 des cahiers du sprint 2 (contexte de recette, § 4).

    Cinq tables (clients, commandes, produits, lignes_commande, categories), la relation
    fk_commandes_clients et l'index idx_commandes_date. Il est monté par la route d'import (CU 1.5),
    seule route capable de créer plusieurs tables et une relation d'un coup.
    """
    return {
        "id": i("p_diag"),
        "name": "P1",
        "databaseType": "postgresql",
        "tables": [
            table_p1_clients(i),
            table_p1_commandes(i),
            table_p1_produits(i),
            table_p1_lignes(i),
            table_p1_categories(i),
        ],
        "relationships": [relation_p1_commandes_clients(i)],
        "areas": [],
        "notes": [],
        "customTypes": [],
        "dependencies": [],
    }


def relation(
    id_: str,
    nom: str,
    source: tuple[str, str],
    cible: tuple[str, str],
    cardinalite_source: str = "many",
    cardinalite_cible: str = "one",
) -> dict[str, Any]:
    """Objet DBRelationship : ``source`` et ``cible`` sont des couples (id de table, id de colonne).

    La source porte la clé étrangère, la cible est la colonne référencée (dossier, § 4.7.4).
    """
    return {
        "id": id_,
        "name": nom,
        "sourceTableId": source[0],
        "sourceFieldId": source[1],
        "targetTableId": cible[0],
        "targetFieldId": cible[1],
        "sourceCardinality": cardinalite_source,
        "targetCardinality": cardinalite_cible,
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


def ajouter_relation(api: httpx.Client, id_projet: UUID, utilisateur: UUID, relation_: dict) -> dict:
    r = api.post(f"/api/projets/{id_projet}/relations", json=relation_, headers=en_tete(utilisateur))
    assert r.status_code == 201, f"Préparation : ajout de relation refusé ({r.status_code}) : {r.text}"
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


def en_meme_temps(url_serveur: str, appels: list[Callable[[httpx.Client], httpx.Response]]) -> list[httpx.Response]:
    """Lance les appels au même instant : un fil et un client HTTP par appel, démarrés par une barrière.

    Sert aux tests de concurrence réelle (verrou du projet, RG-16, P2). Chaque appel reçoit son client.
    Les réponses sont rendues dans l'ordre des appels.
    """
    barriere = threading.Barrier(len(appels))
    resultats: list[httpx.Response | None] = [None] * len(appels)

    def travailler(rang: int, appel: Callable[[httpx.Client], httpx.Response]) -> None:
        with httpx.Client(base_url=url_serveur, timeout=30) as client:
            barriere.wait(timeout=10)
            resultats[rang] = appel(client)

    fils = [threading.Thread(target=travailler, args=(rang, appel)) for rang, appel in enumerate(appels)]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join(timeout=60)
    assert all(r is not None for r in resultats), "Un des appels n'a pas répondu"
    return resultats  # type: ignore[return-value]


def ids_de(liste: list) -> set[str]:
    """Identifiants d'une liste de liens (objets avec « id », ou identifiants bruts)."""
    return {x["id"] if isinstance(x, dict) else x for x in liste}


# ---------------------------------------------------------------------------------------------
# Canal temps réel
# ---------------------------------------------------------------------------------------------

DELAI_S = 10


@contextmanager
def canal(base_url, id_projet, id_utilisateur=None):
    """Ouvre le canal ; envoie le message `auth` si un utilisateur est donné."""
    url = f"{base_url.replace('http', 'ws', 1)}/api/projets/{id_projet}/temps-reel"
    # max_queue=None : un client qui ne lit pas tout doit quand même voir la réponse à sa fermeture
    with connect(url, open_timeout=DELAI_S, close_timeout=2, max_queue=None) as socket:
        if id_utilisateur is not None:
            socket.send(json.dumps({"type": "auth", "jeton_acces": jeton_de(id_utilisateur)}))
        yield socket


def recevoir(socket) -> dict:
    return json.loads(socket.recv(timeout=DELAI_S))


@contextmanager
def deux_canaux(base_url, id_projet, premier, second):
    """Deux participants connectés, dans cet ordre ; les messages d'arrivée sont déjà consommés.

    Rend (canal du premier, son `auth_ok`, canal du second). Le second n'est ouvert qu'une fois le premier accueilli :
    sinon le serveur peut les traiter dans un ordre ou dans l'autre.
    """
    with canal(base_url, id_projet, premier) as a:
        accueil = recevoir(a)
        assert accueil["type"] == "auth_ok", accueil
        with canal(base_url, id_projet, second) as b:
            assert recevoir(b)["type"] == "auth_ok"
            assert recevoir(a)["type"] == "connexion_ouverte"
            yield a, accueil, b
