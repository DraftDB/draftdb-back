"""Tests de la modification d'une table (CU 2.2, PATCH …/tables/{id_table}) contre la vraie base PostgreSQL."""

from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.modification_table import ModificationTable
from tests.conftest import en_tete, i

pytestmark = pytest.mark.integration


def table_client() -> dict:
    """Table « client » : 3 colonnes (id clé primaire, nom non nullable, email nullable) et 2 index (clé primaire, index sur nom)."""
    return {
        "id": i("t_client"),
        "name": "client",
        "fields": [
            {"id": i("c_id"), "name": "id", "type": {"id": "integer"}, "primaryKey": True, "nullable": False},
            {
                "id": i("c_nom"),
                "name": "nom",
                "type": {"id": "varchar"},
                "nullable": False,
                "characterMaximumLength": "100",
            },
            {"id": i("c_email"), "name": "email", "type": {"id": "varchar"}, "nullable": True},
        ],
        "indexes": [
            {"id": i("i_pk"), "name": "client_pkey", "unique": True, "fieldIds": [i("c_id")], "isPrimaryKey": True},
            {"id": i("i_nom"), "name": "idx_client_nom", "fieldIds": [i("c_nom")]},
        ],
    }


def table_commande() -> dict:
    """Table « commande » : une clé primaire et une colonne client_id, destinée à porter la clé étrangère vers client."""
    return {
        "id": i("t_cmd"),
        "name": "commande",
        "fields": [
            {"id": i("c_cmd_id"), "name": "id", "type": {"id": "integer"}, "primaryKey": True, "nullable": False},
            {"id": i("c_cmd_client"), "name": "client_id", "type": {"id": "integer"}, "nullable": False},
        ],
    }


async def _ajouter(client, monde, table, projet=None):
    """Ajoute une table par la route de CU 2.1 (prépare le test). Les données de départ sont validées à la fin de la requête, dans la transaction du test."""
    r = await client.post(
        f"/api/projets/{projet or monde['projet']}/tables", json=table, headers=en_tete(monde["responsable"])
    )
    assert r.status_code == 201, r.text


async def _patch(client, monde, id_table, corps, utilisateur="responsable", projet=None):
    """Appelle PATCH …/tables/{id_table} avec l'utilisateur et le projet donnés (le responsable du projet « monde » par défaut)."""
    return await client.patch(
        f"/api/projets/{projet or monde['projet']}/tables/{id_table}", json=corps, headers=en_tete(monde[utilisateur])
    )


async def _client(client, monde, corps, id_table=None):
    """Raccourci : applique un changement à la table « client » (ou à la table indiquée) en tant que concepteur."""
    return await _patch(client, monde, id_table or i("t_client"), corps)


async def _relier(db, id_rel="r_fk"):
    """Crée directement en base une clé étrangère commande.client_id -> client.id (aucune route ne la crée avant CU 2.4)."""
    await db.execute(
        text("""INSERT INTO relation (id_relation, nom, cardinalite_source, cardinalite_cible, id_colonne_source, id_colonne_cible)
                       VALUES (:i, 'fk_commande_client', 'many', 'one', :s, :c)"""),
        {"i": i(id_rel), "s": i("c_cmd_client"), "c": i("c_id")},
    )


async def _un(db, sql, **p):
    """Exécute une requête SQL et renvoie sa valeur unique : sert à vérifier l'état réel de la base."""
    return (await db.execute(text(sql), p)).scalar_one()


async def _sequence(db, monde):
    """Numéro de séquence courant du projet (RG-16)."""
    return await _un(db, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=monde["projet"])


async def _operations(db, monde):
    """Opérations du projet, dans l'ordre de leur numéro de séquence (l'historique, RG-16)."""
    return (
        (
            await db.execute(
                text("SELECT * FROM operation WHERE id_projet = :p ORDER BY numero_sequence"), {"p": monde["projet"]}
            )
        )
        .mappings()
        .all()
    )


def _champ(table: dict, id_colonne: str) -> dict:
    """Colonne d'une table au format ChartDB, retrouvée par son identifiant."""
    return next(f for f in table["fields"] if f["id"] == id_colonne)


@pytest.fixture
async def base(client_db, monde):
    """Un projet avec la table client déjà ajoutée (séquence 1)."""
    # Le responsable (concepteur) ajoute la table client : séquence 1.
    await _ajouter(client_db, monde, table_client())
    return client_db


# --- 1. Les six changements -------------------------------------------------------------------------------------


async def test_renommer_table(base, monde, db_session):
    """renommer_table : la table garde son identifiant (RG-09), l'opération « modification » conserve le nom avant et après, la séquence passe à 2."""
    # Un seul changement : renommer la table.
    r = await _client(base, monde, {"nature": "renommer_table", "name": "clients"})
    assert r.status_code == 200, r.text
    # Réponse : séquence 2, aucune alerte, même identifiant et mêmes colonnes.
    d = r.json()
    assert d["numero_sequence"] == 2 and d["avertissements"] == []
    assert d["table"]["id"] == i("t_client") and d["table"]["name"] == "clients"  # RG-09 : même identifiant
    assert [f["name"] for f in d["table"]["fields"]] == ["id", "nom", "email"]
    # Base : le compteur du projet a avancé.
    assert await _sequence(db_session, monde) == 2
    # Historique : une opération « modification » sur la table, avec l'auteur.
    op = (await _operations(db_session, monde))[-1]
    assert (op["numero_sequence"], op["cible"], op["action"], op["id_entite"]) == (
        2,
        "table",
        "modification",
        i("t_client"),
    )
    assert op["id_auteur"] == monde["responsable"]
    # L'opération garde la table avant (« client ») et après (« clients »).
    assert op["donnees_avant"]["name"] == "client" and op["donnees_apres"]["name"] == "clients"
    # À l'ouverture du projet, la table porte déjà son nouveau nom.
    ouverture = (await base.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))).json()
    assert [t["name"] for t in ouverture["diagramme"]["tables"]] == ["clients"]


