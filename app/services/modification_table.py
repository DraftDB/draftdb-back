"""Modification d'une table et de ses colonnes (CU 2.2, DRAFTDB-15).

Six changements, un seul par requête (RG-16) : renommer la table, ajouter, renommer, modifier ou supprimer une
colonne, changer la clé primaire. Chaque changement est une opération numérotée, avec l'état de la table avant et
après (au format ChartDB, P1), calculé par le serveur à partir de la base lue sous verrou (P2).

`projet` est la ligne du projet, chargée avec verrou (`FOR UPDATE`) et dont le rôle de concepteur a déjà été
contrôlé (routers/tables.py). Les contrôles précèdent toute écriture ; les écritures, le numéro de séquence et
l'opération forment un bloc indivisible. Ce module n'appelle pas commit() : c'est la route qui valide la transaction,
une seule fois, à la fin.
"""

from collections.abc import Callable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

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
from app.services.lecture import reconstituer_diagramme
from app.services.tables import _INSERER_COLONNE, _INSERER_ELEMENT, _table_active, _verifier_types

# Résultat d'un changement : (cible de l'opération, id de l'entité, colonnes dont le type a changé).
_Resultat = tuple[str, str, list[str]]

# Propriété de ModifierColonne -> colonne de la table `colonne`. Liste fermée : jamais de nom venu de la requête.
_COLONNES_MODIFIABLES = {
    "type": "type_donnee",
    "character_maximum_length": "taille",
    "precision": "precision_num",
    "scale": "echelle",
    "nullable": "nullable",
    "unique": "est_unique",
    "increment": "auto_increment",
    "default": "valeur_defaut",
    "collation": "interclassement",
    "comments": "commentaire",
}


def _etat_table(db: Session, projet: ProjetOuvertComplet, id_table: str) -> dict:
    """La table au format ChartDB telle qu'elle est dans le schéma courant (colonnes actives, dans l'ordre du rang).

    Un index qui porte une colonne supprimée disparaît avec elle (RG-15, CU 2.2) : sa ligne n'est pas modifiée,
    mais il n'est ni renvoyé ni conservé dans l'état avant ou après.
    """
    table = next(t for t in reconstituer_diagramme(db, projet)["tables"] if t["id"] == id_table)
    masques = set(
        db.execute(
            text("""SELECT DISTINCT i.id_index FROM index_schema i
                JOIN colonne_index ci ON ci.id_index = i.id_index
                JOIN element_schema e ON e.id_element = ci.id_colonne
                WHERE i.id_table = :t AND e.date_suppression IS NOT NULL"""),
            {"t": id_table},
        ).scalars(),
    )
    return {**table, "indexes": [i for i in table.get("indexes", []) if i["id"] not in masques]}


