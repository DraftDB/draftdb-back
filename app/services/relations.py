"""Ajout (CU 2.4, DRAFTDB-17) et suppression (suite du CU 2.4) d'une relation, c'est-à-dire d'une clé étrangère entre
deux colonnes.

Requêtes écrites avec les modèles ORM de app/modeles (DRAFTDB-130) : select(), delete() et la session, sans text().
"""

from typing import NoReturn
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import RowMapping, delete, func, select
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.modeles import Colonne, ElementSchema, Relation, TableSchema
from app.schemas.avertissements import avertissements_relation
from app.schemas.chartdb import Diagramme
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.relations import RelationAjout, RelationAjoutee, RelationSupprimee
from app.services.ecritures import inscrire_operation, refuser_ecriture
from app.services.importer import construire_lignes


def _refuser(detail: str) -> NoReturn:
    raise HTTPException(status_code=422, detail=detail)


def _charger_colonnes(db: Session, id_projet: UUID, relation: RelationAjout) -> tuple[RowMapping, RowMapping]:
    """Relit les deux colonnes dans la base, sous verrou (P2, EX-05) : type, clé primaire, unicité, nom de la table.

    Une table ou une colonne est « introuvable » si elle est inconnue, d'un autre projet ou supprimée logiquement
    (RG-15) : on ne dit pas laquelle de ces raisons, pour ne pas révéler les éléments d'un autre projet.
    `nb_cles` compte les colonnes clé primaire actives de la table de la colonne (clé primaire composite, RG-13).
    Renvoie (colonne source, colonne cible).
    """
    # Les deux bouts de la relation : (rôle, table, colonne), pour les messages d'erreur.
    extremites = (
        ("source", relation.source_table_id, relation.source_field_id),
        ("cible", relation.target_table_id, relation.target_field_id),
    )
    # Identifiants des tables source et cible qui existent, appartiennent au projet et ne sont pas supprimées.
    tables = set(
        db.scalars(
            select(TableSchema.id_element)
            .join(ElementSchema, ElementSchema.id_element == TableSchema.id_element)
            .where(
                TableSchema.id_element.in_([relation.source_table_id, relation.target_table_id]),
                ElementSchema.id_projet == id_projet,
                ElementSchema.date_suppression.is_(None),
            ),
        ),
    )
    # Colonnes source et cible actives du projet, indexées par identifiant, avec ce que RG-13 demande de relire :
    # leur table (id_table, nom_table), leur type, clé primaire et unicité, et nb_cles, le nombre de colonnes clé
    # primaire actives de leur table (plus d'une = clé primaire composite).
    cle, element_cle = aliased(Colonne), aliased(ElementSchema)
    nb_cles = (  # sous-requête corrélée à la colonne lue (Colonne.id_table)
        select(func.count())
        .select_from(cle)
        .join(element_cle, element_cle.id_element == cle.id_element)
        .where(cle.id_table == Colonne.id_table, cle.cle_primaire, element_cle.date_suppression.is_(None))
        .scalar_subquery()
        .label("nb_cles")
    )
    colonnes = {
        c["id_element"]: c
        for c in db.execute(
            select(
                Colonne.id_element,
                Colonne.id_table,
                Colonne.nom,
                Colonne.type_donnee,
                Colonne.cle_primaire,
                Colonne.est_unique,
                TableSchema.nom.label("nom_table"),
                nb_cles,
            )
            .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
            .join(TableSchema, TableSchema.id_element == Colonne.id_table)
            .where(
                Colonne.id_element.in_([relation.source_field_id, relation.target_field_id]),
                ElementSchema.id_projet == id_projet,
                ElementSchema.date_suppression.is_(None),
            ),
        ).mappings()
    }

    for role, id_table, _ in extremites:
        if id_table not in tables:
            _refuser(f"Table {role} introuvable dans ce projet, ou supprimée : {id_table!r} (RG-15).")
    for role, id_table, id_colonne in extremites:
        colonne = colonnes.get(id_colonne)
        if colonne is None:
            _refuser(f"Colonne {role} introuvable dans ce projet, ou supprimée : {id_colonne!r} (RG-15).")
        elif colonne["id_table"] != id_table:
            _refuser(f"La colonne {role} {id_colonne!r} n'appartient pas à la table indiquée {id_table!r}.")
    return colonnes[relation.source_field_id], colonnes[relation.target_field_id]