async def test_ajouter_colonne(base, monde, db_session):
    """ajouter_colonne : la colonne est ajoutée en dernier rang avec toutes ses propriétés, dans element_schema et colonne, et l'opération compte 3 puis 4 colonnes."""
    # Colonne ChartDB complète à ajouter.
    colonne = {
        "id": i("c_tel"),
        "name": "telephone",
        "type": {"id": "varchar"},
        "nullable": True,
        "characterMaximumLength": "20",
        "default": "'n/a'",
        "comments": "numéro",
    }
    r = await _client(base, monde, {"nature": "ajouter_colonne", "field": colonne})
    assert r.status_code == 200, r.text
    # La colonne arrive en dernier, avec ses propriétés.
    d = r.json()
    assert d["numero_sequence"] == 2 and d["avertissements"] == []
    assert [f["id"] for f in d["table"]["fields"]] == [i("c_id"), i("c_nom"), i("c_email"), i("c_tel")]
    ajoutee = _champ(d["table"], i("c_tel"))
    assert (
        ajoutee["characterMaximumLength"] == "20" and ajoutee["default"] == "'n/a'" and ajoutee["comments"] == "numéro"
    )
    # Base : rang 4 (après les 3 colonnes) et ligne dans element_schema.
    assert await _un(db_session, "SELECT rang FROM colonne WHERE id_element = :c", c=i("c_tel")) == 4
    assert await _un(db_session, "SELECT nature FROM element_schema WHERE id_element = :c", c=i("c_tel")) == "COLONNE"
    # Opération : cible « colonne », 3 colonnes avant, 4 après.
    op = (await _operations(db_session, monde))[-1]
    assert (op["cible"], op["action"], op["id_entite"]) == ("colonne", "modification", i("c_tel"))
    assert len(op["donnees_avant"]["fields"]) == 3 and len(op["donnees_apres"]["fields"]) == 4


async def test_ajouter_colonne_cle_primaire_compose(base, monde):
    """ajouter_colonne : une colonne clé primaire non nullable s'ajoute à la clé existante (clé composée, RG-12)."""
    colonne = {"id": i("c_pk2"), "name": "pays", "type": {"id": "varchar"}, "primaryKey": True, "nullable": False}
    r = await _client(base, monde, {"nature": "ajouter_colonne", "field": colonne})
    assert r.status_code == 200 and _champ(r.json()["table"], i("c_pk2"))["primaryKey"] is True


async def test_renommer_colonne_garde_l_identifiant(base, monde, db_session):
    """renommer_colonne : seul le nom change, l'identifiant ChartDB est conservé (RG-09), l'opération a pour cible la colonne."""
    r = await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_nom"), "name": "nom_complet"})
    assert r.status_code == 200, r.text
    assert _champ(r.json()["table"], i("c_nom"))["name"] == "nom_complet"  # RG-09
    # Aucune suppression ni recréation : la colonne est toujours active.
    assert (
        await _un(
            db_session,
            "SELECT count(*) FROM element_schema WHERE id_element = :c AND date_suppression IS NULL",
            c=i("c_nom"),
        )
        == 1
    )
    op = (await _operations(db_session, monde))[-1]
    assert (op["cible"], op["id_entite"]) == ("colonne", i("c_nom"))
    assert (
        _champ(op["donnees_avant"], i("c_nom"))["name"] == "nom"
        and _champ(op["donnees_apres"], i("c_nom"))["name"] == "nom_complet"
    )


async def test_modifier_colonne_ne_change_que_les_proprietes_envoyees(base, monde, db_session):
    """modifier_colonne : seules les propriétés envoyées changent, null vide une propriété, et type, nullabilité, unicité, interclassement et commentaire sont modifiables."""
    r = await _client(
        base,
        monde,
        {
            "nature": "modifier_colonne",
            "id_colonne": i("c_nom"),
            "champs": {"characterMaximumLength": "255", "default": "'x'", "precision": 5, "scale": 2},
        },
    )
    assert r.status_code == 200, r.text
    # Les propriétés envoyées ont changé ; les autres sont conservées.
    c = _champ(r.json()["table"], i("c_nom"))
    assert (c["characterMaximumLength"], c["default"], c["precision"], c["scale"]) == ("255", "'x'", 5, 2)
    assert c["name"] == "nom" and c["type"]["id"] == "varchar" and c["nullable"] is False  # le reste est conservé
    # une propriété envoyée à null est vidée
    r = await _client(
        base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_nom"), "champs": {"default": None}}
    )
    assert r.status_code == 200 and "default" not in _champ(r.json()["table"], i("c_nom"))
    assert await _un(db_session, "SELECT valeur_defaut FROM colonne WHERE id_element = :c", c=i("c_nom")) is None
    # type, nullabilité, unicité, auto-incrément, interclassement, commentaire
    r = await _client(
        base,
        monde,
        {
            "nature": "modifier_colonne",
            "id_colonne": i("c_email"),
            "champs": {
                "type": {"id": "text"},
                "nullable": False,
                "unique": True,
                "increment": False,
                "collation": "fr",
                "comments": "c",
            },
        },
    )
    c = _champ(r.json()["table"], i("c_email"))
    assert (c["type"]["id"], c["nullable"], c["unique"], c["collation"], c["comments"]) == (
        "text",
        False,
        True,
        "fr",
        "c",
    )


async def test_supprimer_colonne_sans_lien_est_logique(base, monde, db_session):
    """supprimer_colonne sans lien : suppression logique (RG-15, P4). La ligne reste avec une date, la colonne disparaît de la table et de l'ouverture du projet."""
    r = await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["numero_sequence"] == 2 and [f["id"] for f in d["table"]["fields"]] == [i("c_id"), i("c_nom")]
    # RG-15, P4 : la colonne n'est pas effacée, elle porte une date de suppression
    assert await _un(db_session, "SELECT count(*) FROM colonne WHERE id_element = :c", c=i("c_email")) == 1
    assert (
        await _un(
            db_session, "SELECT date_suppression IS NOT NULL FROM element_schema WHERE id_element = :c", c=i("c_email")
        )
        is True
    )
    # Historique : 3 colonnes avant, 2 après.
    op = (await _operations(db_session, monde))[-1]
    assert len(op["donnees_avant"]["fields"]) == 3 and len(op["donnees_apres"]["fields"]) == 2
    # L'ouverture du projet ne renvoie plus la colonne.
    ouverture = (await base.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))).json()
    assert [f["id"] for f in ouverture["diagramme"]["tables"][0]["fields"]] == [i("c_id"), i("c_nom")]


