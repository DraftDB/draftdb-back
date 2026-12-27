"""Modification d'une table et de ses colonnes (CU 2.2, DRAFTDB-15).

Six changements, un seul par requête (RG-16) : renommer la table, ajouter, renommer, modifier ou supprimer une
colonne, changer la clé primaire. Chaque changement est une opération numérotée, avec l'état de la table avant et
après (au format ChartDB, P1), calculé par le serveur à partir de la base lue sous verrou (P2).

`projet` est la ligne du projet, chargée avec verrou (`FOR UPDATE`) et dont le rôle de concepteur a déjà été
contrôlé (routers/tables.py). Les contrôles précèdent toute écriture ; les écritures, le numéro de séquence et
l'opération forment un bloc indivisible. Ce module n'appelle pas commit() : `get_session_async` valide la transaction,
une seule fois, à la fin de la requête.

Les lectures et écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.repositories import PROPRIETES_MODIFIABLES, ContrainteViolee, Depots, ErreurBase, ValeurRefusee
from app.schemas.avertissements import Avertissement, avertissement_cle_primaire
from app.schemas.chartdb import DBField
from app.schemas.modification_table import (
    AjouterColonne,
    ModificationTable,
    ModifierClePrimaire,
    ModifierColonne,
    RenommerColonne,
    RenommerTable,
    SupprimerColonne,
    TableModifiee,
)
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.tables import TableAjout
from app.schemas.types_colonnes import normaliser_type
from app.services.ecritures import refuser_ecriture
from app.services.importer import ligne_colonne
from app.services.lecture import reconstituer_diagramme
from app.services.tables import liens_de_la_table, verifier_types

# Résultat d'un changement : (cible de l'opération, id de l'entité, colonnes dont le type a changé).
_Resultat = tuple[str, str, list[str]]


async def _etat_table(depots: Depots, projet: ProjetOuvertComplet, id_table: str) -> dict:
    """La table au format ChartDB telle qu'elle est dans le schéma courant (colonnes actives, dans l'ordre du rang).

    Un index qui porte une colonne supprimée disparaît avec elle (RG-15, CU 2.2) : sa ligne n'est pas modifiée,
    mais il n'est ni renvoyé ni conservé dans l'état avant ou après.
    """
    table = next(t for t in (await reconstituer_diagramme(depots, projet))["tables"] if t["id"] == id_table)
    masques = await depots.schema.index_masques(id_table)
    return {**table, "indexes": [i for i in table.get("indexes", []) if i["id"] not in masques]}


async def _colonne_active(depots: Depots, id_table: str, id_colonne: str) -> dict[str, Any]:
    """404 si la colonne n'est pas une colonne active de cette table (inconnue, supprimée, d'une autre table).

    Renvoie une ligne (toutes les colonnes de `colonne`) : une mise à jour de la colonne ne la modifie pas,
    elle garde donc l'état avant le changement (utile à l'alerte RG-13).
    """
    colonne = await depots.colonnes.colonne_active(id_table, id_colonne)
    if colonne is None:
        raise HTTPException(status_code=404, detail="Colonne introuvable dans cette table.")
    return colonne


async def _verifier_nom_table_libre(
    depots: Depots,
    id_projet: UUID,
    id_table: str,
    schema_sql: str | None,
    nom: str,
) -> None:
    """RG-10 : le nouveau nom n'est porté par aucune autre table active du projet (même schéma SQL, casse ignorée)."""
    if await depots.schema.nom_table_pris(id_projet, nom, schema_sql, sauf=id_table):
        raise HTTPException(
            status_code=422,
            detail=f"Une table du projet porte déjà le nom {nom!r} (sans tenir compte de la casse, RG-10).",
        )


async def _verifier_nom_colonne_libre(depots: Depots, id_table: str, id_colonne: str, nom: str) -> None:
    """RG-10 : le nouveau nom n'est porté par aucune autre colonne active de la table (casse ignorée)."""
    if await depots.colonnes.nom_colonne_pris(id_table, id_colonne, nom):
        raise HTTPException(
            status_code=422,
            detail=f"Une colonne de la table porte déjà le nom {nom!r} (sans tenir compte de la casse, RG-10).",
        )


