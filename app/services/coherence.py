"""Vérification complète de la cohérence du schéma (CU 2.5, DRAFTDB-18).

Cahier des charges, § 3.3.5 : noms en double, tables sans clé primaire, clés étrangères de types incompatibles, mots
réservés de MySQL et PostgreSQL, colonnes orphelines ; les problèmes sont classés en erreurs et avertissements. Le
dossier (§ 5) y ajoute la cible d'une clé étrangère (RG-13), que l'import ne contrôle pas.

Fonctions pures, sur le diagramme déjà reconstitué (services/lecture.py) : rien n'est lu en base, rien n'est écrit.
"""

from collections.abc import Iterable

from app.schemas.avertissements import (
    Avertissement,
    avertissement_nom,
    avertissement_sans_cle_primaire,
    avertissement_types,
)
from app.schemas.coherence import RapportCoherence
from app.schemas.regles import cle_nom
from app.services.relations import a_une_cle_etrangere, sens_du_serveur


def _alerte(code: str, id_element: str, message: str) -> Avertissement:
    return Avertissement(code=code, id_element=id_element, message=message)


def _cles(table: dict) -> list[dict]:
    return [champ for champ in table["fields"] if champ["primaryKey"]]


def _noms_en_double(elements: Iterable[dict], nature: str) -> list[Avertissement]:
    """RG-10 : chaque élément dont le nom (et le schéma SQL, pour une table) est déjà pris par un précédent."""
    vus: set[tuple[str, str]] = set()
    alertes = []
    for element in elements:
        cle = (cle_nom(element.get("schema")), cle_nom(element["name"]))
        if cle in vus:
            alertes.append(
                _alerte(
                    "NOM_EN_DOUBLE",
                    element["id"],
                    f"Le nom de {nature} {element['name']!r} est utilisé plusieurs fois "
                    "(sans tenir compte de la casse, RG-10).",
                ),
            )
        vus.add(cle)
    return alertes


def _verifier_table(table: dict) -> tuple[list[Avertissement], list[Avertissement]]:
    """Erreurs et avertissements d'une table seule."""
    erreurs = _noms_en_double(table["fields"], f"colonne de la table {table['name']!r}")
    # Une vue ne peut pas avoir de clé primaire : la signaler serait une alerte impossible à corriger.
    alertes = [] if _cles(table) or table["isView"] else [avertissement_sans_cle_primaire(table["id"], table["name"])]
    noms = [avertissement_nom(table["name"], "table", table["id"])]
    noms += [avertissement_nom(champ["name"], "colonne", champ["id"]) for champ in table["fields"]]
    return erreurs, alertes + [alerte for alerte in noms if alerte]


def _verifier_cle_etrangere(
    relation: dict,
    tables: dict[str, dict],
) -> tuple[list[Avertissement], list[Avertissement]]:
    """RG-13 : la cible est unique et les types sont compatibles. `relation` est dans le sens du serveur."""
    table_source, table_cible = tables[relation["sourceTableId"]], tables[relation["targetTableId"]]
    source = next(c for c in table_source["fields"] if c["id"] == relation["sourceFieldId"])
    cible = next(c for c in table_cible["fields"] if c["id"] == relation["targetFieldId"])
    nom_cible = f"{table_cible['name']}.{cible['name']}"

    erreurs: list[Avertissement] = []
    alertes: list[Avertissement] = []
    if not (cible["unique"] or (cible["primaryKey"] and len(_cles(table_cible)) == 1)):
        erreurs.append(
            _alerte(
                "CIBLE_NON_UNIQUE",
                relation["id"],
                f"La relation {relation['name']!r} référence {nom_cible}, qui n'est ni unique ni clé primaire à elle "
                "seule : la clé étrangère sera refusée dans le script SQL (RG-13).",
            ),
        )
    types = avertissement_types(
        relation["id"],
        source["type"]["id"],
        cible["type"]["id"],
        nom_source=f"{table_source['name']}.{source['name']}",
        nom_cible=nom_cible,
    )
    if types:
        (erreurs if types.code == "TYPE_INCOMPATIBLE" else alertes).append(types)
    return erreurs, alertes