async def test_changer_cle_primaire(base, monde, db_session):
    """changer_cle_primaire : les colonnes listées deviennent la clé (composée si plusieurs), les autres ne le sont plus ; l'opération a pour cible la table."""
    r = await _client(base, monde, {"nature": "changer_cle_primaire", "ids_colonnes": [i("c_id"), i("c_nom")]})
    assert r.status_code == 200, r.text
    d = r.json()
    # Clé composée : id et nom sont clé primaire, pas email.
    assert [f.get("primaryKey", False) for f in d["table"]["fields"]] == [True, True, False]
    assert d["avertissements"] == []
    # Opération : cible « table » (la clé primaire est une propriété de la table).
    op = (await _operations(db_session, monde))[-1]
    assert (op["cible"], op["action"], op["id_entite"]) == ("table", "modification", i("t_client"))
    # une autre clé primaire : l'ancienne n'en est plus une
    r = await _client(base, monde, {"nature": "changer_cle_primaire", "ids_colonnes": [i("c_nom")]})
    assert [f.get("primaryKey", False) for f in r.json()["table"]["fields"]] == [False, True, False]


async def test_cle_primaire_vide_donne_un_avertissement_pas_un_refus(base, monde):
    """Retirer toute la clé primaire est accepté (200) avec l'avertissement TABLE_SANS_CLE_PRIMAIRE (RG-12, EX-05)."""
    r = await _client(base, monde, {"nature": "changer_cle_primaire", "ids_colonnes": []})
    assert r.status_code == 200
    a = r.json()["avertissements"]
    assert [x["code"] for x in a] == ["TABLE_SANS_CLE_PRIMAIRE"] and a[0]["id_element"] == i("t_client")


async def test_supprimer_la_seule_colonne_cle_primaire_avertit(base, monde):
    """Supprimer la seule colonne clé primaire laisse la table sans clé : avertissement, pas de blocage."""
    r = await _client(
        base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_id"), "confirme_suppression": True}
    )
    assert r.status_code == 200
    assert [x["code"] for x in r.json()["avertissements"]] == ["TABLE_SANS_CLE_PRIMAIRE"]


# --- 2. RG-10, RG-11, RG-12, P3 ----------------------------------------------------------------------------------


async def test_rg10_nom_de_table_pris_a_la_casse_pres(base, monde, db_session):
    """RG-10 : renommer vers le nom d'une autre table, à la casse près, donne 422 et ne change rien (ni nom, ni séquence)."""
    # Une seconde table « commande » existe déjà.
    await _ajouter(base, monde, table_commande())
    avant = await _sequence(db_session, monde)
    # « COMMANDE » est le même nom à la casse près : refus.
    r = await _client(base, monde, {"nature": "renommer_table", "name": "COMMANDE"})
    assert r.status_code == 422 and "RG-10" in r.json()["detail"]
    # Rien n'est écrit : séquence et nom inchangés.
    assert await _sequence(db_session, monde) == avant
    assert await _un(db_session, "SELECT nom FROM table_schema WHERE id_element = :t", t=i("t_client")) == "client"


async def test_rg10_changer_la_casse_de_son_propre_nom_est_permis(base, monde):
    """RG-10 : une table peut changer la casse de son propre nom (elle n'est pas comparée à elle-même)."""
    assert (await _client(base, monde, {"nature": "renommer_table", "name": "Client"})).status_code == 200


async def test_rg10_nom_d_une_table_supprimee_est_reutilisable(base, monde):
    """RG-10 : le nom d'une table supprimée redevient libre (seules les tables actives comptent)."""
    await _ajouter(base, monde, table_commande())
    assert (
        await base.delete(
            f"/api/projets/{monde['projet']}/tables/{i('t_cmd')}",
            params={"confirme_suppression": True},
            headers=en_tete(monde["responsable"]),
        )
    ).status_code == 200
    assert (await _client(base, monde, {"nature": "renommer_table", "name": "commande"})).status_code == 200


async def test_rg10_nom_de_colonne_pris(base, monde):
    """RG-10 : un nom de colonne déjà pris dans la table (à la casse près) est refusé au renommage et à l'ajout ; changer sa propre casse ou reprendre le nom d'une colonne supprimée est permis."""
    # Renommer vers « NOM » : la colonne « nom » existe (casse ignorée).
    assert (
        await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_email"), "name": "NOM"})
    ).status_code == 422
    # Ajouter une colonne « Nom » : même refus.
    colonne = {"id": i("c_x"), "name": "Nom", "type": {"id": "varchar"}}
    assert (await _client(base, monde, {"nature": "ajouter_colonne", "field": colonne})).status_code == 422
    # sa propre colonne : changer la casse est permis ; le nom d'une colonne supprimée est libre
    assert (
        await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_nom"), "name": "NOM"})
    ).status_code == 200
    await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})
    assert (
        await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_nom"), "name": "email"})
    ).status_code == 200


async def test_rg10_meme_nom_dans_deux_tables_differentes_est_permis(base, monde):
    """RG-10 : l'unicité des colonnes est propre à chaque table ; deux tables peuvent avoir une colonne de même nom."""
    await _ajouter(base, monde, table_commande())
    assert (
        await _client(
            base,
            monde,
            {"nature": "renommer_colonne", "id_colonne": i("c_cmd_client"), "name": "nom"},
            id_table=i("t_cmd"),
        )
    ).status_code == 200


async def test_rg11_type_non_admis(base, monde, db_session):
    """RG-11 : un type absent de la liste du dialecte du projet (ici tinyint, MySQL, dans un projet generic) est refusé à l'ajout et à la modification."""
    # Séquence de départ, à retrouver à la fin.
    avant = await _sequence(db_session, monde)
    # tinyint est un type MySQL : absent de la liste d'un projet generic.
    colonne = {"id": i("c_x"), "name": "x", "type": {"id": "tinyint"}}  # type MySQL, projet « generic »
    r = await _client(base, monde, {"nature": "ajouter_colonne", "field": colonne})
    assert r.status_code == 422 and "RG-11" in r.json()["detail"]
    # Même refus quand on change le type d'une colonne existante.
    r = await _client(
        base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_nom"), "champs": {"type": {"id": "tinyint"}}}
    )
    assert r.status_code == 422 and "RG-11" in r.json()["detail"]
    assert await _sequence(db_session, monde) == avant