def _refuser_cle_primaire_nullable(nom: str) -> None:
    raise HTTPException(
        status_code=422,
        detail=f"La colonne {nom!r} est clé primaire : elle ne peut pas être nullable (RG-12).",
    )


# --- Un changement = une fonction : contrôles d'abord, écritures ensuite. Elle renvoie (cible, id de l'entité,
# --- colonnes dont le type a changé), pour l'opération et pour l'alerte RG-13.


async def _renommer_table(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_table: str,
    avant: dict,
    ch: RenommerTable,
) -> _Resultat:
    await _verifier_nom_table_libre(depots, projet.id_projet, id_table, avant.get("schema"), ch.name)
    await depots.schema.renommer_table(id_table, ch.name)
    return "table", id_table, []


async def _ajouter_colonne(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: AjouterColonne,
) -> _Resultat:
    champ = ch.field
    if champ.primary_key and champ.nullable:  # RG-12
        _refuser_cle_primaire_nullable(champ.name)
    await _verifier_nom_colonne_libre(
        depots,
        id_table,
        champ.id,
        champ.name,
    )  # RG-10 (sa propre ligne n'existe pas encore)
    verifier_types(projet, TableAjout.model_construct(fields=[champ]))  # RG-11
    # P3 : un identifiant déjà utilisé (colonne active ou supprimée, autre projet) est refusé.
    if await depots.colonnes.element_existe(champ.id):
        raise HTTPException(status_code=422, detail=f"Identifiant ChartDB déjà utilisé : {champ.id!r} (P3).")
    rang = await depots.colonnes.prochain_rang(id_table)
    await depots.colonnes.ajouter(projet.id_projet, ligne_colonne(champ, rang, id_table))
    return "colonne", champ.id, []


async def _renommer_colonne(
    depots: Depots,
    _projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: RenommerColonne,
) -> _Resultat:
    await _colonne_active(depots, id_table, ch.id_colonne)
    await _verifier_nom_colonne_libre(depots, id_table, ch.id_colonne, ch.name)
    await depots.colonnes.renommer(ch.id_colonne, ch.name)
    return "colonne", ch.id_colonne, []


async def _modifier_colonne(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: ModifierColonne,
) -> _Resultat:
    colonne = await _colonne_active(depots, id_table, ch.id_colonne)
    champs = ch.champs
    envoyees = champs.model_fields_set & PROPRIETES_MODIFIABLES
    if "type" in envoyees:  # RG-11
        champ = DBField.model_construct(name=colonne["nom"], type=champs.type)
        verifier_types(projet, TableAjout.model_construct(fields=[champ]))  # RG-11
    if colonne["cle_primaire"] and "nullable" in envoyees and champs.nullable:  # RG-12
        _refuser_cle_primaire_nullable(colonne["nom"])
    # Seules les propriétés envoyées changent ; le dépôt les associe à des attributs de Colonne (liste fermée).
    valeurs = {propriete: getattr(champs, propriete) for propriete in sorted(envoyees)}
    if "type" in valeurs:
        valeurs["type"] = valeurs["type"].id
    await depots.colonnes.modifier(ch.id_colonne, valeurs)
    nouveau_type = champs.type if "type" in envoyees else None  # jamais nul s'il est envoyé (validé par le DTO)
    type_change = nouveau_type is not None and normaliser_type(nouveau_type.id) != normaliser_type(
        colonne["type_donnee"],
    )
    return "colonne", ch.id_colonne, [ch.id_colonne] if type_change else []


async def _supprimer_colonne(
    depots: Depots,
    _projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: SupprimerColonne,
) -> _Resultat:
    await _colonne_active(depots, id_table, ch.id_colonne)
    liens = await liens_de_la_table(depots, id_table, ch.id_colonne)
    if (liens["cles_etrangeres"] or liens["index"]) and not ch.confirme_suppression:
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_REQUISE", **liens})
    # RG-15, P4 : suppression logique de la colonne seule ; ses relations et ses index disparaissent du schéma
    # courant avec elle, sans que leurs lignes soient modifiées (comme en CU 2.3).
    await depots.colonnes.supprimer_logiquement(ch.id_colonne)
    return "colonne", ch.id_colonne, []


