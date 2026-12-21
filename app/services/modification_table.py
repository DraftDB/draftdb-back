"""Modification d'une table et de ses colonnes (CU 2.2, DRAFTDB-15).

Six changements, un seul par requête (RG-16) : renommer la table, ajouter, renommer, modifier ou supprimer une
colonne, changer la clé primaire. Chaque changement est une opération numérotée, avec l'état de la table avant et
après (au format ChartDB, P1), calculé par le serveur à partir de la base lue sous verrou (P2).

`projet` est la ligne du projet, chargée avec verrou (`FOR UPDATE`) et dont le rôle de concepteur a déjà été
contrôlé (routers/tables.py). Les contrôles précèdent toute écriture ; les écritures, le numéro de séquence et
l'opération forment un bloc indivisible. Ce module n'appelle pas commit() : c'est la route qui valide la transaction,
une seule fois, à la fin.

Requêtes écrites avec les modèles ORM de app/modeles (DRAFTDB-130) : select(), update() et insert() au lieu de text().
Le comportement de l'API est inchangé.
"""

from collections.abc import Callable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.modeles import Colonne, ColonneIndex, ElementSchema, IndexSchema, TableSchema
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
from app.services.ecritures import inscrire_operation, refuser_ecriture
from app.services.importer import ligne_colonne
from app.services.lecture import reconstituer_diagramme, relations_visibles
from app.services.tables import _liens_de_la_table, _table_active, _verifier_types

# Résultat d'un changement : (cible de l'opération, id de l'entité, colonnes dont le type a changé).
_Resultat = tuple[str, str, list[str]]

# Propriété de ModifierColonne -> attribut du modèle Colonne. Liste fermée : jamais de nom venu de la requête.
_COLONNES_MODIFIABLES: dict[str, InstrumentedAttribute] = {
    "type": Colonne.type_donnee,
    "character_maximum_length": Colonne.taille,
    "precision": Colonne.precision_num,
    "scale": Colonne.echelle,
    "nullable": Colonne.nullable,
    "unique": Colonne.est_unique,
    "increment": Colonne.auto_increment,
    "default": Colonne.valeur_defaut,
    "collation": Colonne.interclassement,
    "comments": Colonne.commentaire,
}


def _etat_table(db: Session, projet: ProjetOuvertComplet, id_table: str) -> dict:
    """La table au format ChartDB telle qu'elle est dans le schéma courant (colonnes actives, dans l'ordre du rang).

    Un index qui porte une colonne supprimée disparaît avec elle (RG-15, CU 2.2) : sa ligne n'est pas modifiée,
    mais il n'est ni renvoyé ni conservé dans l'état avant ou après.
    """
    table = next(t for t in reconstituer_diagramme(db, projet)["tables"] if t["id"] == id_table)
    masques = set(
        db.scalars(
            select(IndexSchema.id_index)
            .distinct()
            .join(ColonneIndex, ColonneIndex.id_index == IndexSchema.id_index)
            .join(ElementSchema, ElementSchema.id_element == ColonneIndex.id_colonne)
            .where(IndexSchema.id_table == id_table, ElementSchema.date_suppression.is_not(None)),
        ),
    )
    return {**table, "indexes": [i for i in table.get("indexes", []) if i["id"] not in masques]}


def _colonne_active(db: Session, id_table: str, id_colonne: str) -> RowMapping:
    """404 si la colonne n'est pas une colonne active de cette table (inconnue, supprimée, d'une autre table).

    Renvoie une ligne (toutes les colonnes de `colonne`) et non un objet Colonne de la session : une mise à jour de
    la colonne ne la modifie pas, elle garde donc l'état avant le changement (utile à l'alerte RG-13).
    """
    colonne = (
        db
        .execute(
            select(*Colonne.__table__.columns)
            .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
            .where(
                Colonne.id_element == id_colonne,
                Colonne.id_table == id_table,
                ElementSchema.date_suppression.is_(None),
            ),
        )
        .mappings()
        .first()
    )
    if colonne is None:
        raise HTTPException(status_code=404, detail="Colonne introuvable dans cette table.")
    return colonne