async def test_rg12_cle_primaire_nullable_refusee(base, monde, db_session):
    """RG-12 : trois façons de créer une clé primaire nullable (colonne ajoutée, colonne de la clé rendue nullable, colonne nullable mise dans la clé) donnent 422 sans rien écrire."""
    avant = await _sequence(db_session, monde)
    # Cas 1 : colonne ajoutée à la fois clé primaire et nullable.
    colonne = {"id": i("c_x"), "name": "x", "type": {"id": "int"}, "primaryKey": True, "nullable": True}
    assert (await _client(base, monde, {"nature": "ajouter_colonne", "field": colonne})).status_code == 422
    # Cas 2 : la colonne id (clé primaire) devient nullable.
    r = await _client(
        base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_id"), "champs": {"nullable": True}}
    )
    assert r.status_code == 422 and "RG-12" in r.json()["detail"]
    # Cas 3 : email (nullable) placée dans la clé primaire.
    r = await _client(
        base, monde, {"nature": "changer_cle_primaire", "ids_colonnes": [i("c_id"), i("c_email")]}
    )  # email est nullable
    assert r.status_code == 422 and "RG-12" in r.json()["detail"]
    # Aucun des trois n'a rien écrit.
    assert await _sequence(db_session, monde) == avant
    assert await _un(db_session, "SELECT nullable FROM colonne WHERE id_element = :c", c=i("c_id")) is False


async def test_rg12_une_colonne_non_cle_peut_devenir_nullable(base, monde):
    """RG-12 : rendre nullable une colonne qui n'est pas clé primaire est permis."""
    assert (
        await _client(
            base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_nom"), "champs": {"nullable": True}}
        )
    ).status_code == 200


async def test_p3_identifiant_de_colonne_deja_utilise(base, monde):
    """P3 : un identifiant déjà utilisé (colonne active ou supprimée, colonne d'une autre table, table) est refusé à l'ajout d'une colonne ; pas de restauration d'une colonne seule."""
    await _ajouter(base, monde, table_commande())
    # Une colonne supprimée garde son identifiant : il ne resservira pas.
    await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})
    # Quatre identifiants déjà pris : tous refusés.
    for id_colonne in (
        i("c_nom"),
        i("c_email"),
        i("c_cmd_id"),
        i("t_client"),
    ):  # active, supprimée, autre table, une table
        colonne = {"id": id_colonne, "name": "neuve", "type": {"id": "varchar"}}
        r = await _client(base, monde, {"nature": "ajouter_colonne", "field": colonne})
        assert r.status_code == 422 and "P3" in r.json()["detail"], id_colonne


# --- 3. RG-13, RG-15 : liens -------------------------------------------------------------------------------------


@pytest.fixture
async def relie(base, monde, db_session):
    """Projet avec les tables client et commande, reliées par la clé étrangère r_fk (commande.client_id -> client.id)."""
    await _ajouter(base, monde, table_commande())
    await _relier(db_session)
    return base


async def test_rg13_type_devenu_incompatible_avertit_sans_bloquer(relie, monde, db_session):
    """RG-13 : changer le type d'une extrémité d'une clé étrangère est enregistré (200) avec RELATION_INCOMPATIBLE ; quand l'autre extrémité prend le même type, l'alerte disparaît."""
    # client_id (integer) passe en varchar alors que client.id reste integer.
    r = await _client(
        relie,
        monde,
        {"nature": "modifier_colonne", "id_colonne": i("c_cmd_client"), "champs": {"type": {"id": "varchar"}}},
        id_table=i("t_cmd"),
    )
    assert r.status_code == 200, r.text
    # 200 avec l'alerte : le changement n'est pas bloqué.
    a = r.json()["avertissements"]
    assert [x["code"] for x in a] == ["RELATION_INCOMPATIBLE"] and a[0]["id_element"] == i("r_fk")
    # Et il est bien enregistré en base.
    assert (
        await _un(db_session, "SELECT type_donnee FROM colonne WHERE id_element = :c", c=i("c_cmd_client")) == "varchar"
    )  # enregistré
    # l'autre extrémité prend le même type : plus d'alerte
    r = await _client(
        relie, monde, {"nature": "modifier_colonne", "id_colonne": i("c_id"), "champs": {"type": {"id": "varchar"}}}
    )
    assert r.status_code == 200 and r.json()["avertissements"] == []


async def test_rg13_changer_la_cible_avertit_aussi(relie, monde):
    """RG-13 : l'alerte vaut aussi quand c'est la colonne cible de la clé étrangère qui change de type."""
    r = await _client(
        relie, monde, {"nature": "modifier_colonne", "id_colonne": i("c_id"), "champs": {"type": {"id": "bigint"}}}
    )
    assert [x["code"] for x in r.json()["avertissements"]] == ["RELATION_INCOMPATIBLE"]


async def test_rg13_meme_type_ou_autre_propriete_pas_d_alerte(relie, monde):
    """RG-13 : redonner le même type ou changer une autre propriété (commentaire) ne produit aucune alerte."""
    r = await _client(
        relie, monde, {"nature": "modifier_colonne", "id_colonne": i("c_id"), "champs": {"type": {"id": "integer"}}}
    )
    assert r.status_code == 200 and r.json()["avertissements"] == []
    r = await _client(
        relie, monde, {"nature": "modifier_colonne", "id_colonne": i("c_id"), "champs": {"comments": "pk"}}
    )
    assert r.json()["avertissements"] == []


