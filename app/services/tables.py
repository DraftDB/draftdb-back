"""Ajout (CU 2.1, DRAFTDB-42) et suppression (CU 2.3, DRAFTDB-43) d'une table du schéma d'un projet."""

# Les clés ChartDB d'une relation (liens_de_la_table) reprennent celles de services/lecture.py (_relations) : doublon
# voulu (P1). Pylint ne le voyait pas tant que ce fichier contenait des chaînes SQL entre triples guillemets, qu'il
# prenait pour des docstrings non refermées.
# pylint: disable=duplicate-code

from uuid import UUID

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ErreurBase, ValeurRefusee
from app.schemas.avertissements import TableAjoutee, avertissement_cle_primaire, avertissements_table
from app.schemas.chartdb import Diagramme
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.tables import TableAjout, TableSupprimee
from app.schemas.types_colonnes import noms_types_personnalises, types_admis, types_inconnus
from app.services.ecritures import refuser_ecriture
from app.services.importer import construire_lignes
from app.services.lecture import reconstituer_diagramme


async def _verifier_nom_libre(depots: Depots, id_projet: UUID, table: TableAjout) -> None:
    """RG-10 : deux tables actives d'un même projet ne portent pas le même nom, sans tenir compte de la casse.

    Même règle que l'import : le nom s'apprécie avec le schéma SQL de la table, absent ou vide
    étant équivalents. « Client » et « client » sont la même table pour PostgreSQL et pour MySQL
    sous Windows et macOS.
    """
    if await depots.schema.nom_table_pris(id_projet, table.name, table.schema_sql):
        raise HTTPException(
            status_code=422,
            detail=f"Une table du projet porte déjà le nom {table.name!r} (sans tenir compte de la casse, RG-10).",
        )


def verifier_types(projet: ProjetOuvertComplet, table: TableAjout) -> None:
    """CU 2.1 étape 3, RG-11 : le type de chaque colonne est choisi dans la liste admise pour le dialecte du projet.

    Projet « generic » : types génériques de ChartDB ; projet « mysql » ou « postgresql » : en plus, les types
    du dialecte. Les types personnalisés du projet (annexes.customTypes) sont toujours admis.
    """
    admis = types_admis(projet.type_base, noms_types_personnalises((projet.annexes or {}).get("customTypes")))
    inconnus = types_inconnus(table.fields, admis)
    if inconnus:
        liste = ", ".join(f"{champ.name} : {champ.type.id!r}" for champ in inconnus)
        raise HTTPException(
            status_code=422,
            detail=f"Type de colonne non reconnu pour un projet « {projet.type_base} » ({liste}) (RG-11).",
        )


async def _restauration(depots: Depots, id_projet: UUID, table: TableAjout) -> bool:
    """P3 et RG-09 précisée : un identifiant ChartDB déjà utilisé est refusé, sauf pour restaurer une table supprimée.

    Renvoie True si la table reprend l'identifiant d'une table supprimée logiquement **du même projet** (annuler
    une suppression, par exemple). Ses colonnes et ses index peuvent alors reprendre leurs anciens identifiants ;
    tout autre identifiant déjà présent en base (élément actif, autre projet, autre table) est refusé (422).
    """
    existants = await depots.schema.elements_existants([table.id, *(champ.id for champ in table.fields)])
    ancienne = existants.get(table.id)
    restauration = (
        ancienne is not None
        and ancienne["nature"] == "TABLE"
        and ancienne["id_projet"] == id_projet
        and ancienne["date_suppression"] is not None
    )
    refuses = [] if ancienne is None or restauration else [table.id]
    for champ in table.fields:
        colonne = existants.get(champ.id)
        if colonne is not None and not (
            restauration
            and colonne["nature"] == "COLONNE"
            and colonne["id_table"] == table.id
            and colonne["date_suppression"] is not None
        ):
            refuses.append(champ.id)
    ids_index = [index.id for index in table.indexes]
    if ids_index:
        for id_index, id_table in await depots.schema.index_existants(ids_index):
            if not (restauration and id_table == table.id):
                refuses.append(id_index)
    if refuses:
        raise HTTPException(
            status_code=422,
            detail=f"Identifiant ChartDB déjà utilisé : {sorted(refuses)} (P3). Seule une table supprimée de ce projet "
            "peut être restaurée, avec ses propres colonnes et index (RG-09).",
        )
    return restauration


