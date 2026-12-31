"""Script de création (CU 3.7) : types, clés, index, valeurs par défaut, et exécution réelle dans PostgreSQL."""

import pytest
import sqlglot

from app.generateur_sql import creation
from tests.generation import base_vide, boutique, cle, colonne, diagramme, index, relation, table

SGBD = ("mysql", "postgresql")


def _sql(schema, dialecte="postgresql"):
    return creation(schema, dialecte, "Test").contenu


def _codes(schema, dialecte="postgresql"):
    return [(a.code, a.id_element) for a in creation(schema, dialecte, "Test").avertissements]


def _colonne(dialecte, source="generic", types=(), **champ):
    """La ligne SQL d'une colonne ordinaire « c », sans son nom."""
    champ = {"type_": "int", **champ}
    script = _sql(diagramme(table("t", cle(), colonne("c", **champ)), source=source, types=types), dialecte)
    (ligne,) = [x.strip().rstrip(",") for x in script.splitlines() if x.strip()[1:3] in ('c"', "c`")]
    return ligne[4:]


@pytest.mark.parametrize("dialecte", SGBD)
def test_deterministe_et_analysable(dialecte):
    """Même schéma, même script, quel que soit l'ordre des tables ; aucune date dans le contenu."""
    schema = boutique()
    melange = {**schema, "tables": schema["tables"][::-1], "relationships": schema["relationships"][::-1]}
    script = _sql(schema, dialecte)
    assert script == _sql(melange, dialecte)
    assert len(sqlglot.parse(script, read="postgres" if dialecte == "postgresql" else "mysql")) > 3


def test_executable_dans_postgresql():
    """EX-09 : le script recrée le schéma sur une base vide, contraintes comprises."""
    with base_vide() as base:
        base.execute(_sql(boutique()))
        base.execute("INSERT INTO client DEFAULT VALUES")
        nom, actif, statut, prefs = base.execute("SELECT nom, actif, statut::text, prefs FROM client").fetchone()
        assert (nom, actif, statut, prefs) == ("l'inconnu", True, "nouveau", {})
        requete = "SELECT conname FROM pg_constraint WHERE contype = 'f' ORDER BY 1"
        assert [n for (n,) in base.execute(requete)] == ["fk_cmd_client", "fk_favorite", "fk_ligne_cmd", "fk_parrain"]
        assert base.execute("SELECT obj_description('client'::regclass)").fetchone() == ("Clients de l'entreprise",)


def test_creation_en_mysql():
    script = _sql(boutique(), "mysql")
    for extrait in (
        "`id` bigint NOT NULL AUTO_INCREMENT",
        "`statut` enum('nouveau','l''ancien') DEFAULT 'nouveau'",
        "`prefs` json DEFAULT ('{}')",
        "`id` char(36) NOT NULL DEFAULT (UUID())",
        "`total` decimal(10,2) DEFAULT 0 COMMENT 'TTC'",
        "PRIMARY KEY (`commande_id`, `rang`)",
        "KEY `ix_client_nom` (`nom`, `cree_le`)",
        "ALTER TABLE `order` ADD CONSTRAINT `fk_cmd_client` FOREIGN KEY (`client_id`) REFERENCES `client` (`id`);",
    ):
        assert extrait in script
    assert "vente" not in script  # MySQL n'a pas de schéma dans une base


@pytest.mark.parametrize(
    "type_, taille, postgresql, mysql",
    [
        ("int", {}, "integer", "int"),
        ("INTEGER", {}, "integer", "int"),
        ("tinyint", {}, "smallint", "tinyint"),
        ("varchar", {"characterMaximumLength": "50"}, "varchar(50)", "varchar(50)"),
        ("varchar", {}, "varchar", "varchar(255)"),
        ("varchar", {"characterMaximumLength": "20000"}, "varchar(20000)", "longtext"),
        ("char", {"characterMaximumLength": "2"}, "char(2)", "char(2)"),
        ("decimal", {"precision": 8, "scale": 3}, "numeric(8,3)", "decimal(8,3)"),
        ("decimal", {}, "numeric", "decimal"),
        ("double", {}, "double precision", "double"),
        ("datetime", {}, "timestamp", "datetime"),
        ("timestamp", {"precision": 3}, "timestamp(3)", "timestamp(3)"),
        ("blob", {}, "bytea", "blob"),
        ("varbinary", {"characterMaximumLength": "16"}, "bytea", "varbinary(16)"),
        ("json", {}, "json", "json"),
        ("uuid", {}, "uuid", "char(36)"),
        ("enum", {}, "varchar(255)", "varchar(255)"),
    ],
)
def test_types_generiques(type_, taille, postgresql, mysql):
    assert _colonne("postgresql", type_=type_, **taille) == postgresql
    assert _colonne("mysql", type_=type_, **taille) == mysql


