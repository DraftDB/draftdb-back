"""Traduction d'un type de ChartDB vers PostgreSQL ou MySQL (P5 : le SGBD n'est choisi qu'à l'export)."""

from collections.abc import Mapping
from dataclasses import replace

from app.generateur_sql.modele import TypeSql
from app.generateur_sql.valeurs import identifiant, texte_sql
from app.schemas.types_colonnes import normaliser_type

VARCHAR_MAX = {"mysql": 16383, "postgresql": 10485760}  # utf8mb4 : 65535 octets / 4
TAILLE_PAR_DEFAUT = 255
FRACTION_MAX = 6
BIT_MAX = 64

_SYNONYMES = {
    "integer": "int",
    "int4": "int",
    "int2": "smallint",
    "int8": "bigint",
    "bool": "boolean",
    "float4": "real",
    "float8": "double",
    "double precision": "double",
    "double_precision": "double",
    "numeric": "decimal",
    "character varying": "varchar",
    "character": "char",
    "bit varying": "varbit",
    "timestamp with time zone": "timestamptz",
    "timestamp without time zone": "timestamp",
    "time with time zone": "timetz",
    "time without time zone": "time",
    "smallserial": "serial2",
    "bigserial": "serial8",
}

# type : (famille, PostgreSQL, MySQL). « ~ » : remplacement par le type le plus proche, signalé à l'utilisateur.
# {n} : longueur ; {ps} : précision et échelle ; {f} : fraction de seconde.
_TYPES = {
    "smallint": ("entier", "smallint", "smallint"),
    "int": ("entier", "integer", "int"),
    "bigint": ("entier", "bigint", "bigint"),
    "serial2": ("entier", "smallint", "smallint"),
    "serial": ("entier", "integer", "int"),
    "serial8": ("entier", "bigint", "bigint"),
    "tinyint": ("entier", "smallint", "tinyint"),
    "mediumint": ("entier", "integer", "mediumint"),
    "year": ("entier", "smallint", "year"),
    "decimal": ("decimal", "numeric{ps}", "decimal{ps}"),
    "money": ("decimal", "money", "decimal(19,2)"),
    "float": ("flottant", "real", "float"),
    "real": ("flottant", "real", "float"),
    "double": ("flottant", "double precision", "double"),
    "boolean": ("booleen", "boolean", "boolean"),
    "varchar": ("texte", "varchar{n}", "varchar{n}"),
    "char": ("texte", "char{n}", "char{n}"),
    "text": ("texte", "text", "text"),
    "tinytext": ("texte", "text", "tinytext"),
    "mediumtext": ("texte", "text", "mediumtext"),
    "longtext": ("texte", "text", "longtext"),
    "binary": ("binaire", "bytea", "binary{n}"),
    "varbinary": ("binaire", "bytea", "varbinary{n}"),
    "tinyblob": ("binaire", "bytea", "tinyblob"),
    "blob": ("binaire", "bytea", "blob"),
    "mediumblob": ("binaire", "bytea", "mediumblob"),
    "longblob": ("binaire", "bytea", "longblob"),
    "bytea": ("binaire", "bytea", "longblob"),
    "date": ("date", "date", "date"),
    "time": ("heure", "time{f}", "time{f}"),
    "timetz": ("heure", "timetz{f}", "~time{f}"),
    "timestamp": ("date_heure", "timestamp{f}", "timestamp{f}"),
    "timestamptz": ("date_heure", "timestamptz{f}", "~timestamp{f}"),
    "datetime": ("date_heure", "timestamp{f}", "datetime{f}"),
    "interval": ("autre", "interval", "~varchar(255)"),
    "json": ("json", "json", "json"),
    "jsonb": ("json", "jsonb", "json"),
    "uuid": ("uuid", "uuid", "char(36)"),
    "enum": ("texte", "~varchar(255)", "~varchar(255)"),  # ChartDB ne garde pas les valeurs
    "set": ("texte", "~varchar(255)", "~varchar(255)"),
    "bit": ("autre", "bit{n}", "bit{n}"),
    "varbit": ("autre", "bit varying{n}", "~longtext"),
    "point": ("autre", "point", "point"),
    "polygon": ("autre", "polygon", "polygon"),
    "geometry": ("autre", "~text", "geometry"),
    "linestring": ("autre", "~text", "linestring"),
    "multipoint": ("autre", "~text", "multipoint"),
    "multilinestring": ("autre", "~text", "multilinestring"),
    "multipolygon": ("autre", "~text", "multipolygon"),
    "geometrycollection": ("autre", "~text", "geometrycollection"),
    "cidr": ("autre", "cidr", "~varchar(43)"),
    "inet": ("autre", "inet", "~varchar(43)"),
    "macaddr": ("autre", "macaddr", "~varchar(17)"),
    "macaddr8": ("autre", "macaddr8", "~varchar(23)"),
    "oid": ("autre", "oid", "~bigint"),
    **{
        nom: ("autre", nom, "~longtext")
        for nom in ("line", "lseg", "box", "path", "circle", "tsvector", "tsquery", "xml")
    },
    **{
        nom: ("autre", nom, "~varchar(255)")
        for nom in (
            *("int4range", "int8range", "numrange", "tsrange", "tstzrange", "daterange"),
            *("regproc", "regprocedure", "regoper", "regoperator", "regclass", "regtype", "regrole"),
            *("regnamespace", "regconfig", "regdictionary"),
        )
    },
}
_INCONNU = ("texte", "~text", "~longtext")
# MySQL seulement, pour un schéma venu de PostgreSQL : mêmes noms, mais des bornes plus étroites.
_DEPUIS_POSTGRESQL = {
    "text": ("texte", "text", "longtext"),
    "timestamp": ("date_heure", "timestamp{f}", "datetime{f}"),
}