async def ajouter_table(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    table: TableAjout,
) -> TableAjoutee:
    """Ajoute la table, ses colonnes et ses index au schéma du projet, et inscrit l'opération d'ajout.

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur
    a déjà été contrôlé (routers/tables.py). Les écritures forment un bloc indivisible ; cette fonction
    n'appelle pas commit() : `get_session_async` valide la transaction, une seule fois, à la fin de la requête.

    Si la table reprend l'identifiant d'une table supprimée du même projet, elle est restaurée (RG-09 précisée).

    Renvoie la table telle qu'elle est enregistrée, le numéro de séquence de l'opération, les avertissements
    et l'indication de restauration.
    """
    id_projet = projet.id_projet

    # Même traduction ChartDB -> lignes de tables que l'import (dossier, § 5.5) : le rang d'une
    # colonne est sa position dans fields. construire_lignes ne lit que .tables et .relationships.
    lignes = construire_lignes(Diagramme.model_construct(tables=[table]), id_projet)
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)
    enregistree = table.model_dump(by_alias=True, exclude_none=True, mode="json")

    verifier_types(projet, table)
    try:  # ruff: ignore[too-many-statements-in-try-clause]
        # Les vérifications lisent la base : une valeur qu'elle refuse (NUL) les fait échouer comme une écriture.
        await _verifier_nom_libre(depots, id_projet, table)
        restauree = await _restauration(depots, id_projet, table)

        if restauree:
            await depots.schema.restaurer(table.id, lignes)
        else:
            await depots.schema.inserer_lignes(lignes)  # nouvelle table : la table, ses colonnes et ses index

        operation: dict = {"cible": "table", "action": "ajout", "id_entite": table.id, "apres": enregistree}
        operation["restauree"] = restauree
        await depots.historique.inscrire_operation(id_projet, id_utilisateur, numero_sequence, operation)
    except (ContrainteViolee, ValeurRefusee) as erreur:  # valeur refusée par PostgreSQL (NUL) ou contrainte violée
        await refuser_ecriture(
            depots,
            erreur,
            "Table refusée",
            "identifiant déjà utilisé ou contrainte du schéma violée",
        )

    return TableAjoutee(
        table=enregistree,
        numero_sequence=numero_sequence,
        avertissement=avertissement_cle_primaire(table),
        avertissements=avertissements_table(table),
        restauree=restauree,
    )


async def liens_de_la_table(depots: Depots, id_table: str, id_colonne: str | None = None) -> dict:
    """Clés étrangères et index qui touchent la table (objet métier « Liens de la table », dossier § 4.5.2).

    Avec `id_colonne`, seulement ceux qui touchent cette colonne de la table (409 de la suppression d'une
    colonne, CU 2.2).
    Les clés étrangères comptent dans les deux sens (la table ou la colonne est la source ou la cible). Une relation
    dont l'autre extrémité est déjà supprimée n'apparaît plus dans le schéma : elle n'est pas listée.
    Les objets reprennent les noms de ChartDB (P1).
    """
    relations = (
        await depots.relations.visibles(id_table=id_table)
        if id_colonne is None
        else await depots.relations.visibles(id_colonnes=[id_colonne])
    )
    index = await depots.schema.index_de_la_table(id_table, id_colonne)
    return {
        "cles_etrangeres": [
            {
                "id": r["id_relation"],
                "name": r["nom"],
                "sourceTableId": r["id_table_source"],
                "targetTableId": r["id_table_cible"],
                "sourceFieldId": r["id_colonne_source"],
                "targetFieldId": r["id_colonne_cible"],
            }
            for r in relations
        ],
        "index": [{"id": i["id_index"], "name": i["nom"]} for i in index],
    }


async def supprimer_table(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    id_table: str,
    confirme_suppression: bool,
) -> TableSupprimee:
    """Supprime logiquement la table et ses colonnes (RG-15, P4), après confirmation du concepteur.

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur
    a déjà été contrôlé (routers/tables.py). Sans confirmation, rien n'est écrit : le 409 liste les liens
    de la table. Avec confirmation, la suppression, le numéro de séquence et l'opération forment un bloc
    indivisible ; cette fonction n'appelle pas commit() : `get_session_async` valide, une seule fois, à la fin.

    Les relations et les index liés ne sont pas touchés : ils disparaissent du schéma courant avec leur
    table ou leur colonne (dossier, § 5.7), ce que la lecture du projet fait déjà.
    """
    id_projet = projet.id_projet
    if not await depots.schema.table_active(id_projet, id_table):
        raise HTTPException(status_code=404, detail="Table introuvable dans ce projet.")

    liens = await liens_de_la_table(depots, id_table)
    if not confirme_suppression:  # la confirmation est exigée à chaque suppression, même sans lien (diagramme, fig. 34)
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_REQUISE", **liens})

    # État avant : la table au format ChartDB, comme l'ajout l'a enregistrée, pour pouvoir la restituer (RG-16).
    avant = next(t for t in (await reconstituer_diagramme(depots, projet))["tables"] if t["id"] == id_table)
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        await depots.schema.supprimer_logiquement_table(
            id_table,
        )  # les colonnes déjà supprimées gardent leur date d'origine
        operation = {"cible": "table", "action": "suppression", "id_entite": id_table, "avant": avant}
        await depots.historique.inscrire_operation(id_projet, id_utilisateur, numero_sequence, operation)
    except ErreurBase:  # échec technique : tout est annulé, l'état précédent reste intact (dossier, § 4.5.11)
        await depots.rollback()
        raise

    return TableSupprimee(
        id_table=id_table,
        numero_sequence=numero_sequence,
    )