def _relations_en_double(relations: list[dict]) -> list[Avertissement]:
    """Relations qui relient les deux mêmes colonnes, dans le même sens, qu'une relation précédente."""
    premieres: dict[tuple[str, str], str] = {}
    alertes = []
    for relation in relations:
        colonnes = (relation["sourceFieldId"], relation["targetFieldId"])
        if colonnes in premieres:
            alertes.append(
                _alerte(
                    "RELATION_EN_DOUBLE",
                    relation["id"],
                    f"La relation {relation['name']!r} relie les mêmes colonnes que {premieres[colonnes]!r}.",
                ),
            )
        premieres.setdefault(colonnes, relation["name"])
    return alertes


def _noms_de_reference(table: dict) -> set[str]:
    """Noms qu'une autre table donne d'habitude à la colonne qui référence celle-ci.

    `clients.id` : client_id, clients_id, id_client, id_clients. Une clé qui nomme déjà sa table (`clients.id_client`)
    garde souvent le même nom. Vide sans clé primaire simple : il n'y a alors pas une colonne à référencer.
    """
    cles = _cles(table)
    if len(cles) != 1:
        return set()
    cle, nom = cle_nom(cles[0]["name"]), cle_nom(table["name"])
    tables = {nom, nom.removesuffix("s")} - {""}
    noms = {f"{t}_{c}" for t in tables for c in ("id", cle)} | {f"{c}_{t}" for t in tables for c in ("id", cle)}
    return noms | ({cle} if any(t in cle for t in tables) else set())


def _colonnes_orphelines(tables: list[dict], relations: list[dict]) -> list[Avertissement]:
    """Colonnes nommées comme une référence à une autre table, mais qu'aucune relation ne relie.

    Choix à valider : le cahier des charges cite les « colonnes orphelines » sans les définir. La clé primaire simple
    d'une table n'est jamais signalée : elle identifie sa propre table.
    """
    reliees = {relation[bout] for relation in relations for bout in ("sourceFieldId", "targetFieldId")}
    references: dict[str, list[dict]] = {}
    for table in tables:
        for nom in _noms_de_reference(table):
            references.setdefault(nom, []).append(table)

    alertes = []
    for table in tables:
        cles = _cles(table)
        propre_cle = cles[0]["id"] if len(cles) == 1 else None
        for champ in table["fields"]:
            visees = [t["name"] for t in references.get(cle_nom(champ["name"]), []) if t["id"] != table["id"]]
            if visees and champ["id"] not in reliees and champ["id"] != propre_cle:
                alertes.append(
                    _alerte(
                        "COLONNE_ORPHELINE",
                        champ["id"],
                        f"La colonne {table['name']}.{champ['name']} semble référencer la table {visees[0]!r}, "
                        "mais aucune relation ne la relie.",
                    ),
                )
    return alertes


def verifier_schema(diagramme: dict) -> RapportCoherence:
    """Applique toutes les règles au diagramme (format ChartDB, éléments supprimés déjà exclus, RG-15)."""
    tables = diagramme["tables"]
    relations = [sens_du_serveur(relation) for relation in diagramme["relationships"]]
    par_id = {table["id"]: table for table in tables}

    erreurs = _noms_en_double(tables, "table") + _noms_en_double(relations, "relation")
    avertissements = []
    resultats = [_verifier_table(table) for table in tables]
    # « plusieurs à plusieurs » n'a pas de clé étrangère : ni la cible ni les types ne comptent.
    resultats += [_verifier_cle_etrangere(relation, par_id) for relation in relations if a_une_cle_etrangere(relation)]
    for erreurs_element, alertes_element in resultats:
        erreurs += erreurs_element
        avertissements += alertes_element
    avertissements += _relations_en_double(relations) + _colonnes_orphelines(tables, relations)
    return RapportCoherence(erreurs=erreurs, avertissements=avertissements)
