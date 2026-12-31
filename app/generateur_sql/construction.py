"""Du diagramme ChartDB au schéma d'un SGBD (P1, P5).

Ce qui n'a pas de traduction exacte est remplacé ou laissé de côté, toujours avec un avertissement : le script doit
s'exécuter sans retouche (EX-03, EX-09), et le responsable doit savoir ce qui diffère de son schéma.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace

from app.generateur_sql.modele import Cle, CleEtrangere, Colonne, Schema, Table, TypePersonnalise, TypeSql
from app.generateur_sql.types import traduire_type
from app.generateur_sql.valeurs import DefautInutilisableError, est_sequence, traduire_defaut
from app.schemas.avertissements import Avertissement
from app.schemas.types_colonnes import normaliser_type
from app.services.relations import a_une_cle_etrangere, sens_du_serveur

NOM_MAX_OCTETS = 63
CLE_MYSQL_MAX_OCTETS = 3072  # InnoDB
OCTETS_PAR_CARACTERE = 4  # utf8mb4
PREFIXE_MYSQL = 255
_LONGS_MYSQL = {
    **dict.fromkeys(("tinytext", "text", "mediumtext", "longtext"), "varchar"),
    **dict.fromkeys(("tinyblob", "blob", "mediumblob", "longblob"), "varbinary"),
}
_GEOMETRIQUES = {"point", "line", "lseg", "box", "path", "polygon", "circle"}
_SANS_INDEX = {
    "postgresql": _GEOMETRIQUES | {"json", "xml"},
    "mysql": {"json", "geometry", "point", "linestring", "polygon", "geometrycollection"}
    | {"multipoint", "multilinestring", "multipolygon"},
}
_INTERVALLES = {"int4range", "int8range", "numrange", "tsrange", "tstzrange", "daterange"}
_INDEX_POSTGRESQL = {
    "gin": {"jsonb", "tsvector"},
    "gist": {"point", "box", "polygon", "circle", "tsvector", "tsquery"} | _INTERVALLES,
    "spgist": {"point", "box", "polygon", "text", "varchar"} | _INTERVALLES,
}
_BRIN = {"entier", "flottant", "texte", "uuid", "date", "heure", "date_heure"}  # familles que brin sait résumer
_INTERCLASSEMENT = re.compile(r"[A-Za-z0-9_.@-]+", re.ASCII)


def _nom_court(nom: str) -> str:
    """Nom d'au plus 63 octets : coupé, avec une empreinte pour rester unique."""
    if len(nom.encode()) <= NOM_MAX_OCTETS:
        return nom
    empreinte = hashlib.sha256(nom.encode()).hexdigest()[:8]
    return nom.encode()[: NOM_MAX_OCTETS - 9].decode(errors="ignore") + "_" + empreinte


def _tri(element: Mapping) -> tuple[str, str, str, str]:
    return (element.get("schema") or "", element["name"].lower(), element["name"], element["id"])