def _colonne_active(db: Session, id_table: str, id_colonne: str) -> RowMapping:
    """404 si la colonne n'est pas une colonne active de cette table (inconnue, supprimée, d'une autre table)."""
    colonne = (
        db
        .execute(
            text("""SELECT c.* FROM colonne c JOIN element_schema e ON e.id_element = c.id_element
                WHERE c.id_element = :c AND c.id_table = :t AND e.date_suppression IS NULL"""),
            {"c": id_colonne, "t": id_table},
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
        text("""SELECT 1 FROM table_schema t JOIN element_schema e ON e.id_element = t.id_element
                WHERE e.id_projet = :p AND e.date_suppression IS NULL AND t.id_element <> :t
                  AND lower(t.nom) = lower(:nom) AND lower(COALESCE(t.schema_sql, '')) = lower(:schema)"""),
        {"p": id_projet, "t": id_table, "nom": nom, "schema": schema_sql or ""},
    ).first()
    if prise is not None:
        raise HTTPException(
            status_code=422,
            detail=f"Une table du projet porte déjà le nom {nom!r} (sans tenir compte de la casse, RG-10).",
        )


def _verifier_nom_colonne_libre(db: Session, id_table: str, id_colonne: str, nom: str) -> None:
    """RG-10 : le nouveau nom n'est porté par aucune autre colonne active de la table (casse ignorée)."""
    prise = db.execute(
        text("""SELECT 1 FROM colonne c JOIN element_schema e ON e.id_element = c.id_element
                WHERE c.id_table = :t AND e.date_suppression IS NULL AND c.id_element <> :c
                  AND lower(c.nom) = lower(:nom)"""),
        {"t": id_table, "c": id_colonne, "nom": nom},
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
    db.execute(text("UPDATE table_schema SET nom = :nom WHERE id_element = :t"), {"nom": ch.name, "t": id_table})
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
    if db.execute(text("SELECT 1 FROM element_schema WHERE id_element = :i"), {"i": champ.id}).first() is not None:
        raise HTTPException(status_code=422, detail=f"Identifiant ChartDB déjà utilisé : {champ.id!r} (P3).")
    rang = db.execute(
        text("SELECT COALESCE(max(rang), 0) + 1 FROM colonne WHERE id_table = :t"),
        {"t": id_table},
    ).scalar()
    db.execute(text(_INSERER_ELEMENT), {"id": champ.id, "nature": "COLONNE", "projet": projet.id_projet})
    db.execute(
        text(_INSERER_COLONNE),
        {
            "id": champ.id,
            "nom": champ.name,
            "rang": rang,
            "type_donnee": champ.type.id,
            "taille": champ.character_maximum_length,
            "precision_num": champ.precision,
            "echelle": champ.scale,
            "nullable": champ.nullable,
            "est_unique": champ.unique,
            "cle_primaire": champ.primary_key,
            "auto_increment": champ.increment,
            "valeur_defaut": champ.default,
            "interclassement": champ.collation,
            "commentaire": champ.comments,
            "id_table": id_table,
        },
    )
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
    db.execute(text("UPDATE colonne SET nom = :nom WHERE id_element = :c"), {"nom": ch.name, "c": ch.id_colonne})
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
    valeurs = {"c": ch.id_colonne}
    affectations = []
    for propriete in sorted(envoyees):
        valeur = getattr(champs, propriete)
        valeurs[propriete] = valeur.id if propriete == "type" else valeur
        affectations.append(f"{_COLONNES_MODIFIABLES[propriete]} = :{propriete}")  # noms issus de la liste fermée
    db.execute(text(f"UPDATE colonne SET {', '.join(affectations)} WHERE id_element = :c"), valeurs)
    nouveau_type = champs.type if "type" in envoyees else None  # jamais nul s'il est envoyé (validé par le DTO)
    type_change = nouveau_type is not None and normaliser_type(nouveau_type.id) != normaliser_type(
        colonne["type_donnee"],
    )
    return "colonne", ch.id_colonne, [ch.id_colonne] if type_change else []


def _liens_de_la_colonne(db: Session, id_table: str, id_colonne: str) -> dict:
    """Clés étrangères (dans les deux sens) et index qui touchent la colonne, au format du 409 de CU 2.3."""
    relations = (
        db
        .execute(
            text("""SELECT r.id_relation, r.nom, cs.id_table AS table_source, cc.id_table AS table_cible,
                       r.id_colonne_source, r.id_colonne_cible
                FROM relation r
                JOIN colonne cs ON cs.id_element = r.id_colonne_source
                JOIN colonne cc ON cc.id_element = r.id_colonne_cible
                JOIN element_schema es ON es.id_element = r.id_colonne_source
                JOIN element_schema ec ON ec.id_element = r.id_colonne_cible
                WHERE es.date_suppression IS NULL AND ec.date_suppression IS NULL
                  AND (r.id_colonne_source = :c OR r.id_colonne_cible = :c)
                ORDER BY r.id_relation"""),
            {"c": id_colonne},
        )
        .mappings()
        .all()
    )
    index = (
        db
        .execute(
            text("""SELECT i.id_index, i.nom FROM index_schema i JOIN colonne_index ci ON ci.id_index = i.id_index
                WHERE i.id_table = :t AND ci.id_colonne = :c ORDER BY i.id_index"""),
            {"t": id_table, "c": id_colonne},
        )
        .mappings()
        .all()
    )
    return {
        "cles_etrangeres": [
            {
                "id": r["id_relation"],
                "name": r["nom"],
                "sourceTableId": r["table_source"],
                "targetTableId": r["table_cible"],
                "sourceFieldId": r["id_colonne_source"],
                "targetFieldId": r["id_colonne_cible"],
            }
            for r in relations
        ],
        "index": [{"id": i["id_index"], "name": i["nom"]} for i in index],
    }


def _supprimer_colonne(
    db: Session,
    _projet: ProjetOuvertComplet,
    id_table: str,
    _avant: dict,
    ch: SupprimerColonne,
) -> _Resultat:
    _colonne_active(db, id_table, ch.id_colonne)
    liens = _liens_de_la_colonne(db, id_table, ch.id_colonne)
    if (liens["cles_etrangeres"] or liens["index"]) and not ch.confirme_suppression:
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_REQUISE", **liens})
    # RG-15, P4 : suppression logique de la colonne seule ; ses relations et ses index disparaissent du schéma
    # courant avec elle, sans que leurs lignes soient modifiées (comme en CU 2.3).
    db.execute(text("UPDATE element_schema SET date_suppression = now() WHERE id_element = :c"), {"c": ch.id_colonne})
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
    db.execute(
        text("""UPDATE colonne c SET cle_primaire = (c.id_element = ANY(:ids))
                FROM element_schema e
                WHERE e.id_element = c.id_element AND e.date_suppression IS NULL AND c.id_table = :t"""),
        {"ids": list(ch.ids_colonnes), "t": id_table},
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
        relations = (
            db
            .execute(
                text("""SELECT r.id_relation, r.nom, cs.nom AS nom_source, cs.type_donnee AS type_source,
                           cc.nom AS nom_cible, cc.type_donnee AS type_cible
                    FROM relation r
                    JOIN colonne cs ON cs.id_element = r.id_colonne_source
                    JOIN colonne cc ON cc.id_element = r.id_colonne_cible
                    JOIN element_schema es ON es.id_element = r.id_colonne_source
                    JOIN element_schema ec ON ec.id_element = r.id_colonne_cible
                    WHERE es.date_suppression IS NULL AND ec.date_suppression IS NULL
                      AND (r.id_colonne_source = ANY(:ids) OR r.id_colonne_cible = ANY(:ids))
                    ORDER BY r.id_relation"""),
                {"ids": colonnes_retypees},
            )
            .mappings()
            .all()
        )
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


def _inscrire_operation(
    db: Session,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    numero_sequence: int,
    details: dict,
) -> None:
    """RG-16 : numéro de séquence écrit dans `projet` et dans `operation`, dans la même transaction.

    `details` : cible, id_entite, avant, apres (colonnes de `operation` propres à ce changement).
    """
    db.execute(
        text("UPDATE projet SET numero_sequence = :seq WHERE id_projet = :p"),
        {"seq": numero_sequence, "p": projet.id_projet},
    )
    db.execute(
        text("""INSERT INTO operation (numero_sequence, cible, action, id_entite, donnees_avant, donnees_apres,
                                       id_projet, id_auteur)
                VALUES (:seq, :cible, 'modification', :id_entite, :avant, :apres, :p, :u)""").bindparams(
            bindparam("avant", type_=JSONB),
            bindparam("apres", type_=JSONB),
        ),
        {"seq": numero_sequence, "p": projet.id_projet, "u": id_utilisateur, **details},
    )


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
        _inscrire_operation(
            db,
            projet,
            id_utilisateur,
            numero_sequence,
            {"cible": cible, "id_entite": id_entite, "avant": avant, "apres": apres},
        )
        avertissements = _avertissements(db, apres, colonnes_retypees)
    except (IntegrityError, DataError) as erreur:
        db.rollback()
        if isinstance(erreur, DataError):  # valeur refusée par PostgreSQL, par exemple un caractère NUL
            raise HTTPException(
                status_code=422,
                detail="Modification refusée : une valeur n'est pas acceptée par la base (caractère NUL, par exemple).",
            ) from erreur
        contrainte = getattr(getattr(erreur.orig, "diag", None), "constraint_name", None)
        raise HTTPException(
            status_code=422,
            detail=f"Modification refusée : contrainte du schéma violée ({contrainte}).",
        ) from erreur
    except SQLAlchemyError:  # échec technique : tout est annulé, l'état précédent reste intact
        db.rollback()
        raise

    return TableModifiee(
        table=apres,
        numero_sequence=numero_sequence,
        avertissements=avertissements,
        avertissement=avertissements[0] if avertissements else None,
    )
