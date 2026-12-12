"""Ajout (CU 2.4, DRAFTDB-17) et suppression (suite du CU 2.4) d'une relation, c'est-à-dire d'une clé étrangère entre
deux colonnes."""

from typing import NoReturn
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.avertissements import avertissements_relation
from app.schemas.chartdb import Diagramme
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.relations import RelationAjout, RelationAjoutee, RelationSupprimee
from app.services.importer import construire_lignes

# Même requête que l'import (importer.py) : la ligne vient de construire_lignes.
_INSERER_RELATION = """INSERT INTO relation (id_relation, nom, cardinalite_source, cardinalite_cible,
                                             id_colonne_source, id_colonne_cible)
                       VALUES (:id, :nom, :cardinalite_source, :cardinalite_cible,
                               :id_colonne_source, :id_colonne_cible)"""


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
        db.execute(
            text("""SELECT t.id_element FROM table_schema t JOIN element_schema e ON e.id_element = t.id_element
                WHERE t.id_element = ANY(:ids) AND e.id_projet = :p AND e.date_suppression IS NULL"""),
            {"ids": [relation.source_table_id, relation.target_table_id], "p": id_projet},
        ).scalars(),
    )
    # Colonnes source et cible actives du projet, indexées par identifiant, avec ce que RG-13 demande de relire :
    # leur table (id_table, nom_table), leur type, clé primaire et unicité, et nb_cles, le nombre de colonnes clé
    # primaire actives de leur table (plus d'une = clé primaire composite).
    colonnes = {
        c["id_element"]: c
        for c in db.execute(
            text("""SELECT c.id_element, c.id_table, c.nom, c.type_donnee, c.cle_primaire, c.est_unique,
                       t.nom AS nom_table,
                       (SELECT count(*) FROM colonne k JOIN element_schema ek ON ek.id_element = k.id_element
                        WHERE k.id_table = c.id_table AND k.cle_primaire AND ek.date_suppression IS NULL) AS nb_cles
                FROM colonne c
                JOIN element_schema e ON e.id_element = c.id_element
                JOIN table_schema t ON t.id_element = c.id_table
                WHERE c.id_element = ANY(:ids) AND e.id_projet = :p AND e.date_suppression IS NULL"""),
            {"ids": [relation.source_field_id, relation.target_field_id], "p": id_projet},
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
    if db.execute(text("SELECT 1 FROM relation WHERE id_relation = :id"), {"id": relation.id}).first():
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

    nom_pris = db.execute(
        text("""SELECT 1 FROM relation r
                JOIN colonne cs ON cs.id_element = r.id_colonne_source
                JOIN element_schema es ON es.id_element = cs.id_element
                WHERE es.id_projet = :p AND lower(r.nom) = lower(:nom)"""),
        {"p": id_projet, "nom": relation.name},
    ).first()
    if nom_pris:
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
            db.execute(  # même couple de colonnes, même sens (colonnes actives : elles viennent d'être relues)
                text("SELECT 1 FROM relation WHERE id_colonne_source = :s AND id_colonne_cible = :c"),
                {"s": relation.source_field_id, "c": relation.target_field_id},
            ).first()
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

        db.execute(text(_INSERER_RELATION), ligne)
        db.execute(
            text("UPDATE projet SET numero_sequence = :seq WHERE id_projet = :p"),
            {"seq": numero_sequence, "p": id_projet},
        )
        db.execute(
            text("""INSERT INTO operation (numero_sequence, cible, action, id_entite, donnees_apres, id_projet,
            id_auteur)
                    VALUES (:seq, 'relation', 'ajout', :id_entite, :apres, :p, :u)""").bindparams(
                bindparam("apres", type_=JSONB),
            ),
            {
                "seq": numero_sequence,
                "id_entite": relation.id,
                "apres": enregistree,
                "p": id_projet,
                "u": id_utilisateur,
            },
        )
    except (IntegrityError, DataError) as erreur:
        db.rollback()
        if isinstance(erreur, DataError):  # valeur refusée par PostgreSQL, par exemple un caractère NUL
            cause = "une valeur n'est pas acceptée par la base (caractère NUL, par exemple)"
        else:  # course improbable : le projet est verrouillé
            cause = (
                f"contrainte du schéma violée ({getattr(getattr(erreur.orig, 'diag', None), 'constraint_name', None)})"
            )
        raise HTTPException(status_code=422, detail=f"Relation refusée : {cause}.") from erreur

    return RelationAjoutee(relation=enregistree, numero_sequence=numero_sequence, avertissements=avertissements)


def _relation_visible(db: Session, id_projet: UUID, id_relation: str) -> dict | None:
    """Relit la relation au format ChartDB (P1) si elle est visible dans le schéma courant du projet, sinon None.

    Visible : ses deux colonnes et leurs tables appartiennent au projet et ne sont pas supprimées logiquement (RG-15),
    comme à l'ouverture du projet (lecture.py). Une relation inconnue, d'un autre projet ou masquée par la suppression
    de sa table ou de sa colonne est donc « introuvable », sans dire laquelle de ces raisons (ne rien révéler d'un
    autre projet).
    """
    ligne = (
        db
        .execute(
            text("""SELECT r.id_relation, r.nom, r.cardinalite_source, r.cardinalite_cible,
                           r.id_colonne_source, r.id_colonne_cible,
                           cs.id_table AS id_table_source, cc.id_table AS id_table_cible
                    FROM relation r
                    JOIN colonne cs ON cs.id_element = r.id_colonne_source
                    JOIN colonne cc ON cc.id_element = r.id_colonne_cible
                    JOIN element_schema es ON es.id_element = cs.id_element
                    JOIN element_schema ec ON ec.id_element = cc.id_element
                    JOIN element_schema ets ON ets.id_element = cs.id_table
                    JOIN element_schema etc ON etc.id_element = cc.id_table
                    WHERE r.id_relation = :r
                      AND es.id_projet = :p AND ec.id_projet = :p
                      AND es.date_suppression IS NULL AND ec.date_suppression IS NULL
                      AND ets.date_suppression IS NULL AND etc.date_suppression IS NULL"""),
            {"r": id_relation, "p": id_projet},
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
        db.execute(text("DELETE FROM relation WHERE id_relation = :r"), {"r": id_relation})
        db.execute(
            text("UPDATE projet SET numero_sequence = :seq WHERE id_projet = :p"),
            {"seq": numero_sequence, "p": id_projet},
        )
        db.execute(
            text("""INSERT INTO
                    operation (numero_sequence, cible, action, id_entite, donnees_avant, id_projet, id_auteur)
                    VALUES (:seq, 'relation', 'suppression', :id_entite, :avant, :p, :u)""").bindparams(
                bindparam("avant", type_=JSONB),
            ),
            {"seq": numero_sequence, "id_entite": id_relation, "avant": avant, "p": id_projet, "u": id_utilisateur},
        )
    except SQLAlchemyError:  # échec technique : tout est annulé, la relation reste en place
        db.rollback()
        raise

    return RelationSupprimee(id_relation=id_relation, numero_sequence=numero_sequence)
