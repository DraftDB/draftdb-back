"""Ajout (CU 2.1, DRAFTDB-42) et suppression (CU 2.3, DRAFTDB-43) d'une table du schéma d'un projet."""

# Les clés ChartDB d'une relation (_liens_de_la_table) reprennent celles de services/lecture.py (_relations) : doublon
# voulu (P1). Pylint ne le voyait pas tant que ce fichier contenait des chaînes SQL entre triples guillemets, qu'il
# prenait pour des docstrings non refermées.
# pylint: disable=duplicate-code

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Executable, delete, exists, func, insert, or_, select, update
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.modeles import Colonne, ColonneIndex, ElementSchema, IndexSchema, TableSchema
from app.schemas.avertissements import TableAjoutee, avertissement_cle_primaire, avertissements_table
from app.schemas.chartdb import Diagramme
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.tables import TableAjout, TableSupprimee
from app.schemas.types_colonnes import noms_types_personnalises, types_admis, types_inconnus
from app.services.ecritures import inscrire_operation, refuser_ecriture
from app.services.importer import LignesSchema, construire_lignes
from app.services.lecture import reconstituer_diagramme, relations_visibles


def _executer(db: Session, instruction: Executable, lignes: list[dict]) -> None:
    """Exécute un insert() ou un update() de l'ORM pour toutes les lignes d'un coup (rien si la liste est vide).

    Les lignes sont envoyées tout de suite (pas au flush) : un refus de la base remonte ici, dans le try de l'appelant.
    render_nulls : une valeur None est écrite NULL, comme avant, au lieu d'être omise de l'INSERT par l'ORM (ce qui
    laisserait la base appliquer son défaut et couperait l'envoi en plusieurs lots).
    """
    if lignes:
        db.execute(instruction, lignes, execution_options={"render_nulls": True})


# Les lignes de construire_lignes (services/importer.py) portent les noms des paramètres du SQL d'origine ; l'ORM
# attend les noms des attributs des modèles. Ces fonctions font la traduction, sans changer les valeurs.
def _attributs_element(e: dict) -> dict:
    return {"id_element": e["id"], "nature": e["nature"], "id_projet": e["projet"]}


def _attributs_table(t: dict) -> dict:
    return {
        "id_element": t["id"],
        "nom": t["nom"],
        "schema_sql": t["schema_sql"],
        "position_x": t["x"],
        "position_y": t["y"],
        "largeur": t["largeur"],
        "couleur": t["couleur"],
        "commentaire": t["commentaire"],
        "est_vue": t["est_vue"],
    }


def _attributs_colonne(c: dict, *, avec_table: bool = True) -> dict:
    """Sans `avec_table`, la table de la colonne n'est pas réécrite (mise à jour d'une colonne reprise)."""
    attributs = {"id_element": c["id"], **{k: v for k, v in c.items() if k not in {"id", "id_table"}}}
    if avec_table:
        attributs["id_table"] = c["id_table"]
    return attributs


def _attributs_index(i: dict, *, avec_table: bool = True) -> dict:
    """Sans `avec_table`, la table de l'index n'est pas réécrite (mise à jour d'un index repris)."""
    attributs = {"id_index": i["id"], **{k: v for k, v in i.items() if k not in {"id", "id_table"}}}
    if avec_table:
        attributs["id_table"] = i["id_table"]
    return attributs


def _verifier_nom_libre(db: Session, id_projet: UUID, table: TableAjout) -> None:
    """RG-10 : deux tables actives d'un même projet ne portent pas le même nom, sans tenir compte de la casse.

    Même règle que l'import : le nom s'apprécie avec le schéma SQL de la table, absent ou vide
    étant équivalents. « Client » et « client » sont la même table pour PostgreSQL et pour MySQL
    sous Windows et macOS.
    """
    prise = db.scalar(
        select(TableSchema.id_element)
        .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
        .where(
            ElementSchema.id_projet == id_projet,
            ElementSchema.date_suppression.is_(None),
            func.lower(TableSchema.nom) == func.lower(table.name),
            func.lower(func.coalesce(TableSchema.schema_sql, "")) == func.lower(table.schema_sql or ""),
        )
        .limit(1),
    )
    if prise is not None:
        raise HTTPException(
            status_code=422,
            detail=f"Une table du projet porte déjà le nom {table.name!r} (sans tenir compte de la casse, RG-10).",
        )


def _verifier_types(projet: ProjetOuvertComplet, table: TableAjout) -> None:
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


