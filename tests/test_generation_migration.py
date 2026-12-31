"""Script de migration (CU 3.6). La règle vérifiée : créer A puis migrer vers B donne la même base que créer B."""

import copy
import random

import pytest
from app.generateur_sql import creation, migration

from tests.generation import base_vide, boutique, cle, colonne, diagramme, index, relation, table

CATALOGUE = {
    "colonnes": """SELECT n.nspname, c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
        a.attidentity::text, pg_get_expr(d.adbin, d.adrelid), col_description(c.oid, a.attnum), obj_description(c.oid)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_attribute a ON a.attrelid = c.oid
        LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
        WHERE c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
        AND n.nspname NOT IN ('pg_catalog', 'information_schema')""",
    "contraintes": """SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint
        WHERE contype IN ('p', 'u', 'f') AND conrelid <> 0
        AND connamespace::regnamespace::text NOT IN ('pg_catalog', 'information_schema')""",
    "index": "SELECT indexdef FROM pg_indexes WHERE schemaname NOT IN ('pg_catalog', 'information_schema')",
    "enumerations": "SELECT enumtypid::regtype::text, enumlabel, rank() OVER (PARTITION BY enumtypid ORDER BY enumsortorder)"
    " FROM pg_enum",
}


def _catalogue(base) -> dict:
    return {nom: sorted(map(str, base.execute(requete).fetchall())) for nom, requete in CATALOGUE.items()}


def _verifier(avant, apres):
    """Exécute les deux chemins dans PostgreSQL et compare les catalogues."""
    script = migration(avant, apres, "postgresql", "Test")
    with base_vide() as base:
        base.execute(creation(apres, "postgresql", "Test").contenu)
        attendu = _catalogue(base)
    with base_vide() as base:
        base.execute(creation(avant, "postgresql", "Test").contenu)
        base.execute(script.contenu)
        assert _catalogue(base) == attendu, script.contenu
    return script


def _pertes(avant, apres, dialecte="postgresql"):
    return [(p.code, p.id_element) for p in migration(avant, apres, dialecte, "Test").pertes]


def _champ(schema, id_) -> dict:
    return next(champ for t in schema["tables"] for champ in t["fields"] if champ["id"] == id_)


@pytest.fixture
def avant():
    return boutique()


@pytest.fixture
def apres():
    return boutique()


@pytest.mark.parametrize("dialecte", ["mysql", "postgresql"])
def test_sans_difference(avant, apres, dialecte):
    script = migration(avant, apres, dialecte, "Test")
    assert all(ligne.startswith("--") for ligne in script.contenu.splitlines() if ligne)
    assert script.pertes == []


def test_deterministe(avant, apres):
    apres["tables"].pop()
    _champ(apres, "cl_nom")["name"] = "raison"
    melange = {**apres, "tables": apres["tables"][::-1]}
    assert migration(avant, apres, "mysql", "T") == migration(avant, melange, "mysql", "T")


def test_table_ajoutee_puis_supprimee(avant, apres):
    apres["tables"].append(table("t_x", cle("x_id"), colonne("x_c", "bigint"), nom="extra"))
    apres["relationships"].append(relation("fk_x", ("t_x", "x_c"), ("t_client", "cl_id")))
    assert _verifier(avant, apres).pertes == []
    script = _verifier(apres, avant)
    assert [(p.code, p.id_element) for p in script.pertes] == [("TABLE_SUPPRIMEE", "t_x")]


def test_renommer_garde_les_donnees(avant, apres):
    """L'identifiant reconnaît un élément renommé : rien n'est supprimé puis recréé (RG-09)."""
    apres["tables"][0]["name"] = "personne"
    _champ(apres, "cl_nom")["name"] = "raison_sociale"
    script = _verifier(avant, apres)
    assert script.pertes == []
    assert "DROP TABLE" not in script.contenu and "DROP COLUMN" not in script.contenu


def test_echanger_des_noms(avant, apres):
    apres["tables"][0]["name"], apres["tables"][1]["name"] = "order", "client"
    _champ(apres, "cl_nom")["name"], _champ(apres, "cl_mail")["name"] = "Mail", "nom"
    assert _verifier(avant, apres).pertes == []


def test_colonne_remplacee_par_une_homonyme(avant, apres):
    """Même nom, autre identifiant : l'ancienne colonne est supprimée, et c'est signalé."""
    _champ(apres, "cmd_total")["id"] = "cmd_total_2"
    script = _verifier(avant, apres)
    assert [(p.code, p.id_element) for p in script.pertes] == [("COLONNE_SUPPRIMEE", "cmd_total")]


def test_changer_la_cle_primaire(avant, apres):
    _champ(apres, "li_rang").update(primaryKey=False)
    assert _verifier(avant, apres).pertes == []
    _verifier(apres, avant)