async def _modifier_cle_primaire(
    depots: Depots,
    _projet: ProjetOuvertComplet,
    id_table: str,
    avant: dict,
    ch: ModifierClePrimaire,
) -> _Resultat:
    colonnes = {c["id"]: c for c in avant["fields"]}  # colonnes actives de la table
    inconnues = [i for i in ch.ids_colonnes if i not in colonnes]
    if inconnues:
        raise HTTPException(status_code=404, detail=f"Colonne introuvable dans cette table : {inconnues}.")
    nullables = [colonnes[i]["name"] for i in ch.ids_colonnes if colonnes[i].get("nullable", True)]
    if nullables:  # RG-12
        raise HTTPException(
            status_code=422,
            detail=f"Une colonne de la clé primaire ne peut pas être nullable (RG-12) : {nullables}.",
        )
    await depots.colonnes.definir_cle_primaire(id_table, list(ch.ids_colonnes))
    return "table", id_table, []


_ACTIONS: dict[type, Callable[..., Awaitable[_Resultat]]] = {
    RenommerTable: _renommer_table,
    AjouterColonne: _ajouter_colonne,
    RenommerColonne: _renommer_colonne,
    ModifierColonne: _modifier_colonne,
    SupprimerColonne: _supprimer_colonne,
    ModifierClePrimaire: _modifier_cle_primaire,
}


async def _avertissements(depots: Depots, apres: dict, colonnes_retypees: list[str]) -> list[Avertissement]:
    """Alertes non bloquantes (EX-05), calculées sur l'élément modifié et ses voisins directs seulement.

    - RG-12 : la table n'a plus de clé primaire ;
    - RG-13 : le type d'une colonne ne correspond plus à celui de l'autre extrémité d'une clé étrangère.
    """
    table = TableAjout.model_construct(
        id=apres["id"],
        name=apres["name"],
        fields=[DBField.model_construct(primary_key=f.get("primaryKey", False)) for f in apres["fields"]],
    )
    alertes = [a for a in [avertissement_cle_primaire(table)] if a]
    if colonnes_retypees:
        relations = await depots.relations.visibles(id_colonnes=colonnes_retypees)
        alertes.extend(
            Avertissement(
                code="RELATION_INCOMPATIBLE",
                id_element=r["id_relation"],
                message=f"La relation {r['nom']!r} relie {r['nom_source']} ({r['type_source']}) à "
                f"{r['nom_cible']} ({r['type_cible']}) : les types ne sont plus compatibles (RG-13).",
            )
            for r in relations
            if normaliser_type(r["type_source"]) != normaliser_type(r["type_cible"])
        )
    return alertes


async def modifier_table(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    id_table: str,
    changement: ModificationTable,
) -> TableModifiee:
    """Applique un changement à la table, inscrit l'opération `modification` et renvoie la table modifiée.

    Réponse : `table` (état après), `numero_sequence` de l'opération, `avertissements` (liste d'alertes, RG-12 et
    RG-13) et `avertissement` (la première, ou null).
    Les erreurs de contrôle (404, 422, 409) sont levées avant toute écriture.
    """
    id_projet = projet.id_projet
    if not await depots.schema.table_active(id_projet, id_table):
        raise HTTPException(status_code=404, detail="Table introuvable dans ce projet.")
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        # lu sous verrou : le serveur fait foi, pas la copie du navigateur (P2)
        avant = await _etat_table(depots, projet, id_table)
        cible, id_entite, colonnes_retypees = await _ACTIONS[type(changement)](
            depots,
            projet,
            id_table,
            avant,
            changement,
        )
        apres = await _etat_table(depots, projet, id_table)
        await depots.historique.inscrire_operation(
            id_projet,
            id_utilisateur,
            numero_sequence,
            {"cible": cible, "action": "modification", "id_entite": id_entite, "avant": avant, "apres": apres},
        )
        avertissements = await _avertissements(depots, apres, colonnes_retypees)
    except (ContrainteViolee, ValeurRefusee) as erreur:  # valeur refusée par PostgreSQL (NUL) ou contrainte violée
        await refuser_ecriture(depots, erreur, "Modification refusée")
    except ErreurBase:  # échec technique : tout est annulé, l'état précédent reste intact
        await depots.rollback()
        raise

    return TableModifiee(
        table=apres,
        numero_sequence=numero_sequence,
        avertissements=avertissements,
        avertissement=avertissements[0] if avertissements else None,
    )