@pytest.mark.parametrize(
    "source, cible, type_, attendu, remplace",
    [
        ("postgresql", "mysql", "text", "longtext", False),
        ("postgresql", "mysql", "timestamp", "datetime", False),
        ("postgresql", "mysql", "timestamptz", "timestamp", True),
        ("postgresql", "mysql", "inet", "varchar(43)", True),
        ("postgresql", "mysql", "numeric", "decimal(38,10)", True),
        ("postgresql", "postgresql", "tstzrange", "tstzrange", False),
        ("postgresql", "postgresql", "citext", "text", True),  # extension : absente d'une base vide
        ("mysql", "postgresql", "geometry", "text", True),
        ("mysql", "postgresql", "mediumtext", "text", False),
        ("mysql", "mysql", "year", "year", False),
    ],
)
def test_types_d_un_autre_sgbd(source, cible, type_, attendu, remplace):
    """Un type sans équivalent est remplacé par le plus proche, et c'est dit."""
    assert _colonne(cible, source, type_=type_) == attendu
    codes = _codes(diagramme(table("t", cle(), colonne("c", type_)), source=source), cible)
    assert codes == ([("TYPE_REMPLACE", "c")] if remplace else [])


@pytest.mark.parametrize(
    "type_, defaut, postgresql, mysql",
    [
        ("int", "5", "5", "5"),
        ("int", "'5'", "5", "5"),
        ("int", "-1", "-1", "-1"),
        ("varchar", "actif", "'actif'", "'actif'"),
        ("varchar", "en attente", "'en attente'", "'en attente'"),
        ("varchar", "l'été", "'l''été'", "'l''été'"),
        ("varchar", "0", "'0'", "'0'"),
        ("varchar", "a\\b", "'a\\b'", "'a\\\\b'"),
        ("text", "'x'", "'x'", "('x')"),
        ("boolean", "1", "true", "true"),
        ("boolean", "false", "false", "false"),
        ("datetime", "CURRENT_TIMESTAMP", "CURRENT_TIMESTAMP", "CURRENT_TIMESTAMP"),
        ("date", "now()", "CURRENT_DATE", "(CURRENT_DATE)"),
        ("date", "'2026-12-31'", "'2026-12-31'", "'2026-12-31'"),
        ("int", "NULL", None, None),
    ],
)
def test_valeurs_par_defaut(type_, defaut, postgresql, mysql):
    for dialecte, attendu in (("postgresql", postgresql), ("mysql", mysql)):
        ligne = _colonne(dialecte, type_=type_, default=defaut)
        assert ligne.partition(" DEFAULT ")[2] == (attendu or "")


@pytest.mark.parametrize("dialecte", SGBD)
@pytest.mark.parametrize(
    "type_, defaut",
    [
        ("int", "abc"),
        ("int", "0); DROP TABLE client; --"),
        ("int", "(SELECT 1)"),
        ("date", "'0000-00-00'"),
        ("json", "'{'"),
        ("uuid", "'1234'"),
        ("varchar", "lower('X')"),
        ("boolean", "peut-être"),
        ("smallint", "70000"),
        ("decimal", "12345678901"),
        ("time", "'20261231'"),
    ],
)
def test_defaut_inutilisable_ignore_et_signale(dialecte, type_, defaut):
    """Une valeur que le SGBD refuserait n'arrive jamais dans le script (RG-23 : structure seulement)."""
    schema = diagramme(table("t", cle(), colonne("c", type_, default=defaut)))
    assert _codes(schema, dialecte) == [("DEFAUT_IGNORE", "c")]
    assert "DEFAULT" not in _sql(schema, dialecte).replace("DEFAULT CHARSET", "")


def test_texte_hostile_reste_un_texte():
    """Une valeur par défaut, un commentaire ou un nom ne peut pas sortir de ses guillemets, même en MySQL."""
    piege = "x\\'; DROP TABLE t; -- "
    schema = diagramme(table("t", cle(), colonne("c", "varchar", default=piege, comments=piege), comments=piege))
    for dialecte, lecture in (("postgresql", "postgres"), ("mysql", "mysql")):
        script = creation(schema, dialecte, "P\nDROP TABLE t;").contenu
        assert "DROP" not in {type(x).__name__.upper() for x in sqlglot.parse(script, read=lecture) if x}