def _entier_positif(valeur: object) -> int | None:
    """`characterMaximumLength` est un texte libre dans ChartDB (« 50 », « max »)."""
    texte = str(valeur or "").strip()
    return int(texte) if texte.isascii() and texte.isdigit() and int(texte) > 0 else None


def _personnalise(personnalise: Mapping, dialecte: str) -> TypeSql:
    valeurs = tuple(personnalise.get("values") or ())
    enumeration = personnalise.get("kind") == "enum"
    if dialecte == "postgresql":
        schema = personnalise.get("schema")
        prefixe = f"{identifiant(schema, dialecte)}." if schema and schema != "public" else ""
        texte = prefixe + identifiant(personnalise["name"], dialecte)
        return TypeSql(texte, "enumeration" if enumeration else "autre", valeurs=valeurs)
    if enumeration and valeurs:
        liste = ",".join(texte_sql(valeur, dialecte) for valeur in valeurs)
        return TypeSql(f"enum({liste})", "enumeration", valeurs=valeurs)
    return (
        TypeSql("json", "json", remplace=True) if not enumeration else TypeSql("varchar(255)", "texte", remplace=True)
    )


def _decimal(champ: Mapping, modele: str, dialecte: str, source: str) -> TypeSql:
    precision_max, echelle_max = (65, 30) if dialecte == "mysql" else (1000, 1000)
    precision, echelle = champ.get("precision"), champ.get("scale") or 0
    if not precision:
        if dialecte == "mysql" and source == "postgresql":  # sans limite dans PostgreSQL, (10,0) dans MySQL
            return TypeSql("decimal(38,10)", "decimal", remplace=True)
        return TypeSql(modele.format(ps=""), "decimal")
    retenue = min(precision, precision_max)
    echelle_retenue = min(echelle, retenue, echelle_max)
    return TypeSql(
        modele.format(ps=f"({retenue},{echelle_retenue})"),
        "decimal",
        remplace=(retenue, echelle_retenue) != (precision, echelle),
    )


def _avec_longueur(champ: Mapping, famille: str, modele: str, dialecte: str, source: str) -> TypeSql:
    taille = _entier_positif(champ.get("characterMaximumLength"))
    base = modele.removesuffix("{n}")
    if dialecte == "mysql" and base in {"varchar", "varbinary"} and taille is None:
        # Sans longueur, PostgreSQL ne limite pas ; MySQL en exige une.
        return TypeSql(f"{base}(255)", famille, TAILLE_PAR_DEFAUT, remplace=source == "postgresql")
    if dialecte == "mysql" and base == "bit" and (taille or 1) > BIT_MAX:
        return TypeSql("longtext", "autre", remplace=True)
    if taille is not None and taille > VARCHAR_MAX[dialecte]:
        texte = "text" if dialecte == "postgresql" else ("longtext" if famille == "texte" else "longblob")
        return TypeSql(texte, famille)
    if dialecte == "mysql" and base in {"char", "binary"} and (taille or 1) > TAILLE_PAR_DEFAUT:
        base = f"var{base}"
    if taille is None and base == "char":
        taille = 1
        return TypeSql("char(1)", famille, taille)
    return TypeSql(base if taille is None else f"{base}({taille})", famille, taille)


def traduire_type(champ: Mapping, dialecte: str, source: str, personnalises: Mapping[str, Mapping]) -> TypeSql:
    """Type SQL d'une colonne ChartDB. `source` : dialecte du projet, qui dit comment lire le type."""
    demande = normaliser_type(champ["type"]["id"])
    if demande in personnalises:
        return _personnalise(personnalises[demande], dialecte)

    nom = _SYNONYMES.get(demande, demande)
    regle = _TYPES.get(nom, _INCONNU)
    if dialecte == "mysql" and source == "postgresql":
        regle = _DEPUIS_POSTGRESQL.get(nom, regle)
    famille, modele = regle[0], regle[1 if dialecte == "postgresql" else 2]
    remplace, modele = modele.startswith("~"), modele.removeprefix("~")

    if modele.endswith("{ps}"):
        type_ = _decimal(champ, modele, dialecte, source)
    elif modele.endswith("{n}"):
        type_ = _avec_longueur(champ, famille, modele, dialecte, source)
    elif modele.endswith("{f}"):
        fraction = champ.get("precision")
        fraction = fraction if fraction is not None and fraction <= FRACTION_MAX else None
        type_ = TypeSql(modele.format(f="" if fraction is None else f"({fraction})"), famille, fraction=fraction)
    else:
        longueur = _entier_positif(modele.partition("(")[2].rstrip(")")) if famille in {"texte", "autre"} else None
        type_ = TypeSql(modele, famille, longueur)
    return replace(type_, auto=nom.startswith("serial"), remplace=type_.remplace or remplace)