def _restauration(db: Session, id_projet: UUID, table: TableAjout) -> bool:
    """P3 et RG-09 précisée : un identifiant ChartDB déjà utilisé est refusé, sauf pour restaurer une table supprimée.

    Renvoie True si la table reprend l'identifiant d'une table supprimée logiquement **du même projet** (annuler
    une suppression, par exemple). Ses colonnes et ses index peuvent alors reprendre leurs anciens identifiants ;
    tout autre identifiant déjà présent en base (élément actif, autre projet, autre table) est refusé (422).
    """
    existants = {
        r["id_element"]: r
        for r in db.execute(
            select(
                ElementSchema.id_element,
                ElementSchema.nature,
                ElementSchema.id_projet,
                ElementSchema.date_suppression,
                Colonne.id_table,
            )
            .outerjoin(Colonne, Colonne.id_element == ElementSchema.id_element)
            .where(ElementSchema.id_element.in_([table.id, *(champ.id for champ in table.fields)])),
        ).mappings()
    }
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
        for id_index, id_table in db.execute(
            select(IndexSchema.id_index, IndexSchema.id_table).where(IndexSchema.id_index.in_(ids_index)),
        ).all():
            if not (restauration and id_table == table.id):
                refuses.append(id_index)
    if refuses:
        raise HTTPException(
            status_code=422,
            detail=f"Identifiant ChartDB déjà utilisé : {sorted(refuses)} (P3). Seule une table supprimée de ce projet "
            "peut être restaurée, avec ses propres colonnes et index (RG-09).",
        )
    return restauration


def _inserer(db: Session, lignes: LignesSchema) -> None:
    """Nouvelle table : la table, ses colonnes et ses index sont insérés."""
    _executer(db, insert(ElementSchema), [_attributs_element(e) for e in lignes.elements])
    _executer(db, insert(TableSchema), [_attributs_table(t) for t in lignes.tables])
    _executer(db, insert(Colonne), [_attributs_colonne(c) for c in lignes.colonnes])
    _executer(db, insert(IndexSchema), [_attributs_index(i) for i in lignes.index])
    _executer(db, insert(ColonneIndex), lignes.colonnes_index)  # mêmes noms que les attributs du modèle


def _restaurer(db: Session, id_table: str, lignes: LignesSchema) -> None:
    """Table supprimée reprise (RG-09, RG-15 précisées) : le corps reçu devient l'état de la table.

    - La table et les colonnes reprises redeviennent actives (date_suppression vidée) et prennent les valeurs reçues ;
      les colonnes nouvelles sont insérées ; les anciennes colonnes absentes du corps restent supprimées.
    - Les index reçus remplacent ceux de l'ancienne table. Les anciens index absents du corps sont retirés : un index
      n'a pas d'historique propre, son état passé reste dans l'opération de suppression de la table (donnees_avant).
    - Les relations ne sont pas dans le corps : celles dont les deux colonnes sont de nouveau actives réapparaissent,
      ce qui est le comportement attendu d'une annulation.

    Les mises à jour par clé primaire passent par update(Modèle) avec une liste de lignes (UPDATE … WHERE clé = …).
    """
    ids_colonnes = [c["id"] for c in lignes.colonnes]
    reprises = set(
        db.scalars(
            select(Colonne.id_element).where(Colonne.id_table == id_table, Colonne.id_element.in_(ids_colonnes)),
        ),
    )
    db.execute(
        update(ElementSchema).where(ElementSchema.id_element.in_([id_table, *reprises])).values(date_suppression=None),
    )
    _executer(db, update(TableSchema), [_attributs_table(t) for t in lignes.tables])
    _executer(
        db,
        update(Colonne),
        [_attributs_colonne(c, avec_table=False) for c in lignes.colonnes if c["id"] in reprises],
    )
    _executer(
        db,
        insert(ElementSchema),
        [_attributs_element(e) for e in lignes.elements if e["nature"] == "COLONNE" and e["id"] not in reprises],
    )
    _executer(db, insert(Colonne), [_attributs_colonne(c) for c in lignes.colonnes if c["id"] not in reprises])

    ids_index = [i["id"] for i in lignes.index]
    db.execute(  # anciens index absents du corps (colonne_index suit par ON DELETE CASCADE)
        delete(IndexSchema).where(IndexSchema.id_table == id_table, IndexSchema.id_index.not_in(ids_index)),
    )
    anciens = set(db.scalars(select(IndexSchema.id_index).where(IndexSchema.id_table == id_table)))
    if anciens:
        db.execute(delete(ColonneIndex).where(ColonneIndex.id_index.in_(anciens)))
    _executer(
        db,
        update(IndexSchema),
        [_attributs_index(i, avec_table=False) for i in lignes.index if i["id"] in anciens],
    )
    _executer(db, insert(IndexSchema), [_attributs_index(i) for i in lignes.index if i["id"] not in anciens])
    _executer(db, insert(ColonneIndex), lignes.colonnes_index)