@pytest.mark.parametrize("id_table,id_colonne", [("t_client", "c_id"), ("t_cmd", "c_cmd_client")])  # cible, puis source
async def test_409_colonne_liee_a_une_cle_etrangere(relie, monde, db_session, id_table, id_colonne):
    """Supprimer une colonne liée à une clé étrangère, côté cible comme côté source, sans confirmation : 409 avec la relation listée (même format que CU 2.3), et rien n'est modifié."""
    # Séquence de départ.
    avant = await _sequence(db_session, monde)
    # Sans confirmation : refus.
    r = await _client(relie, monde, {"nature": "supprimer_colonne", "id_colonne": i(id_colonne)}, id_table=i(id_table))
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["code"] == "CONFIRMATION_REQUISE"
    assert d["cles_etrangeres"] == [
        {
            "id": i("r_fk"),
            "name": "fk_commande_client",
            "sourceTableId": i("t_cmd"),
            "targetTableId": i("t_client"),
            "sourceFieldId": i("c_cmd_client"),
            "targetFieldId": i("c_id"),
        }
    ]
    # Rien n'a été modifié : séquence inchangée, colonne toujours active.
    assert await _sequence(db_session, monde) == avant  # rien n'est modifié
    assert (
        await _un(
            db_session, "SELECT date_suppression IS NULL FROM element_schema WHERE id_element = :c", c=i(id_colonne)
        )
        is True
    )
    # Confirmation explicitement à false : même 409.
    r = await _client(
        relie,
        monde,
        {"nature": "supprimer_colonne", "id_colonne": i(id_colonne), "confirme_suppression": False},
        id_table=i(id_table),
    )
    assert r.status_code == 409


async def test_409_colonne_d_un_index(base, monde, db_session):
    """Supprimer une colonne portée par un index sans confirmation : 409 qui liste l'index, rien n'est modifié."""
    r = await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_nom")})
    assert r.status_code == 409
    assert r.json()["detail"] == {
        "code": "CONFIRMATION_REQUISE",
        "cles_etrangeres": [],
        "index": [{"id": i("i_nom"), "name": "idx_client_nom"}],
    }
    assert await _sequence(db_session, monde) == 1


async def test_suppression_confirmee_garde_les_lignes_des_liens(relie, monde, db_session):
    """Suppression confirmée : l'index disparaît de la table renvoyée et de l'état après (mais reste dans l'état avant) ; aucune ligne de relation, d'index ou de colonne_index n'est modifiée ni effacée (RG-15)."""
    # On compte les lignes liées avant, pour prouver qu'elles ne bougent pas.
    nb_relations = await _un(db_session, "SELECT count(*) FROM relation WHERE id_relation = :r", r=i("r_fk"))
    nb_index = await _un(db_session, "SELECT count(*) FROM index_schema WHERE id_table = :t", t=i("t_client"))
    nb_liens = await _un(
        db_session,
        "SELECT count(*) FROM colonne_index ci JOIN index_schema i ON i.id_index = ci.id_index WHERE i.id_table = :t",
        t=i("t_client"),
    )
    # Suppression confirmée de la colonne « nom » (portée par un index).
    r = await _client(
        relie, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_nom"), "confirme_suppression": True}
    )
    assert r.status_code == 200, r.text
    # l'index disparaît avec la colonne : il n'est plus dans la table renvoyée ni dans l'état après, mais reste dans l'avant
    assert [x["id"] for x in r.json()["table"]["indexes"]] == [i("i_pk")]
    # L'historique garde l'index dans l'état avant, pas dans l'état après.
    op = (await _operations(db_session, monde))[-1]
    assert {x["id"] for x in op["donnees_avant"]["indexes"]} == {i("i_pk"), i("i_nom")}
    assert [x["id"] for x in op["donnees_apres"]["indexes"]] == [i("i_pk")]
    # RG-15 : aucune ligne de relation, d'index ou de colonne_index n'est modifiée ni effacée
    assert await _un(db_session, "SELECT count(*) FROM relation WHERE id_relation = :r", r=i("r_fk")) == nb_relations
    assert await _un(db_session, "SELECT count(*) FROM index_schema WHERE id_table = :t", t=i("t_client")) == nb_index
    assert (
        await _un(
            db_session,
            "SELECT count(*) FROM colonne_index ci JOIN index_schema i ON i.id_index = ci.id_index WHERE i.id_table = :t",
            t=i("t_client"),
        )
        == nb_liens
    )


async def test_la_relation_disparait_avec_sa_colonne(relie, monde):
    """Après une suppression confirmée, la relation de la colonne n'est plus dans le diagramme renvoyé à l'ouverture du projet."""
    # Avant : une relation visible.
    avant = (await relie.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))).json()[
        "diagramme"
    ]
    assert len(avant["relationships"]) == 1
    r = await _client(
        relie,
        monde,
        {"nature": "supprimer_colonne", "id_colonne": i("c_cmd_client"), "confirme_suppression": True},
        id_table=i("t_cmd"),
    )
    assert r.status_code == 200
    # Après : la relation a disparu avec sa colonne.
    apres = (await relie.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))).json()[
        "diagramme"
    ]
    assert apres["relationships"] == []


async def test_supprimer_deux_fois_la_meme_colonne(base, monde):
    """Supprimer une colonne déjà supprimée donne 404 : elle n'est plus dans le schéma courant."""
    assert (await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})).status_code == 200
    assert (await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})).status_code == 404


# --- 4. 401, 403, 404, 422 : droits, existence, forme -------------------------------------------------------------

CORPS_VALIDE = {"nature": "renommer_table", "name": "autre"}


@pytest.mark.parametrize("en_tetes", [{}, {"X-User-Id": "pas-un-uuid"}, {"X-User-Id": str(uuid4())}])
async def test_401(base, monde, db_session, en_tetes):
    """401 : sans en-tête X-User-Id, avec un en-tête invalide ou avec un utilisateur inconnu ; rien n'est modifié."""
    r = await base.patch(f"/api/projets/{monde['projet']}/tables/{i('t_client')}", json=CORPS_VALIDE, headers=en_tetes)
    assert r.status_code == 401 and await _sequence(db_session, monde) == 1


@pytest.mark.parametrize("utilisateur", ["relecteur", "etranger"])
async def test_403_si_pas_concepteur_meme_avec_un_corps_invalide(base, monde, db_session, utilisateur):
    """403 pour un relecteur ou un étranger au projet, avant la validation du corps et avant le 404 (pas de sondage des identifiants) ; rien n'est modifié."""
    # Corps valide : 403.
    assert (await _patch(base, monde, i("t_client"), CORPS_VALIDE, utilisateur=utilisateur)).status_code == 403
    # Corps invalide : 403 quand même (les droits passent avant le 422).
    assert (
        await _patch(base, monde, i("t_client"), {"nature": "inconnue"}, utilisateur=utilisateur)
    ).status_code == 403
    # Table inconnue : 403 aussi, pour ne pas laisser sonder les identifiants.
    assert (
        await _patch(base, monde, "inconnue", CORPS_VALIDE, utilisateur=utilisateur)
    ).status_code == 403  # pas de sondage
    assert await _sequence(db_session, monde) == 1
    assert await _un(db_session, "SELECT nom FROM table_schema WHERE id_element = :t", t=i("t_client")) == "client"


