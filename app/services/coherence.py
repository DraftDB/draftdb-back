"""Vérification complète de la cohérence du schéma (CU 2.5, DRAFTDB-18 ; dossier V1.6, § 4.16).

Règles et gravité : § 4.16.4. S'y ajoutent les noms de relations en double (RG-10), les types différents mais
compatibles et les relations en double, déjà signalés à l'ajout d'une relation (CU 2.4).
"""

from collections.abc import Iterable
from uuid import UUID

from app.repositories import Depots
from app.schemas.avertissements import (
    Avertissement,
    avertissement_nom,
    avertissement_sans_cle_primaire,
    avertissement_type_inconnu,
    avertissement_types,
)
from app.schemas.coherence import Coherence, RapportCoherence
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.regles import cle_nom
from app.schemas.types_colonnes import noms_types_personnalises, normaliser_type, types_admis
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


def _verifier_table(
    table: dict,
    dialecte: str,
    admis: frozenset[str],
) -> tuple[list[Avertissement], list[Avertissement]]:
    """Erreurs et avertissements d'une table seule."""
    erreurs = _noms_en_double(table["fields"], f"colonne de la table {table['name']!r}")
    # Une vue est signalée comme une table (§ 4.16.10).
    alertes = [] if _cles(table) else [avertissement_sans_cle_primaire(table["id"], table["name"])]
    noms = [avertissement_nom(table["name"], "table", table["id"])]
    noms += [avertissement_nom(champ["name"], "colonne", champ["id"]) for champ in table["fields"]]
    types = [
        avertissement_type_inconnu(
            champ["id"],
            champ["type"]["id"],
            nom=f"{table['name']}.{champ['name']}",
            dialecte=dialecte,
        )
        for champ in table["fields"]
        if normaliser_type(champ["type"]["id"]) not in admis
    ]
    return erreurs, alertes + [alerte for alerte in noms if alerte] + types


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


def _colonnes_orphelines(tables: list[dict], relations: list[dict]) -> list[Avertissement]:
    """Colonnes isolées (§ 4.16.4) : ni clé primaire, ni reliée par une relation, ni couverte par un index.

    Une colonne unique est couverte : MySQL et PostgreSQL créent un index pour garantir l'unicité.
    """
    reliees = {relation[bout] for relation in relations for bout in ("sourceFieldId", "targetFieldId")}
    alertes = []
    for table in tables:
        indexees = {id_colonne for index in table.get("indexes", []) for id_colonne in index["fieldIds"]}
        alertes += [
            _alerte(
                "COLONNE_ORPHELINE",
                champ["id"],
                f"La colonne {table['name']}.{champ['name']} est isolée : ni clé, ni relation, ni index.",
            )
            for champ in table["fields"]
            if not (champ["primaryKey"] or champ["unique"]) and champ["id"] not in reliees | indexees
        ]
    return alertes


def verifier_schema(diagramme: dict) -> RapportCoherence:
    """Applique toutes les règles au diagramme (format ChartDB, éléments supprimés déjà exclus, RG-15)."""
    tables = diagramme["tables"]
    relations = [sens_du_serveur(relation) for relation in diagramme["relationships"]]
    par_id = {table["id"]: table for table in tables}
    dialecte = diagramme.get("databaseType", "generic")
    admis = types_admis(dialecte, noms_types_personnalises(diagramme.get("customTypes")))

    erreurs = _noms_en_double(tables, "table") + _noms_en_double(relations, "relation")
    avertissements = []
    resultats = [_verifier_table(table, dialecte, admis) for table in tables]
    # « plusieurs à plusieurs » n'a pas de clé étrangère : ni la cible ni les types ne comptent.
    resultats += [_verifier_cle_etrangere(relation, par_id) for relation in relations if a_une_cle_etrangere(relation)]
    for erreurs_element, alertes_element in resultats:
        erreurs += erreurs_element
        avertissements += alertes_element
    avertissements += _relations_en_double(relations) + _colonnes_orphelines(tables, relations)
    return RapportCoherence(erreurs=erreurs, avertissements=avertissements)


async def verifier_coherence(depots: Depots, projet: ProjetOuvertComplet, id_utilisateur: UUID) -> Coherence:
    """Vérifie le schéma courant et inscrit la vérification au journal d'activité (§ 4.16.9), seule écriture."""
    rapport = verifier_schema(projet.diagramme)
    await depots.historique.inscrire_evenement(
        "VERIFICATION",
        {
            "numero_sequence": projet.numero_sequence,
            "nb_erreurs": len(rapport.erreurs),
            "nb_avertissements": len(rapport.avertissements),
        },
        id_utilisateur,
        projet.id_projet,
    )
    return Coherence(
        numero_sequence=projet.numero_sequence,
        erreurs=rapport.erreurs,
        avertissements=rapport.avertissements,
    )
