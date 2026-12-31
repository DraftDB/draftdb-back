"""Noms, textes et valeurs par défaut dans un script SQL.

La valeur par défaut d'une colonne est un texte libre, saisi par un concepteur ou lu dans un dump. Elle n'est jamais
recopiée : sqlglot l'analyse, puis seules des valeurs simples et quelques fonctions connues sont réécrites. Rien d'autre
n'atteint le script (RG-23 : structure seulement).
"""

import json
import re
from collections.abc import Callable
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.generateur_sql.modele import TypeSql

_LECTURE = {"mysql": "mysql", "postgresql": "postgres", "generic": "postgres"}
_ENTIER = re.compile(r"[+-]?[0-9]+", re.ASCII)
_NOMBRE = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?", re.ASCII)
_NUMERIQUES = ("entier", "decimal", "flottant")
BORNES = {
    "tinyint": (-(2**7), 2**7 - 1),
    "smallint": (-(2**15), 2**15 - 1),
    "mediumint": (-(2**23), 2**23 - 1),
    "int": (-(2**31), 2**31 - 1),
    "integer": (-(2**31), 2**31 - 1),
    "bigint": (-(2**63), 2**63 - 1),
    "year": (1901, 2155),
}
_PRECISION = re.compile(r"\((\d+),(\d+)\)")
_PRECISION_PAR_DEFAUT = (10, 0)  # MySQL ; la même borne sert à PostgreSQL, qui n'en a pas
_ANNEE_MIN, _ANNEE_MAX = 1970, 2038
_BOOLEENS = {"true": "true", "t": "true", "1": "true", "false": "false", "f": "false", "0": "false"}
_FONCTIONS_UUID = {"uuid_generate_v4", "gen_random_uuid", "uuid"}
_MAINTENANT = (exp.CurrentTimestamp, exp.Localtimestamp, exp.CurrentDate, exp.CurrentTime, exp.AtTimeZone)
TYPES_LONGS_MYSQL = {"tinytext", "text", "mediumtext", "longtext", "json"}  # défaut entre parenthèses seulement


class DefautInutilisableError(ValueError):
    """Le SGBD refuserait cette valeur par défaut, ou elle n'a pas de traduction sûre."""


def identifiant(nom: str, dialecte: str) -> str:
    """Nom toujours protégé : les mots réservés et la casse passent sans autre règle."""
    marque = "`" if dialecte == "mysql" else '"'
    return marque + nom.replace(marque, marque * 2) + marque


def texte_sql(valeur: str, dialecte: str) -> str:
    """Texte entre apostrophes. MySQL lit la barre oblique inverse comme un échappement : elle y est doublée."""
    if dialecte == "mysql":
        valeur = valeur.replace("\\", "\\\\")
    return "'" + valeur.replace("'", "''") + "'"


def est_sequence(defaut: str | None) -> bool:
    """`nextval('…')` : l'auto-incrémentation de PostgreSQL, telle qu'un dump l'écrit."""
    return (defaut or "").strip().lower().startswith("nextval(")


def _analyser(defaut: str, source: str) -> exp.Expr | None:
    """L'expression, sans parenthèses ni conversion (`'x'::text`) ; None si ce n'est pas une expression SQL."""
    try:
        noeuds = sqlglot.parse(defaut, read=_LECTURE.get(source, "postgres"))
    except SqlglotError:
        return None
    if len(noeuds) != 1:
        return None
    noeud = noeuds[0]
    while isinstance(noeud, exp.Paren | exp.Cast):
        noeud = noeud.this
    return noeud


def _scalaire(noeud: exp.Expr | None) -> str | None:
    """Valeur simple, en texte : chaîne, nombre signé, booléen, bit."""
    if isinstance(noeud, exp.Neg) and isinstance(noeud.this, exp.Literal) and not noeud.this.is_string:
        return f"-{noeud.this.this}"
    if isinstance(noeud, exp.Boolean):
        return "true" if noeud.this else "false"
    if isinstance(noeud, exp.Literal | exp.BitString):
        return str(noeud.this)
    return None


def _fonction(noeud: exp.Expr | None, type_: TypeSql, dialecte: str) -> str | None:
    """Date du jour, instant présent ou identifiant aléatoire, dans les mots du SGBD ; None si ce n'en est pas une."""
    mysql = dialecte == "mysql"
    if isinstance(noeud, _MAINTENANT):
        fraction = "" if type_.fraction is None else f"({type_.fraction})"
        if type_.famille == "date_heure" and not isinstance(noeud, exp.CurrentDate | exp.CurrentTime):
            return f"CURRENT_TIMESTAMP{fraction}"
        mot = {"date": "CURRENT_DATE", "heure": f"CURRENT_TIME{fraction}"}.get(type_.famille)
        return mot and (f"({mot})" if mysql else mot)
    aleatoire = isinstance(noeud, exp.Uuid) or (
        isinstance(noeud, exp.Anonymous) and str(noeud.this).lower() in _FONCTIONS_UUID
    )
    if aleatoire and type_.famille == "uuid":
        return "(UUID())" if mysql else "gen_random_uuid()"
    return None