async def test_404_projet_inconnu(base, monde):
    """404 : le projet n'existe pas."""
    assert (await _patch(base, monde, i("t_client"), CORPS_VALIDE, projet=uuid4())).status_code == 404


async def test_404_table_inconnue_colonne_ou_autre_projet(base, monde, db_session):
    """404 : table inconnue, identifiant d'une colonne, ou table qui appartient à un autre projet (qui reste intacte)."""
    assert (await _patch(base, monde, "inconnue", CORPS_VALIDE)).status_code == 404
    assert (await _patch(base, monde, i("c_id"), CORPS_VALIDE)).status_code == 404  # une colonne n'est pas une table
    # Un second projet, qui contient sa propre table.
    autre = uuid4()
    await db_session.execute(
        text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Autre', :r)"),
        {"p": autre, "r": monde["responsable"]},
    )
    await db_session.execute(
        text("INSERT INTO participation (id_utilisateur, id_projet, est_concepteur) VALUES (:r, :p, true)"),
        {"p": autre, "r": monde["responsable"]},
    )
    assert (await _patch(base, monde, i("t_client"), CORPS_VALIDE, projet=autre)).status_code == 404
    assert await _un(db_session, "SELECT nom FROM table_schema WHERE id_element = :t", t=i("t_client")) == "client"


async def test_404_table_supprimee(base, monde):
    """404 : une table supprimée (CU 2.3) n'est plus modifiable."""
    assert (
        await base.delete(
            f"/api/projets/{monde['projet']}/tables/{i('t_client')}",
            params={"confirme_suppression": True},
            headers=en_tete(monde["responsable"]),
        )
    ).status_code == 200
    assert (await _client(base, monde, CORPS_VALIDE)).status_code == 404


@pytest.mark.parametrize(
    "corps",
    [
        {"nature": "renommer_colonne", "id_colonne": "inconnue", "name": "x"},
        {"nature": "modifier_colonne", "id_colonne": "inconnue", "champs": {"comments": "x"}},
        {"nature": "supprimer_colonne", "id_colonne": "inconnue"},
        {"nature": "changer_cle_primaire", "ids_colonnes": ["inconnue"]},
    ],
)
async def test_404_colonne_inconnue(base, monde, db_session, corps):
    """404 : colonne inconnue pour chacun des quatre changements qui visent une colonne ; la séquence ne bouge pas."""
    assert (await _client(base, monde, corps)).status_code == 404
    assert await _sequence(db_session, monde) == 1


async def test_404_colonne_supprimee_ou_d_une_autre_table(base, monde):
    """404 : colonne supprimée, colonne d'une autre table ou identifiant d'une table."""
    # Une table commande, pour avoir une colonne d'une autre table.
    await _ajouter(base, monde, table_commande())
    await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})
    # Colonne supprimée, colonne d'une autre table, identifiant de table : 404.
    for id_colonne in (i("c_email"), i("c_cmd_id"), i("t_client")):  # supprimée, d'une autre table, une table
        assert (
            await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": id_colonne, "name": "z"})
        ).status_code == 404
    assert (
        await _client(base, monde, {"nature": "changer_cle_primaire", "ids_colonnes": [i("c_email")]})
    ).status_code == 404


@pytest.mark.parametrize(
    "corps",
    [
        {},
        {"nature": "inconnue"},
        {"nature": "renommer_table"},
        {"nature": "renommer_table", "name": ""},
        {"nature": "renommer_table", "name": " espace"},
        {"nature": "renommer_table", "name": 'guil"lemet'},
        {"nature": "renommer_table", "name": "x" * 64},
        {"nature": "renommer_table", "name": "ok", "autre": 1},
        {"nature": "ajouter_colonne"},
        {"nature": "ajouter_colonne", "field": {"id": "c1", "name": "x"}},  # type absent
        {"nature": "renommer_colonne", "name": "x"},
        {"nature": "modifier_colonne", "id_colonne": "c", "champs": {}},  # rien à modifier
        {"nature": "modifier_colonne", "id_colonne": "c", "champs": {"type": None}},
        {"nature": "modifier_colonne", "id_colonne": "c", "champs": {"nullable": None}},
        {"nature": "modifier_colonne", "id_colonne": "c", "champs": {"precision": -1}},
        {"nature": "modifier_colonne", "id_colonne": "c", "champs": {"inconnue": 1}},
        {"nature": "supprimer_colonne", "id_colonne": "c", "confirme_suppression": "peut-etre"},
        {"nature": "changer_cle_primaire"},
        {"nature": "changer_cle_primaire", "ids_colonnes": ["a", "a"]},
    ],
)
async def test_422_forme_du_changement(base, monde, db_session, corps):
    """422 (detail en liste) pour un changement mal formé : nature absente ou inconnue, champ manquant ou inconnu, nom invalide, modification vide ou à null, doublon dans la clé primaire, booléen invalide."""
    # Le corps mal formé est refusé avant toute lecture de la base.
    r = await _client(base, monde, corps)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    assert await _sequence(db_session, monde) == 1


async def test_422_forme_passe_avant_le_404_de_la_table(base, monde):
    """Ordre : un changement mal formé donne 422 même si la table n'existe pas ; bien formé, il donne 404."""
    # Corps invalide + table inconnue : 422.
    assert (await _patch(base, monde, "inconnue", {"nature": "inconnue"})).status_code == 422
    assert (await _patch(base, monde, "inconnue", CORPS_VALIDE)).status_code == 404