class _Constructeur:  # pylint: disable=too-many-instance-attributes
    """Un export : garde les avertissements au fil des étapes."""

    def __init__(self, diagramme: dict, dialecte: str) -> None:
        self.dialecte = dialecte
        self.mysql = dialecte == "mysql"
        self.source = diagramme.get("databaseType") or "generic"
        self.personnalises = {
            normaliser_type(t["name"]): t
            for t in diagramme.get("customTypes") or []
            if isinstance(t, dict) and isinstance(t.get("name"), str)
        }
        self.avertissements: list[Avertissement] = []
        self.tables = self._tables(diagramme.get("tables") or [])
        self.champs = {champ["id"]: champ for table in self.tables for champ in table["fields"]}
        self.noms = {
            champ["id"]: f"{table['name']}.{champ['name']}" for table in self.tables for champ in table["fields"]
        }
        self.relations = self._relations(diagramme.get("relationships") or [])
        self.types = {
            id_: traduire_type(champ, dialecte, self.source, self.personnalises) for id_, champ in self.champs.items()
        }

    def signaler(self, code: str, id_element: str, message: str) -> None:
        self.avertissements.append(Avertissement(code=code, id_element=id_element, message=message))

    # --- Ce qui entre dans le script ---------------------------------------------------------------

    def _tables(self, tables: list[dict]) -> list[dict]:
        retenues = []
        for table in sorted(tables, key=_tri):
            if table.get("isView"):
                message = f"La vue {table['name']!r} n'est pas dans le script : DraftDB ne connaît pas sa requête."
                self.signaler("VUE_IGNOREE", table["id"], message)
            elif self.mysql and not table["fields"]:
                message = f"La table {table['name']!r} n'a aucune colonne : MySQL la refuserait, elle est ignorée."
                self.signaler("TABLE_SANS_COLONNE", table["id"], message)
            else:
                retenues.append(table)
        if not self.mysql:
            return retenues
        homonymes = Counter(table["name"].lower() for table in retenues)
        return [self._sans_schema(table, homonyme=homonymes[table["name"].lower()] > 1) for table in retenues]

    def _sans_schema(self, table: dict, *, homonyme: bool) -> dict:
        """MySQL n'a pas de schéma dans une base : deux tables de même nom sont distinguées par leur préfixe."""
        if not homonyme or not table.get("schema"):
            return {**table, "schema": None}
        nom = _nom_court(f"{table['schema']}_{table['name']}")
        self.signaler(
            "TABLE_RENOMMEE",
            table["id"],
            f"La table {table['schema']}.{table['name']} devient {nom!r} : MySQL n'a pas de schéma dans une base.",
        )
        return {**table, "schema": None, "name": nom}

    def _relations(self, relations: list[dict]) -> list[dict]:
        retenues = []
        for relation in sorted(map(sens_du_serveur, relations), key=_tri):
            if not {relation["sourceFieldId"], relation["targetFieldId"]} <= self.champs.keys():
                continue  # vue ou table ignorée, déjà signalée
            if a_une_cle_etrangere(relation):
                retenues.append(relation)
                continue
            message = f"La relation {relation['name']!r}, plusieurs à plusieurs, demande une table d'association."
            self.signaler("RELATION_SANS_CLE_ETRANGERE", relation["id"], message)
        return retenues

    # --- Types -------------------------------------------------------------------------------------

    def adapter_types(self) -> None:
        """Signale les types remplacés, puis les accorde aux clés étrangères et aux clés."""
        for id_, type_ in self.types.items():
            if type_.remplace:
                message = (
                    f"Le type {self.champs[id_]['type']['id']!r} de {self.noms[id_]} est remplacé par {type_.texte}."
                )
                self.signaler("TYPE_REMPLACE", id_, message)
        self._accorder_cles_etrangeres()
        if self.mysql:
            for table in self.tables:
                for cle in self._cles_strictes(table):
                    self._raccourcir(cle)

    def _adapter(self, id_: str, type_: TypeSql, raison: str) -> None:
        self.types[id_] = type_
        self.signaler("TYPE_ADAPTE", id_, f"La colonne {self.noms[id_]} devient {type_.texte} : {raison}.")

    def _accorder_cles_etrangeres(self) -> None:
        """MySQL exige le même type aux deux bouts (hors textes) ; PostgreSQL, seulement pour la monnaie."""
        cibles = {relation["sourceFieldId"]: relation["targetFieldId"] for relation in self.relations}
        for id_, directe in cibles.items():
            cible, vus = directe, {id_}
            while cible in cibles and cible not in vus:  # une clé étrangère peut référencer une clé étrangère
                vus.add(cible)
                cible = cibles[cible]
            type_, attendu = self.types[id_], self.types[cible]
            strict = self.mysql or "money" in {type_.texte, attendu.texte}
            if strict and attendu.famille not in {"texte", "binaire"} and type_.texte != attendu.texte:
                self._adapter(id_, replace(attendu, auto=type_.auto), f"même type que {self.noms[cible]}")

    def _cles_strictes(self, table: dict) -> list[list[str]]:
        """Clés dont MySQL refuse un préfixe : primaire, uniques, et bouts des clés étrangères."""
        champs = table["fields"]
        bouts = {relation[bout] for relation in self.relations for bout in ("sourceFieldId", "targetFieldId")}
        return [
            [champ["id"] for champ in champs if champ["primaryKey"]],
            *([champ["id"]] for champ in champs if champ["unique"] or champ["id"] in bouts),
            *(index["fieldIds"] for index in table.get("indexes", []) if index["unique"]),
        ]

    def _raccourcir(self, cle: list[str]) -> None:
        """Une clé MySQL ne porte pas sur un texte entier, et tient en 3072 octets."""
        for id_ in cle:
            type_ = self.types[id_]
            court = _LONGS_MYSQL.get(type_.base)
            if court:
                adapte = TypeSql(f"{court}({PREFIXE_MYSQL})", type_.famille, PREFIXE_MYSQL)
                self._adapter(id_, adapte, "MySQL n'indexe pas un texte entier")
        if self._octets(cle) > CLE_MYSQL_MAX_OCTETS:
            longs = [id_ for id_ in cle if self.types[id_].base in {"varchar", "varbinary"}]
            permis = CLE_MYSQL_MAX_OCTETS // OCTETS_PAR_CARACTERE // len(cle)
            for id_ in longs:
                type_ = self.types[id_]
                if (type_.taille or 0) > permis:
                    adapte = replace(type_, texte=f"{type_.base}({permis})", taille=permis)
                    self._adapter(id_, adapte, "une clé MySQL ne dépasse pas 3072 octets")

    def _octets(self, cle: Iterable[str]) -> int:
        return sum((self.types[id_].taille or 2) * OCTETS_PAR_CARACTERE for id_ in cle)

    # --- Colonnes ----------------------------------------------------------------------------------

    def _auto(self, table: dict) -> set[str]:
        """Colonnes auto-incrémentées. MySQL n'en accepte qu'une par table, en tête d'une clé."""
        demandees = [
            champ
            for champ in table["fields"]
            if champ["increment"] or self.types[champ["id"]].auto or est_sequence(champ.get("default"))
        ]
        en_tete = {champ["id"] for champ in table["fields"] if champ["unique"]}
        en_tete |= {index["fieldIds"][0] for index in table.get("indexes", []) if index["fieldIds"]}
        en_tete |= {cle[0] for cle in [self._ordre_cle_primaire(table)] if cle}
        retenues: set[str] = set()
        for champ in demandees:
            possible = self.types[champ["id"]].famille == "entier"
            if self.mysql:
                possible = possible and not retenues and champ["id"] in en_tete
            if possible:
                retenues.add(champ["id"])
            else:
                message = f"{self.noms[champ['id']]} n'est pas auto-incrémentée : le SGBD ne l'accepte pas ici."
                self.signaler("AUTO_INCREMENT_IGNORE", champ["id"], message)
        return retenues

    def _defaut(self, champ: dict, *, auto: bool) -> str | None:
        defaut = champ.get("default")
        if auto or est_sequence(defaut):
            return None
        try:
            return traduire_defaut(defaut, self.types[champ["id"]], self.dialecte, self.source)
        except DefautInutilisableError:
            message = f"La valeur par défaut {defaut!r} de {self.noms[champ['id']]} n'est pas reprise."
            self.signaler("DEFAUT_IGNORE", champ["id"], message)
            return None

    def _colonnes(self, table: dict) -> tuple[Colonne, ...]:
        auto = self._auto(table)
        colonnes = []
        for champ in table["fields"]:
            interclassement = champ.get("collation")
            # Les interclassements n'ont pas les mêmes noms d'un SGBD à l'autre.
            garde = self.source == self.dialecte and self.types[champ["id"]].famille == "texte"
            if not garde or not _INTERCLASSEMENT.fullmatch(interclassement or ""):
                interclassement = None
            colonnes.append(
                Colonne(
                    id=champ["id"],
                    nom=champ["name"],
                    type=self.types[champ["id"]],
                    nullable=champ["nullable"] and champ["id"] not in auto and not champ["primaryKey"],
                    auto=champ["id"] in auto,
                    defaut=self._defaut(champ, auto=champ["id"] in auto),
                    interclassement=interclassement,
                    commentaire=champ.get("comments") or "",
                ),
            )
        return tuple(colonnes)

    # --- Clés et index -----------------------------------------------------------------------------

    @staticmethod
    def _ordre_cle_primaire(table: dict) -> list[str]:
        """Colonnes de la clé primaire, dans l'ordre de son index s'il existe."""
        colonnes = [champ["id"] for champ in table["fields"] if champ["primaryKey"]]
        for index in table.get("indexes", []):
            if index.get("isPrimaryKey") and sorted(index["fieldIds"]) == sorted(colonnes):
                return list(index["fieldIds"])
        return colonnes

    def _indexable(self, colonnes: Iterable[str]) -> bool:
        return not any(self.types[id_].base in _SANS_INDEX[self.dialecte] for id_ in colonnes)

    def cle_primaire(self, table: dict, pris: set[str]) -> Cle | None:
        colonnes = self._ordre_cle_primaire(table)
        if not colonnes:
            return None
        if not self._indexable(colonnes):
            message = (
                f"La clé primaire de {table['name']!r} n'est pas reprise : un de ses types ne peut pas être une clé."
            )
            self.signaler("INDEX_IGNORE", table["id"], message)
            return None
        noms = [index["name"] for index in table.get("indexes", []) if index.get("isPrimaryKey")]
        nom = self._nom_libre(noms[0] if noms else f"{table['name']}_pkey", pris)
        return Cle(f"{table['id']}:pk", nom, tuple((id_, None) for id_ in colonnes), unique=True, contrainte=True)

    @staticmethod
    def _nom_libre(nom: str, pris: set[str]) -> str:
        """Nom libre, « nom_2 » sinon. Dans PostgreSQL, tables, clés et index d'un schéma partagent leurs noms."""
        candidat, rang = _nom_court(nom), 1
        while candidat.lower() in pris:
            rang += 1
            candidat = _nom_court(f"{nom}_{rang}")
        pris.add(candidat.lower())
        return candidat

    def index(self, table: dict, cle_primaire: Cle | None, pris: set[str]) -> tuple[Cle, ...]:
        """Contraintes d'unicité des colonnes, puis index de la table."""
        declares = sorted(
            (index for index in table.get("indexes", []) if index["fieldIds"] and not index.get("isPrimaryKey")),
            key=_tri,
        )
        deja_uniques = [index["fieldIds"] for index in declares if index["unique"]]
        if cle_primaire:
            deja_uniques.append([id_ for id_, _ in cle_primaire.colonnes])
        cles = []
        for champ in table["fields"]:
            if champ["unique"] and [champ["id"]] not in deja_uniques:
                nom = f"{table['name']}_{champ['name']}_key"
                cles.append(self._cle(f"{champ['id']}:unique", nom, [champ["id"]], pris, unique=True, contrainte=True))
        for index in declares:
            methode = self._methode(index)
            cles.append(
                self._cle(index["id"], index["name"], index["fieldIds"], pris, unique=index["unique"], methode=methode),
            )
        return tuple(cle for cle in cles if cle)

    def _cle(  # ruff: ignore[too-many-arguments]  # pylint: disable=too-many-arguments
        self,
        id_: str,
        nom: str,
        colonnes: list[str],
        pris: set[str],
        *,
        unique: bool,
        contrainte: bool = False,
        methode: str | None = None,
    ) -> Cle | None:
        if methode not in _INDEX_POSTGRESQL and not self._indexable(colonnes):
            message = f"L'index {nom!r} n'est pas repris : le SGBD n'indexe pas le type d'une de ses colonnes."
            self.signaler("INDEX_IGNORE", id_.removesuffix(":unique"), message)
            return None
        prefixes = self._prefixes(colonnes) if self.mysql and not unique else dict.fromkeys(colonnes)
        nom = self._nom_libre(nom, pris)
        return Cle(id_, nom, tuple((c, prefixes[c]) for c in colonnes), unique, contrainte, methode)

    def _prefixes(self, colonnes: list[str]) -> dict[str, int | None]:
        """Longueurs indexées par MySQL : seulement pour un texte long, ou si la clé dépasserait sa limite."""
        trop_longue = self._octets(colonnes) > CLE_MYSQL_MAX_OCTETS
        permis = min(PREFIXE_MYSQL, CLE_MYSQL_MAX_OCTETS // OCTETS_PAR_CARACTERE // len(colonnes))
        return {
            id_: permis
            if self.types[id_].base in _LONGS_MYSQL or (trop_longue and (self.types[id_].taille or 0) > permis)
            else None
            for id_ in colonnes
        }

    def _methode(self, index: dict) -> str | None:
        """Méthode d'index de PostgreSQL, si elle convient aux colonnes ; sinon l'index ordinaire, signalé."""
        methode = (index.get("type") or "").lower()
        if self.mysql or self.source != "postgresql" or methode in {"", "btree"}:
            return None
        bases = {self.types[id_].base for id_ in index["fieldIds"]}
        if methode in _INDEX_POSTGRESQL:
            convient = not index["unique"] and bases <= _INDEX_POSTGRESQL[methode]
        else:
            familles = {self.types[id_].famille for id_ in index["fieldIds"]}
            hachable = methode == "hash" and len(index["fieldIds"]) == 1 and self._indexable(index["fieldIds"])
            convient = not index["unique"] and (hachable or (methode == "brin" and familles <= _BRIN))
        if convient:
            return methode
        message = f"L'index {index['name']!r} devient un index ordinaire : {methode} ne convient pas à ses colonnes."
        self.signaler("INDEX_ADAPTE", index["id"], message)
        return None

    # --- Assemblage --------------------------------------------------------------------------------

    def _types_personnalises(self) -> tuple[TypePersonnalise, ...]:
        if self.mysql:
            return ()
        types = []
        for type_ in self.personnalises.values():
            schema = type_.get("schema") if type_.get("schema") != "public" else None
            if type_.get("kind") == "enum":
                types.append(TypePersonnalise(schema or None, type_["name"], tuple(type_.get("values") or ())))
                continue
            champs = tuple(
                (
                    champ["field"],
                    traduire_type(
                        {"type": {"id": champ["type"]}},
                        self.dialecte,
                        self.source,
                        self.personnalises,
                    ).texte,
                )
                for champ in type_.get("fields") or ()
            )
            types.append(TypePersonnalise(schema or None, type_["name"], None, champs))
        return tuple(sorted(types, key=lambda t: (t.valeurs is None, t.schema or "", t.nom)))  # énumérations d'abord

    def _cles_etrangeres(self, tables: tuple[Table, ...]) -> tuple[CleEtrangere, ...]:
        uniques = {
            cle.colonnes[0][0]
            for table in tables
            for cle in (table.cle_primaire, *table.index)
            if cle and cle.unique and len(cle.colonnes) == 1
        }
        cles = []
        for relation in self.relations:
            if relation["targetFieldId"] not in uniques:
                message = f"La clé étrangère {relation['name']!r} n'est pas reprise : sa cible n'a plus de clé."
                self.signaler("CLE_ETRANGERE_IGNOREE", relation["id"], message)
                continue
            cles.append(
                CleEtrangere(
                    id=relation["id"],
                    nom=relation["name"],
                    id_table=relation["sourceTableId"],
                    id_colonne=relation["sourceFieldId"],
                    id_table_cible=relation["targetTableId"],
                    id_colonne_cible=relation["targetFieldId"],
                ),
            )
        return tuple(cles)

    def construire(self) -> Schema:
        self.adapter_types()
        # Noms déjà pris : par schéma dans PostgreSQL, par table dans MySQL.
        pris: dict[str, set[str]] = {}
        espace = {t["id"]: t["id"] if self.mysql else self._schema(t) or "" for t in self.tables}
        for table in self.tables:
            pris.setdefault(espace[table["id"]], set()).update(set() if self.mysql else {table["name"].lower()})
        colonnes = {table["id"]: self._colonnes(table) for table in self.tables}
        primaires = {table["id"]: self.cle_primaire(table, pris[espace[table["id"]]]) for table in self.tables}
        tables = tuple(
            Table(
                id=table["id"],
                schema=self._schema(table),
                nom=table["name"],
                colonnes=colonnes[table["id"]],
                cle_primaire=primaires[table["id"]],
                index=self.index(table, primaires[table["id"]], pris[espace[table["id"]]]),
                commentaire=table.get("comments") or "",
            )
            for table in self.tables
        )
        cles_etrangeres = self._cles_etrangeres(tables)
        types = self._types_personnalises()
        return Schema(self.dialecte, types, tables, cles_etrangeres, tuple(self.avertissements))

    @staticmethod
    def _schema(table: dict) -> str | None:
        """« public » est le schéma par défaut de PostgreSQL : inutile de l'écrire."""
        schema = table.get("schema")
        return schema if schema and schema != "public" else None


def construire(diagramme: dict, dialecte: str) -> Schema:
    """Schéma du diagramme dans ce SGBD. L'ordre des tables et des relations du diagramme ne change rien."""
    return _Constructeur(diagramme, dialecte).construire()