def _admis(valeur: str, *, condition: bool) -> None:
    if not condition:
        raise ValueError(valeur)


def _instant(valeur: str, type_: TypeSql, dialecte: str) -> None:
    lu = datetime.fromisoformat(valeur)
    _admis(valeur, condition="-" in valeur)
    if dialecte == "mysql":
        # MySQL refuse « Z », et son type timestamp va de 1970 à 2038.
        dans_les_bornes = type_.base != "timestamp" or _ANNEE_MIN < lu.year < _ANNEE_MAX
        _admis(valeur, condition=lu.tzinfo is None and dans_les_bornes)


def _heure(valeur: str) -> None:
    time.fromisoformat(valeur)
    _admis(valeur, condition=":" in valeur)


def precision_decimale(type_: TypeSql) -> tuple[int, int] | None:
    """(précision, échelle) de « decimal(10,2) » ; None si le type n'en porte pas."""
    trouve = _PRECISION.search(type_.texte)
    return (int(trouve[1]), int(trouve[2])) if trouve else None


def _nombre(valeur: str, type_: TypeSql) -> None:
    """Un entier dans les bornes de son type ; un décimal qui tient dans sa précision."""
    if type_.famille == "entier":
        mini, maxi = BORNES[type_.base]
        _admis(valeur, condition=_ENTIER.fullmatch(valeur) is not None and mini <= int(valeur) <= maxi)
        return
    _admis(valeur, condition=_NOMBRE.fullmatch(valeur) is not None)
    if type_.famille == "decimal":
        precision, echelle = precision_decimale(type_) or _PRECISION_PAR_DEFAUT
        _admis(valeur, condition=abs(Decimal(valeur)) < Decimal(10) ** (precision - echelle))


def _texte_admis(valeur: str, type_: TypeSql) -> None:
    assez_court = type_.taille is None or len(valeur) <= type_.taille
    _admis(valeur, condition=assez_court and (type_.famille != "enumeration" or valeur in type_.valeurs))


def _controler(valeur: str, type_: TypeSql, dialecte: str) -> None:
    """Lève ValueError si le SGBD refuserait cette valeur pour ce type, ou si la famille n'en accepte pas."""
    controles: dict[str, Callable[[str], object]] = {
        "texte": lambda v: _texte_admis(v, type_),
        "enumeration": lambda v: _texte_admis(v, type_),
        "date": lambda v: _admis(v, condition=date.fromisoformat(v).isoformat() == v),
        "heure": _heure,
        "date_heure": lambda v: _instant(v, type_, dialecte),
        **dict.fromkeys(_NUMERIQUES, lambda v: _nombre(v, type_)),
        "json": json.loads,
        "uuid": UUID,
    }
    if type_.famille not in controles:
        raise ValueError(valeur)
    controles[type_.famille](valeur)


def _ecrire(valeur: str, type_: TypeSql, dialecte: str) -> str:
    """La valeur, contrôlée puis écrite selon la famille du type."""
    if type_.famille == "booleen" and valeur.lower() in _BOOLEENS:
        return _BOOLEENS[valeur.lower()]
    try:
        _controler(valeur, type_, dialecte)
    except ValueError as erreur:
        raise DefautInutilisableError(valeur) from erreur
    if type_.famille in _NUMERIQUES:
        return valeur
    texte = texte_sql(valeur, dialecte)
    return f"({texte})" if dialecte == "mysql" and type_.base in TYPES_LONGS_MYSQL else texte


def traduire_defaut(defaut: str | None, type_: TypeSql, dialecte: str, source: str) -> str | None:
    """Valeur par défaut à écrire, ou None s'il n'y en a pas. Lève DefautInutilisableError si elle est inutilisable."""
    brut = (defaut or "").strip()
    if not brut:
        return None
    noeud = _analyser(brut, source)
    if isinstance(noeud, exp.Null):
        return None
    fonction = _fonction(noeud, type_, dialecte)
    if fonction:
        return fonction
    valeur = _scalaire(noeud)
    if valeur is None:
        # Un texte saisi sans apostrophes : « actif », « en attente », « l'été ».
        if type_.famille not in {"texte", "enumeration"} or not isinstance(noeud, exp.Column | exp.Alias | None):
            raise DefautInutilisableError(brut)
        valeur = brut
    return _ecrire(valeur, type_, dialecte)