async def test_ordre_404_colonne_avant_422_nom_et_409(base, monde):
    """Ordre : la colonne introuvable (404) passe avant le contrôle du nom (422) et avant la confirmation (409)."""
    assert (
        await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": "inconnue", "name": "nom"})
    ).status_code == 404
    assert (await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": "inconnue"})).status_code == 404
    # Colonne réelle et portée par un index : cette fois c'est le 409.
    assert (await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_nom")})).status_code == 409


async def test_422_identifiant_de_table_trop_long(base, monde):
    """422 : l'identifiant de table dépasse 25 caractères."""
    assert (await _patch(base, monde, "x" * 26, CORPS_VALIDE)).status_code == 422


async def test_nul_dans_l_identifiant_de_table_donne_404(base, monde):
    """Un caractère NUL dans l'identifiant de table donne 404 (aucune table n'en porte), pas 500."""
    assert (await _patch(base, monde, "a%00b", CORPS_VALIDE)).status_code == 404


async def test_valeur_refusee_par_la_base_donne_422(base, monde):
    """Une valeur que PostgreSQL refuse (NUL dans une valeur par défaut) donne 422 avec un message texte, jamais 500."""
    r = await _client(
        base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_nom"), "champs": {"default": "a\u0000b"}}
    )
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


async def test_nul_dans_l_identifiant_de_colonne_donne_422(base, monde):
    """Un caractère NUL dans l'identifiant d'une colonne est refusé par la base : 422, jamais 500."""
    r = await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": "a\u0000b", "name": "x"})
    assert r.status_code == 422


# --- 5. Transaction, numéro de séquence, concurrence, historique ---------------------------------------------------


async def test_atomicite_valeur_refusee_pendant_l_ecriture_de_l_operation(base, monde, db_session, monkeypatch):
    """Les écritures du changement sont déjà faites quand l'opération échoue : tout est annulé, avec un 422."""
    from sqlalchemy.exc import DataError
    from app.repositories import historique

    def casse(*a, **k):
        raise DataError("INSERT", {}, Exception("boom"))

    # L'écriture de l'opération échoue, après le renommage déjà exécuté.
    monkeypatch.setattr(historique, "insert", casse)  # écriture de l'opération (RG-16)
    assert (await _client(base, monde, {"nature": "renommer_table", "name": "clients"})).status_code == 422
    # On retire le faux pour pouvoir relire la base.
    monkeypatch.undo()
    # Le renommage a été annulé avec le reste : nom, séquence et historique inchangés.
    assert await _un(db_session, "SELECT nom FROM table_schema WHERE id_element = :t", t=i("t_client")) == "client"
    assert await _sequence(db_session, monde) == 1 and len(await _operations(db_session, monde)) == 1


async def test_atomicite_erreur_technique_annule_tout_et_remonte(base, monde, db_session, monkeypatch):
    """Une erreur technique pendant l'écriture de l'opération annule la suppression déjà faite (rollback complet) et remonte (500)."""
    from sqlalchemy.exc import SQLAlchemyError
    from app.repositories import historique

    def casse(*a, **k):
        raise SQLAlchemyError("boom")

    monkeypatch.setattr(historique, "insert", casse)  # écriture de l'opération (RG-16)
    # L'erreur n'est pas convertie en 422 : elle remonte (500).
    with pytest.raises(SQLAlchemyError):
        await _client(base, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_email")})
    monkeypatch.undo()
    # Mais la suppression déjà écrite est annulée.
    assert (
        await _un(
            db_session, "SELECT date_suppression IS NULL FROM element_schema WHERE id_element = :c", c=i("c_email")
        )
        is True
    )
    assert await _sequence(db_session, monde) == 1 and len(await _operations(db_session, monde)) == 1


async def test_une_erreur_de_controle_n_ecrit_rien_et_ne_consomme_pas_de_numero(base, monde, db_session):
    """Un refus (422) n'écrit rien et ne consomme pas de numéro : le changement suivant reçoit le numéro 2."""
    # Renommer email en « nom » : refus (RG-10).
    assert (
        await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_email"), "name": "nom"})
    ).status_code == 422
    assert await _sequence(db_session, monde) == 1 and len(await _operations(db_session, monde)) == 1
    # Le changement suivant reçoit le numéro 2 : aucun trou dans la séquence.
    assert (await _client(base, monde, {"nature": "renommer_table", "name": "clients"})).json()["numero_sequence"] == 2


async def test_un_seul_commit_par_requete(base, monde, db_session, monkeypatch):
    """La requête valide la transaction une seule fois, à la fin (`get_session_async`)."""
    # On compte les appels à commit().
    appels = []
    reel = AsyncSession.commit  # la requête a sa propre session (get_session_async) : on compte sur la classe

    async def compter(self):
        appels.append(1)
        await reel(self)

    monkeypatch.setattr(AsyncSession, "commit", compter)
    assert (await _client(base, monde, {"nature": "renommer_table", "name": "clients"})).status_code == 200
    # Un seul, à la fin de la requête.
    assert len(appels) == 1


async def test_le_projet_est_verrouille_pendant_le_calcul(base, monde, monkeypatch):
    """Le projet est chargé avec verrouiller=True (SELECT … FOR UPDATE) : c'est ce qui donne l'ordre d'arrivée (RG-16)."""
    from app.routers import tables as routeur

    # On espionne le chargement du projet pour voir comment il est demandé.
    appels = []
    reel = routeur.charger_projet
    monkeypatch.setattr(routeur, "charger_projet", lambda *a, **k: (appels.append(k), reel(*a, **k))[1])
    assert (await _client(base, monde, {"nature": "renommer_table", "name": "clients"})).status_code == 200
    # Toujours verrouillé (FOR UPDATE).
    assert appels == [{"verrouiller": True}]  # SELECT … FOR UPDATE (RG-16)


async def test_changements_en_sequence_sont_tous_conserves_dans_l_ordre_d_arrivee(base, monde, db_session):
    """CDC § 3.3.2, étape 5 : un renommage puis un changement de type de la même colonne sont tous deux pris en compte."""
    # 1er changement : renommer.
    assert (
        await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_email"), "name": "courriel"})
    ).json()["numero_sequence"] == 2
    # 2e changement, même colonne : changer le type.
    assert (
        await _client(
            base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_email"), "champs": {"type": {"id": "text"}}}
        )
    ).json()["numero_sequence"] == 3
    # 3e changement : une autre propriété.
    r = await _client(
        base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_email"), "champs": {"comments": "contact"}}
    )  # autre propriété
    assert r.json()["numero_sequence"] == 4
    # Les trois changements sont tous là.
    c = _champ(r.json()["table"], i("c_email"))
    assert (c["name"], c["type"]["id"], c["comments"]) == ("courriel", "text", "contact")
    # Quatre opérations numérotées 1 à 4.
    ops = await _operations(db_session, monde)
    assert [(o["numero_sequence"], o["action"]) for o in ops] == [
        (1, "ajout"),
        (2, "modification"),
        (3, "modification"),
        (4, "modification"),
    ]
    # l'état avant d'une opération est l'état après de la précédente : l'état est calculé depuis la base, pas depuis le client
    assert ops[2]["donnees_avant"] == ops[1]["donnees_apres"] and ops[3]["donnees_avant"] == ops[2]["donnees_apres"]
    assert await _sequence(db_session, monde) == 4


async def test_un_changement_sur_une_propriete_ne_perd_pas_celui_d_une_autre(base, monde):
    """Deux changements de propriétés différentes d'une même colonne sont tous deux conservés : l'état est calculé depuis la base (P2)."""
    # 1er changement : la taille.
    await _client(
        base,
        monde,
        {"nature": "modifier_colonne", "id_colonne": i("c_nom"), "champs": {"characterMaximumLength": "50"}},
    )
    # 2e changement : la valeur par défaut.
    r = await _client(
        base, monde, {"nature": "modifier_colonne", "id_colonne": i("c_nom"), "champs": {"default": "'a'"}}
    )
    # Les deux sont conservés.
    c = _champ(r.json()["table"], i("c_nom"))
    assert (c["characterMaximumLength"], c["default"]) == ("50", "'a'")


async def test_la_table_renvoyee_est_celle_de_l_ouverture(base, monde):
    """La table renvoyée par PATCH est identique à celle de GET /api/projets/{id}, avec le même numéro de séquence."""
    r = await _client(base, monde, {"nature": "renommer_colonne", "id_colonne": i("c_nom"), "name": "libelle"})
    # On relit le projet comme le ferait le front à son ouverture.
    ouverture = (await base.get(f"/api/projets/{monde['projet']}", headers=en_tete(monde["responsable"]))).json()
    assert ouverture["diagramme"]["tables"][0] == r.json()["table"]
    assert ouverture["numero_sequence"] == r.json()["numero_sequence"]


async def test_swagger_expose_la_route(client_db):
    """Swagger (OpenAPI) expose PATCH et DELETE sur la même route."""
    chemin = (await client_db.get("/api/openapi.json")).json()["paths"]["/api/projets/{id_projet}/tables/{id_table}"]
    assert {"patch", "delete"} <= set(chemin)


# --- 6. Sans base : forme des changements ----------------------------------------------------------------------


def test_union_discriminee_choisit_le_bon_changement():
    """Sans base : le champ nature choisit le bon modèle Pydantic ; une nature inconnue est refusée ; confirme_suppression vaut false par défaut."""
    adaptateur = TypeAdapter(ModificationTable)
    assert (
        type(adaptateur.validate_python({"nature": "supprimer_colonne", "id_colonne": "c"})).__name__
        == "SupprimerColonne"
    )
    assert adaptateur.validate_python({"nature": "supprimer_colonne", "id_colonne": "c"}).confirme_suppression is False
    assert adaptateur.validate_python({"nature": "changer_cle_primaire", "ids_colonnes": ["a", "b"]}).ids_colonnes == [
        "a",
        "b",
    ]
    with pytest.raises(ValidationError):
        adaptateur.validate_python({"nature": "inconnue"})


def test_modifier_colonne_distingue_absent_et_nul():
    """Sans base : model_fields_set distingue une propriété absente d'une propriété envoyée à null (qui doit être vidée)."""
    adaptateur = TypeAdapter(ModificationTable)
    ch = adaptateur.validate_python({
        "nature": "modifier_colonne",
        "id_colonne": "c",
        "champs": {"default": None, "characterMaximumLength": "9"},
    })
    assert ch.champs.model_fields_set == {"default", "character_maximum_length"}


# --- 7. Format aligné sur le front : confirmation en query, double réponse, ancien format ------------------------


async def test_supprimer_colonne_liee_sans_confirmation_409(relie, monde, db_session):
    """Suppression d'une colonne liée à une clé étrangère sans confirmation : 409 CONFIRMATION_REQUISE, rien n'est modifié."""
    r = await _client(relie, monde, {"nature": "supprimer_colonne", "id_colonne": i("c_id")})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "CONFIRMATION_REQUISE"
    assert (
        await _un(
            db_session,
            "SELECT count(*) FROM element_schema WHERE id_element = :c AND date_suppression IS NULL",
            c=i("c_id"),
        )
        == 1
    )


async def test_supprimer_colonne_liee_confirmee_en_query_200(relie, monde, db_session):
    """Même requête avec ?confirme_suppression=true dans la query string (format du front) : 200, suppression logique."""
    r = await relie.patch(
        f"/api/projets/{monde['projet']}/tables/{i('t_client')}",
        params={"confirme_suppression": "true"},
        json={"nature": "supprimer_colonne", "id_colonne": i("c_id")},
        headers=en_tete(monde["responsable"]),
    )
    assert r.status_code == 200, r.text
    assert i("c_id") not in [f["id"] for f in r.json()["table"]["fields"]]
    assert (
        await _un(
            db_session,
            "SELECT count(*) FROM element_schema WHERE id_element = :c AND date_suppression IS NULL",
            c=i("c_id"),
        )
        == 0
    )


async def test_reponse_contient_avertissements_et_avertissement(base, monde):
    """La réponse porte `avertissements` (liste) et `avertissement` (premier ou null), que lit le front."""
    r = await _client(base, monde, {"nature": "renommer_table", "name": "clients"})
    assert r.json()["avertissements"] == [] and r.json()["avertissement"] is None
    r = await _client(base, monde, {"nature": "changer_cle_primaire", "ids_colonnes": []})
    d = r.json()
    assert [a["code"] for a in d["avertissements"]] == ["TABLE_SANS_CLE_PRIMAIRE"]
    assert d["avertissement"] == d["avertissements"][0]


async def test_ancien_format_action_refuse_422(base, monde, db_session):
    """Un ancien corps avec `action` (au lieu de `nature`) est refusé en 422, rien n'est modifié."""
    r = await _client(base, monde, {"action": "renommer_table", "name": "clients"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    assert await _sequence(db_session, monde) == 1