def _verifier_nom_table_libre(db: Session, id_projet: UUID, id_table: str, schema_sql: str | None, nom: str) -> None:
    """RG-10 : le nouveau nom n'est porté par aucune autre table active du projet (même schéma SQL, casse ignorée)."""
    prise = db.execute(
        select(TableSchema.id_element)
        .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
        .where(
            ElementSchema.id_projet == id_projet,
            ElementSchema.date_suppression.is_(None),
            TableSchema.id_element != id_table,
            func.lower(TableSchema.nom) == func.lower(nom),
            func.lower(func.coalesce(TableSchema.schema_sql, "")) == func.lower(schema_sql or ""),
        ),
    ).first()
    if prise is not None:
        raise HTTPException(
            status_code=422,
            detail=f"Une table du projet porte déjà le nom {nom!r} (sans tenir compte de la casse, RG-10).",
        )


def _verifier_nom_colonne_libre(db: Session, id_table: str, id_colonne: str, nom: str) -> None:
    """RG-10 : le nouveau nom n'est porté par aucune autre colonne active de la table (casse ignorée)."""
    prise = db.execute(
        select(Colonne.id_element)
        .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
        .where(
            Colonne.id_table == id_table,
            ElementSchema.date_suppression.is_(None),
            Colonne.id_element != id_colonne,
            func.lower(Colonne.nom) == func.lower(nom),
        ),
    ).first()
    if prise is not None:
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


def _renommer_table(
    db: Session,
    projet: ProjetOuvertComplet,
    id_table: str,
    avant: dict,
    ch: RenommerTable,
) -> _Resultat:
    _verifier_nom_table_libre(db, projet.id_projet, id_table, avant.get("schema"), ch.name)
    db.execute(update(TableSchema).where(TableSchema.id_element == id_table).values(nom=ch.name))
    return "table", id_table, []


def _ajouter_colonne(
    db: Session,
    projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: AjouterColonne,
) -> _Resultat:
    champ = ch.field
    if champ.primary_key and champ.nullable:  # RG-12
        _refuser_cle_primaire_nullable(champ.name)
    _verifier_nom_colonne_libre(db, id_table, champ.id, champ.name)  # RG-10 (sa propre ligne n'existe pas encore)
    _verifier_types(projet, TableAjout.model_construct(fields=[champ]))  # RG-11
    # P3 : un identifiant déjà utilisé (colonne active ou supprimée, autre projet) est refusé.
    if db.execute(select(ElementSchema.id_element).where(ElementSchema.id_element == champ.id)).first() is not None:
        raise HTTPException(status_code=422, detail=f"Identifiant ChartDB déjà utilisé : {champ.id!r} (P3).")
    rang = db.execute(
        select(func.coalesce(func.max(Colonne.rang), 0) + 1).where(Colonne.id_table == id_table),
    ).scalar_one()  # COALESCE : toujours une ligne et une valeur
    # insert() exécuté par db.execute() : chaque INSERT part tout de suite, dans le try de modifier_table.
    db.execute(insert(ElementSchema).values(id_element=champ.id, nature="COLONNE", id_projet=projet.id_projet))
    ligne = ligne_colonne(champ, rang, id_table)
    db.execute(insert(Colonne).values(id_element=ligne.pop("id"), **ligne))
    return "colonne", champ.id, []


def _renommer_colonne(
    db: Session,
    _projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: RenommerColonne,
) -> _Resultat:
    _colonne_active(db, id_table, ch.id_colonne)
    _verifier_nom_colonne_libre(db, id_table, ch.id_colonne, ch.name)
    db.execute(update(Colonne).where(Colonne.id_element == ch.id_colonne).values(nom=ch.name))
    return "colonne", ch.id_colonne, []