def ajouter_table(db: Session, projet: ProjetOuvertComplet, id_utilisateur: UUID, table: TableAjout) -> TableAjoutee:
    """Ajoute la table, ses colonnes et ses index au schéma du projet, et inscrit l'opération d'ajout.

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur
    a déjà été contrôlé (routers/tables.py). Les écritures forment un bloc indivisible ; cette fonction
    n'appelle pas commit() : c'est la route qui valide la transaction, une seule fois, à la fin.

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

    _verifier_types(projet, table)
    try:  # ruff: ignore[too-many-statements-in-try-clause]
        # Les vérifications lisent la base : une valeur qu'elle refuse (NUL) les fait échouer comme une écriture.
        _verifier_nom_libre(db, id_projet, table)
        restauree = _restauration(db, id_projet, table)

        if restauree:
            _restaurer(db, table.id, lignes)
        else:
            _inserer(db, lignes)

        operation = {"cible": "table", "action": "ajout", "id_entite": table.id, "apres": enregistree}
        inscrire_operation(db, id_projet, id_utilisateur, numero_sequence, operation)
    except (IntegrityError, DataError) as erreur:  # valeur refusée par PostgreSQL (NUL) ou contrainte violée
        refuser_ecriture(db, erreur, "Table refusée", "identifiant déjà utilisé ou contrainte du schéma violée")

    return TableAjoutee(
        table=enregistree,
        numero_sequence=numero_sequence,
        avertissement=avertissement_cle_primaire(table),
        avertissements=avertissements_table(table),
        restauree=restauree,
    )


def _table_active(db: Session, id_projet: UUID, id_table: str) -> bool:
    """La table figure-t-elle dans le schéma courant du projet (non supprimée) ?"""
    try:
        return (
            db.scalar(
                select(TableSchema.id_element)
                .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
                .where(
                    TableSchema.id_element == id_table,
                    ElementSchema.id_projet == id_projet,
                    ElementSchema.date_suppression.is_(None),
                ),
            )
            is not None
        )
    except DataError:  # identifiant que la base refuse (NUL, par exemple) : aucune table n'en porte un
        db.rollback()
        return False


def _liens_de_la_table(db: Session, id_table: str, id_colonne: str | None = None) -> dict:
    """Clés étrangères et index qui touchent la table (objet métier « Liens de la table », dossier § 4.5.2).

    Avec `id_colonne`, seulement ceux qui touchent cette colonne de la table (409 de la suppression d'une
    colonne, CU 2.2).
    Les clés étrangères comptent dans les deux sens (la table ou la colonne est la source ou la cible). Une relation
    dont l'autre extrémité est déjà supprimée n'apparaît plus dans le schéma : elle n'est pas listée.
    Les objets reprennent les noms de ChartDB (P1).
    """
    relations = (
        relations_visibles(db, id_table=id_table)
        if id_colonne is None
        else relations_visibles(db, id_colonnes=[id_colonne])
    )
    requete = select(IndexSchema.id_index, IndexSchema.nom).where(IndexSchema.id_table == id_table)
    if id_colonne is not None:  # seulement les index qui contiennent la colonne
        requete = requete.where(
            exists().where(ColonneIndex.id_index == IndexSchema.id_index, ColonneIndex.id_colonne == id_colonne),
        )
    index = db.execute(requete.order_by(IndexSchema.id_index)).mappings().all()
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


def supprimer_table(
    db: Session,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    id_table: str,
    confirme_suppression: bool,
) -> TableSupprimee:
    """Supprime logiquement la table et ses colonnes (RG-15, P4), après confirmation du concepteur.

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur
    a déjà été contrôlé (routers/tables.py). Sans confirmation, rien n'est écrit : le 409 liste les liens
    de la table. Avec confirmation, la suppression, le numéro de séquence et l'opération forment un bloc
    indivisible ; cette fonction n'appelle pas commit() : c'est la route qui valide, une seule fois.

    Les relations et les index liés ne sont pas touchés : ils disparaissent du schéma courant avec leur
    table ou leur colonne (dossier, § 5.7), ce que la lecture du projet fait déjà.
    """
    id_projet = projet.id_projet
    if not _table_active(db, id_projet, id_table):
        raise HTTPException(status_code=404, detail="Table introuvable dans ce projet.")

    liens = _liens_de_la_table(db, id_table)
    if not confirme_suppression:  # la confirmation est exigée à chaque suppression, même sans lien (diagramme, fig. 34)
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_REQUISE", **liens})

    # État avant : la table au format ChartDB, comme l'ajout l'a enregistrée, pour pouvoir la restituer (RG-16).
    avant = next(t for t in reconstituer_diagramme(db, projet)["tables"] if t["id"] == id_table)
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        # Les colonnes déjà supprimées gardent leur date d'origine.
        db.execute(
            update(ElementSchema)
            .where(
                ElementSchema.date_suppression.is_(None),
                or_(
                    ElementSchema.id_element == id_table,
                    ElementSchema.id_element.in_(select(Colonne.id_element).where(Colonne.id_table == id_table)),
                ),
            )
            .values(date_suppression=func.now()),
        )
        operation = {"cible": "table", "action": "suppression", "id_entite": id_table, "avant": avant}
        inscrire_operation(db, id_projet, id_utilisateur, numero_sequence, operation)
    except SQLAlchemyError:  # échec technique : tout est annulé, l'état précédent reste intact (dossier, § 4.5.11)
        db.rollback()
        raise

    return TableSupprimee(
        id_table=id_table,
        numero_sequence=numero_sequence,
    )