def test_sequence_devient_auto_increment():
    champ = cle("id", "integer", default="nextval('t_id_seq'::regclass)")
    schema = diagramme(table("t", champ), source="postgresql")
    assert '"id" integer GENERATED BY DEFAULT AS IDENTITY NOT NULL' in _sql(schema)
    assert "`id` int NOT NULL AUTO_INCREMENT" in _sql(schema, "mysql")


def test_auto_increment_impossible_en_mysql():
    """MySQL n'accepte qu'une colonne auto-incrémentée par table, en tête d'une clé."""
    schema = diagramme(table("t", cle(increment=True), colonne("c", increment=True)))
    assert _codes(schema, "mysql") == [("AUTO_INCREMENT_IGNORE", "c")]
    assert _codes(schema) == []


def test_cles_mysql_sur_du_texte():
    """MySQL n'indexe pas un texte entier : préfixe pour un index, varchar pour une clé."""
    schema = diagramme(
        table("t", cle(), colonne("u", "text", unique=True), colonne("n", "text"), indexes=[index("ix", "n")]),
    )
    script = _sql(schema, "mysql")
    assert "`u` varchar(255)" in script
    assert "KEY `ix` (`n`(255))" in script
    assert _codes(schema, "mysql") == [("TYPE_ADAPTE", "u")]


@pytest.mark.parametrize("dialecte", SGBD)
def test_index_impossible_ignore(dialecte):
    schema = diagramme(table("t", cle(), colonne("j", "json"), indexes=[index("ix", "j")]))
    assert _codes(schema, dialecte) == [("INDEX_IGNORE", "ix")]
    assert "ix" not in _sql(schema, dialecte)


def test_cle_etrangere_mysql_prend_le_type_reference():
    """MySQL refuse une clé étrangère int vers bigint ; PostgreSQL l'accepte."""
    schema = diagramme(
        table("a", cle("a_id", "bigint")),
        table("b", cle("b_id"), colonne("b_a", "int")),
        relations=[relation("fk", ("b", "b_a"), ("a", "a_id"))],
    )
    assert "`b_a` bigint" in _sql(schema, "mysql")
    assert _codes(schema, "mysql") == [("TYPE_ADAPTE", "b_a")]
    assert _codes(schema) == []


def test_ce_qui_n_a_pas_de_traduction_est_signale():
    schema = diagramme(
        table("a", cle("a_id")),
        table("b", cle("b_id")),
        table("v", colonne("v_a"), isView=True),
        relations=[
            relation("nn", ("a", "a_id"), ("b", "b_id"), ("many", "many")),
            relation("rv", ("v", "v_a"), ("a", "a_id")),
        ],
    )
    assert _codes(schema) == [("VUE_IGNOREE", "v"), ("RELATION_SANS_CLE_ETRANGERE", "nn")]
    assert "FOREIGN KEY" not in _sql(schema)


def test_noms_d_index_uniques_dans_postgresql():
    """Un nom d'index est unique par schéma dans PostgreSQL, par table dans MySQL."""
    schema = diagramme(
        table("a", cle("a_id"), colonne("a_x"), indexes=[index("i1", "a_x", nom="ix")]),
        table("b", cle("b_id"), colonne("b_x"), indexes=[index("i2", "b_x", nom="ix")]),
    )
    assert 'CREATE INDEX "ix" ON "a"' in _sql(schema) and 'CREATE INDEX "ix_2" ON "b"' in _sql(schema)
    assert _sql(schema, "mysql").count("KEY `ix` (") == 2


def test_unique_deja_porte_par_un_index():
    """Une colonne unique qui a déjà son index unique n'en reçoit pas un second."""
    schema = diagramme(table("t", cle(), colonne("c", unique=True), indexes=[index("ix", "c", unique=True)]))
    assert _sql(schema).count("UNIQUE") == 1 == _sql(schema, "mysql").count("UNIQUE")


def test_tables_homonymes_de_deux_schemas_en_mysql():
    schema = diagramme(table("a", cle("a_id"), nom="t", schema="x"), table("b", cle("b_id"), nom="t", schema="y"))
    script = _sql(schema, "mysql")
    assert "CREATE TABLE `x_t`" in script and "CREATE TABLE `y_t`" in script
    assert {code for code, _ in _codes(schema, "mysql")} == {"TABLE_RENOMMEE"}


def test_index_brin_seulement_sur_un_type_ordonne():
    def schema(type_):
        ix = index("ix", "c", type="brin")
        return diagramme(table("t", cle(), colonne("c", type_), indexes=[ix]), source="postgresql")

    assert "USING brin" in _sql(schema("timestamptz"))
    assert "USING" not in _sql(schema("jsonb"))
    assert _codes(schema("jsonb")) == [("INDEX_ADAPTE", "ix")]