def test_changer_une_enumeration(avant, apres):
    apres["customTypes"][0]["values"] = ["nouveau", "parti"]
    script = _verifier(avant, apres)
    assert [(p.code, p.id_element) for p in script.pertes] == [("VALEUR_RETIREE", "cl_statut")]


def test_deplacer_vers_un_autre_schema(avant, apres):
    apres["tables"][2]["schema"] = "stock"
    assert _verifier(avant, apres).pertes == []


@pytest.mark.parametrize(
    "ancien, nouveau, code",
    [
        ({"type": "int"}, {"type": "bigint"}, None),
        ({"type": "bigint"}, {"type": "int"}, "TAILLE_REDUITE"),
        ({"type": "varchar", "characterMaximumLength": "50"}, {"type": "varchar", "characterMaximumLength": "60"}, None),
        (
            {"type": "varchar", "characterMaximumLength": "50"},
            {"type": "varchar", "characterMaximumLength": "20"},
            "TAILLE_REDUITE",
        ),
        ({"type": "varchar", "characterMaximumLength": "50"}, {"type": "text"}, None),
        ({"type": "text"}, {"type": "varchar", "characterMaximumLength": "50"}, "TAILLE_REDUITE"),
        ({"type": "decimal", "precision": 8, "scale": 2}, {"type": "decimal", "precision": 9, "scale": 3}, None),
        (
            {"type": "decimal", "precision": 8, "scale": 2},
            {"type": "decimal", "precision": 8, "scale": 4},
            "TAILLE_REDUITE",
        ),
        ({"type": "double"}, {"type": "real"}, "TAILLE_REDUITE"),
        ({"type": "varchar"}, {"type": "int"}, "TYPE_MODIFIE"),
        ({"type": "int"}, {"type": "date"}, "TYPE_MODIFIE"),
        ({"type": "boolean"}, {"type": "smallint"}, "TYPE_MODIFIE"),
        ({"type": "money"}, {"type": "int"}, "TYPE_MODIFIE"),
        ({"type": "timestamp"}, {"type": "timestamptz"}, "TYPE_MODIFIE"),
        ({"type": "json"}, {"type": "jsonb"}, None),
    ],
)
def test_changer_de_type(ancien, nouveau, code):
    """EX-04 : réduction de taille et changement de type risqué sont signalés, un élargissement ne l'est pas."""
    a, b = (
        diagramme(table("t", cle(), colonne("c", x["type"], **{k: v for k, v in x.items() if k != "type"})), source="postgresql")
        for x in (ancien, nouveau)
    )
    script = _verifier(a, b)
    assert [(p.code, p.id_element) for p in script.pertes] == ([(code, "c")] if code else [])


def test_les_donnees_restent(avant, apres):
    """Sur une base remplie : renommer, élargir et ajouter ne perdent aucune ligne."""
    _champ(apres, "cl_nom").update(name="raison", characterMaximumLength="200")
    apres["tables"][0]["fields"].append(colonne("cl_age", "int", "age"))
    with base_vide() as base:
        base.execute(creation(avant, "postgresql", "T").contenu)
        base.execute("INSERT INTO client (nom) VALUES ('Ada'), ('Grace')")
        base.execute(migration(avant, apres, "postgresql", "T").contenu)
        assert base.execute("SELECT raison, age FROM client ORDER BY id").fetchall() == [("Ada", None), ("Grace", None)]


def test_echec_sans_effet():
    """PostgreSQL : le script est une transaction. S'il échoue sur des données, la base reste comme avant."""
    a = diagramme(table("t", cle(), colonne("c", "varchar", characterMaximumLength="50")))
    b = copy.deepcopy(a)
    b["tables"][0]["name"] = "u"
    _champ(b, "c")["characterMaximumLength"] = "2"
    with base_vide() as base:
        base.execute(creation(a, "postgresql", "T").contenu)
        base.execute("INSERT INTO t VALUES (1, 'trop long')")
        with pytest.raises(Exception, match="too long"):
            base.execute(migration(a, b, "postgresql", "T").contenu)
        base.execute("ROLLBACK")
        assert base.execute("SELECT c FROM t").fetchall() == [("trop long",)]


def test_risques_a_l_execution(avant, apres):
    """Ce qui peut échouer selon les données est annoncé, sans être une perte."""
    _champ(apres, "li_note").update(nullable=False, unique=True)
    apres["tables"][1]["fields"].append(colonne("cmd_ref", "varchar", "ref", nullable=False))
    script = _verifier(avant, apres)
    assert {(a.code, a.id_element) for a in script.avertissements} == {
        ("VALEUR_OBLIGATOIRE", "li_note"),
        ("UNICITE_AJOUTEE", "li_note"),
        ("VALEUR_OBLIGATOIRE", "cmd_ref"),
    }