def _modifier_colonne(
    db: Session,
    projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: ModifierColonne,
) -> _Resultat:
    colonne = _colonne_active(db, id_table, ch.id_colonne)
    champs = ch.champs
    envoyees = champs.model_fields_set & _COLONNES_MODIFIABLES.keys()
    if "type" in envoyees:  # RG-11
        champ = DBField.model_construct(name=colonne["nom"], type=champs.type)
        _verifier_types(projet, TableAjout.model_construct(fields=[champ]))  # RG-11
    if colonne["cle_primaire"] and "nullable" in envoyees and champs.nullable:  # RG-12
        _refuser_cle_primaire_nullable(colonne["nom"])
    # Seules les propriétés envoyées changent ; chacune donne un attribut de Colonne pris dans la liste fermée.
    valeurs = {}
    for propriete in sorted(envoyees):
        valeur = getattr(champs, propriete)
        valeurs[_COLONNES_MODIFIABLES[propriete]] = valeur.id if propriete == "type" else valeur
    db.execute(update(Colonne).where(Colonne.id_element == ch.id_colonne).values(valeurs))
    nouveau_type = champs.type if "type" in envoyees else None  # jamais nul s'il est envoyé (validé par le DTO)
    type_change = nouveau_type is not None and normaliser_type(nouveau_type.id) != normaliser_type(
        colonne["type_donnee"],
    )
    return "colonne", ch.id_colonne, [ch.id_colonne] if type_change else []


def _supprimer_colonne(
    db: Session,
    _projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: SupprimerColonne,
) -> _Resultat:
    _colonne_active(db, id_table, ch.id_colonne)
    liens = _liens_de_la_table(db, id_table, ch.id_colonne)
    if (liens["cles_etrangeres"] or liens["index"]) and not ch.confirme_suppression:
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_REQUISE", **liens})
    # RG-15, P4 : suppression logique de la colonne seule ; ses relations et ses index disparaissent du schéma
    # courant avec elle, sans que leurs lignes soient modifiées (comme en CU 2.3).
    db.execute(
        update(ElementSchema).where(ElementSchema.id_element == ch.id_colonne).values(date_suppression=func.now()),
    )
    return "colonne", ch.id_colonne, []


def _modifier_cle_primaire(
    db: Session,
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
    # UPDATE colonne … FROM element_schema : seules les colonnes actives de la table sont touchées. Une liste vide
    # donne faux partout (la table n'a plus de clé primaire).
    db.execute(
        update(Colonne)
        .where(
            ElementSchema.id_element == Colonne.id_element,
            ElementSchema.date_suppression.is_(None),
            Colonne.id_table == id_table,
        )
        .values(cle_primaire=Colonne.id_element.in_(list(ch.ids_colonnes))),
    )
    return "table", id_table, []


_ACTIONS: dict[type, Callable[..., _Resultat]] = {
    RenommerTable: _renommer_table,
    AjouterColonne: _ajouter_colonne,
    RenommerColonne: _renommer_colonne,
    ModifierColonne: _modifier_colonne,
    SupprimerColonne: _supprimer_colonne,
    ModifierClePrimaire: _modifier_cle_primaire,
}


def _avertissements(db: Session, apres: dict, colonnes_retypees: list[str]) -> list[Avertissement]:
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
        relations = relations_visibles(db, id_colonnes=colonnes_retypees)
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


def modifier_table(
    db: Session,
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
    if not _table_active(db, id_projet, id_table):
        raise HTTPException(status_code=404, detail="Table introuvable dans ce projet.")
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        # lu sous verrou : le serveur fait foi, pas la copie du navigateur (P2)
        avant = _etat_table(db, projet, id_table)
        cible, id_entite, colonnes_retypees = _ACTIONS[type(changement)](db, projet, id_table, avant, changement)
        apres = _etat_table(db, projet, id_table)
        inscrire_operation(
            db,
            id_projet,
            id_utilisateur,
            numero_sequence,
            {"cible": cible, "action": "modification", "id_entite": id_entite, "avant": avant, "apres": apres},
        )
        avertissements = _avertissements(db, apres, colonnes_retypees)
    except (IntegrityError, DataError) as erreur:  # valeur refusée par PostgreSQL (NUL) ou contrainte violée
        refuser_ecriture(db, erreur, "Modification refusée")
    except SQLAlchemyError:  # échec technique : tout est annulé, l'état précédent reste intact
        db.rollback()
        raise

    return TableModifiee(
        table=apres,
        numero_sequence=numero_sequence,
        avertissements=avertissements,
        avertissement=avertissements[0] if avertissements else None,
    )