def _verifier_regles(db: Session, id_projet: UUID, relation: RelationAjout, cible: RowMapping) -> None:
    """Contrôles de la fiche CU 2.4, dans son ordre ; chaque refus est un 422 avec son message.

    - P3 : l'identifiant ChartDB est une clé primaire globale, il ne peut pas être réutilisé (pas de restauration).
    - RG-13 : la colonne source est différente de la colonne cible.
    - RG-13 : la cible est unique (est_unique) ou clé primaire **simple**. Une colonne d'une clé primaire composite
      n'est pas unique à elle seule (limite connue du dossier). Le serveur n'inverse rien : la règle s'applique à la
      cible reçue.
    - RG-10 : le nom est unique dans le projet, sans tenir compte de la casse. `relation` n'a pas d'id_projet : on la
      rattache au projet par sa colonne source. Choix à valider : les relations masquées par la suppression logique de
      leur table comptent aussi, car elles réapparaissent si la table est restaurée (RG-09).
    """
    if db.scalar(select(Relation.id_relation).where(Relation.id_relation == relation.id)) is not None:
        _refuser(f"Identifiant ChartDB déjà utilisé : {relation.id!r} (P3).")

    if relation.source_field_id == relation.target_field_id:
        _refuser(f"La relation {relation.name!r} relie une colonne à elle-même (RG-13).")

    if not (cible["est_unique"] or (cible["cle_primaire"] and cible["nb_cles"] == 1)):
        if cible["cle_primaire"]:
            _refuser(
                f"La colonne cible {cible['nom']!r} fait partie d'une clé primaire composite : "
                "elle n'est pas unique à elle seule (RG-13, cible non unique).",
            )
        _refuser(f"La colonne cible {cible['nom']!r} n'est ni clé primaire ni unique (RG-13).")

    nom_pris = db.scalar(
        select(Relation.id_relation)
        .join(Colonne, Colonne.id_element == Relation.id_colonne_source)
        .join(ElementSchema, ElementSchema.id_element == Colonne.id_element)
        .where(ElementSchema.id_projet == id_projet, func.lower(Relation.nom) == func.lower(relation.name))
        .limit(1),
    )
    if nom_pris is not None:
        _refuser(f"Une relation du projet porte déjà le nom {relation.name!r} (sans tenir compte de la casse, RG-10).")


def ajouter_relation(
    db: Session,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    relation: RelationAjout,
) -> RelationAjoutee:
    """Ajoute la relation au schéma du projet et inscrit l'opération d'ajout (cible « relation »).

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur
    a déjà été contrôlé (routers/relations.py, dépendance projet_modifiable). Les écritures forment un bloc
    indivisible ; cette fonction n'appelle pas commit() : c'est la route qui valide la transaction, une seule fois.

    Renvoie la relation telle qu'elle est enregistrée (P1), le numéro de séquence de l'opération et les
    avertissements non bloquants (EX-05).
    """
    id_projet = projet.id_projet

    # RG-29 (prise de main, CU 2.6) : le contrôle « aucun autre concepteur ne détient la main » viendra ici.
    # Il est grisé dans le dossier : il n'existe pas encore, il n'est pas réalisé.

    ligne = construire_lignes(Diagramme.model_construct(tables=[], relationships=[relation]), id_projet).relations[0]
    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)
    enregistree = relation.model_dump(by_alias=True, mode="json")

    try:  # ruff: ignore[too-many-statements-in-try-clause]
        # Les contrôles lisent la base : une valeur qu'elle refuse (NUL) les fait échouer comme une écriture.
        source, cible = _charger_colonnes(db, id_projet, relation)
        _verifier_regles(db, id_projet, relation, cible)

        en_double = (
            db.scalar(  # même couple de colonnes, même sens (colonnes actives : elles viennent d'être relues)
                select(Relation.id_relation)
                .where(
                    Relation.id_colonne_source == relation.source_field_id,
                    Relation.id_colonne_cible == relation.target_field_id,
                )
                .limit(1),
            )
            is not None
        )
        avertissements = avertissements_relation(
            relation,
            source["type_donnee"],
            cible["type_donnee"],
            nom_source=f"{source['nom_table']}.{source['nom']}",
            nom_cible=f"{cible['nom_table']}.{cible['nom']}",
            en_double=en_double,
        )

        # La ligne vient de construire_lignes, comme à l'import (importer.py) : mêmes valeurs enregistrées.
        db.add(
            Relation(
                id_relation=ligne["id"],
                nom=ligne["nom"],
                cardinalite_source=ligne["cardinalite_source"],
                cardinalite_cible=ligne["cardinalite_cible"],
                id_colonne_source=ligne["id_colonne_source"],
                id_colonne_cible=ligne["id_colonne_cible"],
            ),
        )
        db.flush()  # l'INSERT part ici, dans le try : un refus de la base donne le 422 avec rollback
        operation = {"cible": "relation", "action": "ajout", "id_entite": relation.id, "apres": enregistree}
        inscrire_operation(db, id_projet, id_utilisateur, numero_sequence, operation)
    except (IntegrityError, DataError) as erreur:
        # Valeur refusée par PostgreSQL (NUL), ou contrainte violée : course improbable, le projet est verrouillé.
        refuser_ecriture(db, erreur, "Relation refusée")

    return RelationAjoutee(relation=enregistree, numero_sequence=numero_sequence, avertissements=avertissements)


