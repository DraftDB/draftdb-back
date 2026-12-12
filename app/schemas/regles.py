"""Règles de nommage (RG-10 précisée).

Cahier des charges, § 3.3.1.4 : « les noms respectent les règles de MySQL et de PostgreSQL
(caractères autorisés, longueur, mots réservés) ». Le serveur applique ces règles :

- **refus (422)** pour ce qu'aucun script SQL ne pourrait reprendre proprement : nom vide ou bordé
  d'espaces, caractère de contrôle, guillemet droit ou accent grave (les deux SGBD s'en servent
  pour protéger les noms), plus de 63 octets (limite de PostgreSQL ; MySQL accepte 64) ;

Deux tables d'un même schéma SQL, ou deux colonnes d'une même table, ne peuvent pas porter le même
nom **sans tenir compte de la casse** : « Client » et « client » sont la même table pour PostgreSQL
(noms non protégés) et pour MySQL sous Windows et macOS.
"""

from app.schemas.types_colonnes import normaliser_type

LONGUEUR_MAX_OCTETS = 63
_CARACTERE_CONTROLE_UNICODE = 127
_SEUIL_CARACTERE_UNICODE = 32


def verifier_nom(nom: str) -> str:
    """Validateur Pydantic des noms : lève ValueError (donc 422) si le nom est inutilisable en SQL."""
    if not nom.strip():
        raise ValueError("Le nom ne peut pas être vide (nom vide ou fait d'espaces).")
    if nom != nom.strip():
        raise ValueError(f"Le nom {nom!r} commence ou finit par un espace.")
    if any(ord(c) < _SEUIL_CARACTERE_UNICODE or ord(c) == _CARACTERE_CONTROLE_UNICODE for c in nom):
        raise ValueError(f"Le nom {nom!r} contient un caractère de contrôle.")
    if '"' in nom or "`" in nom:
        raise ValueError(f'Le nom {nom!r} contient un guillemet (" ou `), interdit dans un nom (RG-10).')
    if len(nom.encode("utf-8")) > LONGUEUR_MAX_OCTETS:
        raise ValueError(f"Le nom {nom!r} dépasse {LONGUEUR_MAX_OCTETS} octets (limite de PostgreSQL, RG-10).")
    return nom


def cle_nom(nom: str | None) -> str:
    """Clé de comparaison des noms pour RG-10 : sans tenir compte de la casse (même règle que lower() en SQL)."""
    return (nom or "").lower()


# --- Relations (CU 2.4) ------------------------------------------------------------------------------
# RG-13 demande des types « compatibles » entre la colonne source et la colonne cible, mais le dossier ne
# définit pas la compatibilité (point à valider avec l'équipe). Proposition minimale : deux types sont
# compatibles s'ils sont de la même famille. Les tailles (varchar(50) / varchar(100)) ne sont pas comparées.
# C'est le SEUL endroit à modifier si l'équipe choisit une autre définition.
FAMILLES_TYPES: dict[str, frozenset[str]] = {
    "entier": frozenset({
        "int",
        "integer",
        "smallint",
        "bigint",
        "tinyint",
        "mediumint",
        "int2",
        "int4",
        "int8",
        "serial",
        "smallserial",
        "bigserial",
    }),
    "decimal": frozenset({"decimal", "numeric", "money"}),
    "flottant": frozenset({"float", "double", "real", "double_precision", "double precision", "float4", "float8"}),
    "texte": frozenset({
        "char",
        "varchar",
        "text",
        "tinytext",
        "mediumtext",
        "longtext",
        "character",
        "character varying",
    }),
    "binaire": frozenset({"binary", "varbinary", "blob", "tinyblob", "mediumblob", "longblob", "bytea"}),
    "date_heure": frozenset({
        "timestamp",
        "timestamptz",
        "datetime",
        "timestamp with time zone",
        "timestamp without time zone",
    }),
    "booleen": frozenset({"boolean", "bool"}),
}
_FAMILLE_DU_TYPE = {type_: famille for famille, types in FAMILLES_TYPES.items() for type_ in types}


def compatibilite_types(type_a: str, type_b: str) -> str:
    """RG-13 : « identique », « compatible » (même famille de types) ou « incompatible ».

    La casse et les espaces en bordure sont ignorés. Un type hors des familles (uuid, date, json, type
    personnalisé...) n'est compatible qu'avec lui-même.
    """
    a, b = normaliser_type(type_a), normaliser_type(type_b)
    if a == b:
        return "identique"
    famille = _FAMILLE_DU_TYPE.get(a)
    return "compatible" if famille is not None and famille == _FAMILLE_DU_TYPE.get(b) else "incompatible"