def test_script_mysql(avant, apres):
    _champ(apres, "cl_nom").update(name="raison", characterMaximumLength="80")
    apres["tables"] = [t for t in apres["tables"] if t["id"] != "t_ligne"]
    apres["relationships"] = [r for r in apres["relationships"] if r["id"] != "fk_ligne_cmd"]
    script = migration(avant, apres, "mysql", "Test")
    assert [(p.code, p.id_element) for p in script.pertes] == [
        ("TABLE_SUPPRIMEE", "t_ligne"),
        ("TAILLE_REDUITE", "cl_nom"),
    ]
    instructions = [x for x in script.contenu.splitlines() if x and not x.startswith("--")]
    assert instructions[:2] == ["ALTER TABLE `ligne` DROP FOREIGN KEY `fk_ligne_cmd`;", "DROP TABLE `ligne`;"]
    assert "CHANGE `nom` `raison` varchar(80) NOT NULL DEFAULT 'l''inconnu'" in script.contenu


def test_mysql_uuid_par_defaut():
    """MySQL refuse UUID() par défaut dans un ALTER qui ajoute une colonne (erreur 1674) : il est posé juste après."""
    a = diagramme(table("t", cle("k", "uuid", default="uuid()"), colonne("c")))
    b = copy.deepcopy(a)
    _champ(b, "k")["name"] = "cle"
    b["tables"][0]["fields"].append(colonne("n", "uuid", nullable=False, default="uuid()"))
    script = migration(a, b, "mysql", "Test")
    premier, second = script.contenu.split("ALTER TABLE `t`")[1:]
    assert "ADD COLUMN `n` char(36) NOT NULL" in premier and "UUID()" not in premier
    assert "MODIFY `cle` char(36) NOT NULL DEFAULT (UUID())" in second
    assert "MODIFY `n` char(36) NOT NULL DEFAULT (UUID())" in second
    # Les lignes en place n'ont pas reçu d'UUID : c'est annoncé.
    assert [(x.code, x.id_element) for x in script.avertissements] == [("VALEUR_OBLIGATOIRE", "n")]


def muter(schema: dict, hasard: random.Random) -> dict:
    """Quelques changements au hasard, qui gardent un schéma cohérent : sert aussi à l'essai contre MySQL."""
    schema = copy.deepcopy(schema)
    libres = {c for r in schema["relationships"] for c in (r["sourceFieldId"], r["targetFieldId"])}
    for n in range(hasard.randint(1, 6)):
        t = hasard.choice(schema["tables"])
        suffixe = f"{n}_{hasard.randrange(10**6)}"
        ordinaires = [c for c in t["fields"] if c["id"] not in libres and not c["primaryKey"]]
        champ = hasard.choice(ordinaires) if ordinaires else None
        match hasard.randrange(11):
            case 0:
                t["name"] = f"t{suffixe}"
            case 1:
                hasard.choice(t["fields"])["name"] = f"c{suffixe}"
            case 2:
                type_ = hasard.choice(["int", "text", "varchar", "date", "jsonb", "uuid", "statut", "timestamptz", "money"])
                t["fields"].append(colonne(f"n{suffixe}", type_, unique=hasard.random() < 0.3))
            case 3 if champ:
                t["fields"].remove(champ)
                for ix in t["indexes"]:
                    ix["fieldIds"] = [c for c in ix["fieldIds"] if c != champ["id"]]
            case 4 if champ:
                type_ = hasard.choice(["bigint", "varchar", "text", "boolean", "timestamp", "decimal", "json", "bytea"])
                champ.update(type={"id": type_, "name": type_}, default=None, increment=False)
            case 5 if champ:
                champ.update(nullable=not champ["nullable"], default=hasard.choice([None, "5", "now()", "x"]))
            case 6 if champ:
                champ["unique"] = not champ["unique"]
            case 7:
                colonnes = hasard.sample([c["id"] for c in t["fields"]], k=min(2, len(t["fields"])))
                t["indexes"].append(index(f"i{suffixe}", *colonnes, unique=hasard.random() < 0.3))
            case 8:
                schema["tables"].append(table(f"z{suffixe}", cle(f"zk{suffixe}", hasard.choice(["int", "uuid"]))))
            case 9 if schema["relationships"]:
                schema["relationships"].pop(hasard.randrange(len(schema["relationships"])))
            case 10:
                hors = [x for x in schema["tables"] if not {c["id"] for c in x["fields"]} & libres]
                if hors and len(schema["tables"]) > 1:
                    schema["tables"].remove(hasard.choice(hors))
    return schema


@pytest.mark.parametrize("graine", range(12))
def test_changements_au_hasard(graine):
    hasard = random.Random(graine)
    a = muter(boutique(), hasard)
    b = muter(a, hasard)
    _verifier(a, b)
    _verifier(b, a)