def _relation_visible(db: Session, id_projet: UUID, id_relation: str) -> dict | None:
    """Relit la relation au format ChartDB (P1) si elle est visible dans le schéma courant du projet, sinon None.

    Visible : ses deux colonnes et leurs tables appartiennent au projet et ne sont pas supprimées logiquement (RG-15),
    comme à l'ouverture du projet (lecture.py). Une relation inconnue, d'un autre projet ou masquée par la suppression
    de sa table ou de sa colonne est donc « introuvable », sans dire laquelle de ces raisons (ne rien révéler d'un
    autre projet).
    """
    # Colonnes source (cs) et cible (cc), leurs éléments (es, ec) et les éléments de leurs tables (ets, etc_).
    cs, cc = aliased(Colonne), aliased(Colonne)
    es, ec, ets, etc_ = (aliased(ElementSchema) for _ in range(4))
    ligne = (
        db
        .execute(
            select(
                Relation.id_relation,
                Relation.nom,
                Relation.cardinalite_source,
                Relation.cardinalite_cible,
                Relation.id_colonne_source,
                Relation.id_colonne_cible,
                cs.id_table.label("id_table_source"),
                cc.id_table.label("id_table_cible"),
            )
            .join(cs, cs.id_element == Relation.id_colonne_source)
            .join(cc, cc.id_element == Relation.id_colonne_cible)
            .join(es, es.id_element == cs.id_element)
            .join(ec, ec.id_element == cc.id_element)
            .join(ets, ets.id_element == cs.id_table)
            .join(etc_, etc_.id_element == cc.id_table)
            .where(
                Relation.id_relation == id_relation,
                es.id_projet == id_projet,
                ec.id_projet == id_projet,
                es.date_suppression.is_(None),
                ec.date_suppression.is_(None),
                ets.date_suppression.is_(None),
                etc_.date_suppression.is_(None),
            ),
        )
        .mappings()
        .first()
    )
    if ligne is None:
        return None
    # Mêmes champs, dans le même ordre, que la relation enregistrée à l'ajout (donnees_apres) : l'historique se compare.
    return {
        "id": ligne["id_relation"],
        "name": ligne["nom"],
        "sourceTableId": ligne["id_table_source"],
        "targetTableId": ligne["id_table_cible"],
        "sourceFieldId": ligne["id_colonne_source"],
        "targetFieldId": ligne["id_colonne_cible"],
        "sourceCardinality": ligne["cardinalite_source"],
        "targetCardinality": ligne["cardinalite_cible"],
    }


def supprimer_relation(
    db: Session,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    id_relation: str,
) -> RelationSupprimee:
    """Retire la relation du schéma du projet et inscrit l'opération de suppression (cible « relation »).

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur a déjà été
    contrôlé (routers/relations.py, dépendance projet_modifiable). Un seul appel, sans confirmation : une relation n'a
    rien qui dépende d'elle.

    Choix à valider (le dossier ne décrit pas ce cas) : la ligne `relation` est **retirée** de la table, car `relation`
    n'a pas de date de suppression (P4 ne vise que les tables et les colonnes). L'état avant est gardé dans l'opération
    (`donnees_avant`, P4 : l'historique est conservé). Le nom redevient libre (RG-10) et l'identifiant aussi : annuler
    la suppression dans l'éditeur renvoie la même relation par POST …/relations.

    Les écritures forment un bloc indivisible ; cette fonction n'appelle pas commit() : c'est la route qui valide.
    """
    id_projet = projet.id_projet

    # RG-29 (prise de main, CU 2.6) : le contrôle « aucun autre concepteur ne détient la main » viendra ici.

    avant = _relation_visible(db, id_projet, id_relation)
    if avant is None:
        # Motif métier explicite : le front le distingue du 404 par défaut de FastAPI (« Not Found », route absente).
        raise HTTPException(status_code=404, detail="Relation introuvable dans ce projet.")

    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        db.execute(delete(Relation).where(Relation.id_relation == id_relation))  # part tout de suite
        operation = {"cible": "relation", "action": "suppression", "id_entite": id_relation, "avant": avant}
        inscrire_operation(db, id_projet, id_utilisateur, numero_sequence, operation)
    except SQLAlchemyError:  # échec technique : tout est annulé, la relation reste en place
        db.rollback()
        raise

    return RelationSupprimee(id_relation=id_relation, numero_sequence=numero_sequence)
