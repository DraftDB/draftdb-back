"""Import du diagramme obtenu par ChartDB à partir d'un dump (CU 1.5, DRAFTDB-40).

Le serveur ne reçoit jamais le dump : seulement le diagramme, les caractéristiques du fichier
et le rapport (RG-24). Tout est enregistré dans une seule transaction.
"""

from dataclasses import dataclass, field
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.modeles import (
    Base,
    Colonne,
    ColonneIndex,
    ElementSchema,
    EvenementJournal,
    ImportDump,
    IndexSchema,
    Operation,
    Projet,
    Relation,
    TableSchema,
)
from app.schemas.avertissements import Avertissement, avertissements_noms
from app.schemas.chartdb import DBField, Diagramme
from app.schemas.imports import ImportRequest, ImportResponse
from app.schemas.types_colonnes import noms_types_personnalises, types_admis, types_inconnus
from app.services.acces import charger_projet, exiger_participant, exiger_responsable
from app.services.ecritures import refuser_ecriture


def avertissements_import(diagramme: Diagramme, dialecte: str) -> list[Avertissement]:
    """Avertissements non bloquants de l'import (EX-05) : noms (RG-10) et types (RG-11).

    Un type absent de la liste admise pour le dialecte du dump n'empêche pas l'import (EX-14) : l'analyseur de
    ChartDB a pu garder un type qu'il ne connaît pas (extension PostgreSQL, par exemple). Il est signalé pour être
    corrigé dans l'éditeur. L'avertissement « table sans clé primaire » reste propre à l'ajout (dossier, § 5.6.3).
    """
    admis = types_admis(dialecte, noms_types_personnalises(diagramme.custom_types))
    avertissements = []
    for table in diagramme.tables:
        avertissements += avertissements_noms(table)
        avertissements += [
            Avertissement(
                code="TYPE_INCONNU",
                id_element=champ.id,
                message=f"Le type {champ.type.id!r} de la colonne {table.name}.{champ.name} n'est pas un type "
                f"{dialecte} reconnu par DraftDB : à corriger dans l'éditeur (RG-11).",
            )
            for champ in types_inconnus(table.fields, admis)
        ]
    return avertissements


@dataclass
class LignesSchema:
    """Lignes à insérer dans les tables du schéma, une liste de dictionnaires par table."""

    elements: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    colonnes: list[dict] = field(default_factory=list)
    index: list[dict] = field(default_factory=list)
    colonnes_index: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)

    @property
    def nb_elements(self) -> int:
        return len(self.tables) + len(self.colonnes) + len(self.index) + len(self.relations)


def ligne_colonne(champ: DBField, rang: int, id_table: str) -> dict:
    """Ligne de la table `colonne` pour un champ ChartDB (P1). `rang` = position du champ dans `fields`."""
    return {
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
    }


def construire_lignes(diagramme: Diagramme, id_projet: UUID) -> LignesSchema:
    """Traduit un diagramme ChartDB en lignes de tables. Fonction pure : aucun accès à la base."""
    lignes = LignesSchema()
    for table in diagramme.tables:
        lignes.elements.append({"id": table.id, "nature": "TABLE", "projet": id_projet})
        lignes.tables.append({
            "id": table.id,
            "nom": table.name,
            "schema_sql": table.schema_sql,
            "x": table.x,
            "y": table.y,
            "largeur": table.width,
            "couleur": table.color,
            "commentaire": table.comments,
            "est_vue": table.is_view,
        })
        for rang, champ in enumerate(table.fields, start=1):  # rang = ordre dans le tableau fields
            lignes.elements.append({"id": champ.id, "nature": "COLONNE", "projet": id_projet})
            lignes.colonnes.append(ligne_colonne(champ, rang, table.id))
        for index in table.indexes:
            lignes.index.append({
                "id": index.id,
                "nom": index.name,
                "est_unique": index.unique,
                "type_index": index.type,
                "est_cle_primaire": index.is_primary_key,
                "id_table": table.id,
            })
            for rang, id_colonne in enumerate(index.field_ids, start=1):
                lignes.colonnes_index.append({"id_index": index.id, "id_colonne": id_colonne, "rang": rang})
    for rel in diagramme.relationships:
        lignes.relations.append({
            "id": rel.id,
            "nom": rel.name,
            "cardinalite_source": rel.source_cardinality,
            "cardinalite_cible": rel.target_cardinality,
            "id_colonne_source": rel.source_field_id,
            "id_colonne_cible": rel.target_field_id,
        })
    return lignes


def annexes_depuis(diagramme: Diagramme) -> dict:
    """Ce qui n'a pas de table dédiée est conservé au format ChartDB dans Projet.annexes."""
    return {
        "areas": diagramme.areas,
        "notes": diagramme.notes,
        "customTypes": diagramme.custom_types,
        "dependencies": diagramme.dependencies,
    }


# Les dictionnaires de construire_lignes gardent leurs clés historiques (paramètres des anciennes requêtes, réutilisés
# par tables.py, relations.py et modification_table.py) : seules les clés qui diffèrent des attributs du modèle sont
# renommées ici, au moment de l'insertion.
_ATTRIBUTS_ELEMENT = {"id": "id_element", "projet": "id_projet"}
_ATTRIBUTS_TABLE = {"id": "id_element", "x": "position_x", "y": "position_y"}
_ATTRIBUTS_COLONNE = {"id": "id_element"}
_ATTRIBUTS_INDEX = {"id": "id_index"}
_ATTRIBUTS_RELATION = {"id": "id_relation"}


def _inserer(db: Session, modele: type[Base], lignes: list[dict], attributs: dict[str, str] | None = None) -> None:
    """Insère toutes les lignes d'un coup (INSERT groupé, pas une requête par ligne).

    render_nulls : une valeur None est envoyée à NULL, comme avant ; sans cette option, l'INSERT groupé de l'ORM
    omettrait la colonne et la base appliquerait sa valeur par défaut.
    """
    if lignes:
        noms = attributs or {}
        db.execute(
            insert(modele).execution_options(render_nulls=True),
            [{noms.get(cle, cle): valeur for cle, valeur in ligne.items()} for ligne in lignes],
        )


def importer_diagramme(db: Session, id_projet: UUID, id_utilisateur: UUID, requete: ImportRequest) -> ImportResponse:
    projet = charger_projet(db, id_projet, verrouiller=True)  # verrou : un seul import à la fois par projet
    exiger_participant(db, projet, id_utilisateur)
    exiger_responsable(projet, id_utilisateur)

    taille_max = get_settings().import_taille_max_octets
    if requete.fichier.taille_octets > taille_max:
        raise HTTPException(status_code=413, detail=f"Fichier trop volumineux (maximum {taille_max} octets).")

    nb_tables_existantes = db.execute(
        select(func.count())
        .select_from(ElementSchema)
        .where(
            ElementSchema.id_projet == id_projet,
            ElementSchema.nature == "TABLE",
            ElementSchema.date_suppression.is_(None),
        ),
    ).scalar_one()
    if nb_tables_existantes > 0 and not requete.confirme_remplacement:
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFIRMATION_REQUISE", "nb_tables_existantes": nb_tables_existantes},
        )

    diagramme = requete.diagramme
    lignes = construire_lignes(diagramme, id_projet)
    avertissements = avertissements_import(diagramme, requete.fichier.dialecte)
    numero_sequence = projet.numero_sequence + 1

    try:  # ruff: ignore[too-many-statements-in-try-clause]
        # Remplacement : suppression logique de l'état précédent, rien n'est effacé (P4).
        # synchronize_session=False : aucun élément n'est chargé dans la session, inutile de relire les lignes.
        db.execute(
            update(ElementSchema)
            .where(ElementSchema.id_projet == id_projet, ElementSchema.date_suppression.is_(None))
            .values(date_suppression=func.now())
            .execution_options(synchronize_session=False),
        )
        _inserer(db, ElementSchema, lignes.elements, _ATTRIBUTS_ELEMENT)
        _inserer(db, TableSchema, lignes.tables, _ATTRIBUTS_TABLE)
        _inserer(db, Colonne, lignes.colonnes, _ATTRIBUTS_COLONNE)
        _inserer(db, IndexSchema, lignes.index, _ATTRIBUTS_INDEX)
        _inserer(db, ColonneIndex, lignes.colonnes_index)
        _inserer(db, Relation, lignes.relations, _ATTRIBUTS_RELATION)

        db.execute(
            update(Projet)
            .where(Projet.id_projet == id_projet)
            .values(
                annexes=annexes_depuis(diagramme),
                type_base=requete.fichier.dialecte,
                numero_sequence=numero_sequence,
            ),
        )

        resume = {
            "tables": len(lignes.tables),
            "colonnes": len(lignes.colonnes),
            "index": len(lignes.index),
            "relations": len(lignes.relations),
        }
        db.add(
            Operation(
                numero_sequence=numero_sequence,
                cible="projet",
                action="import",
                donnees_apres=resume,
                id_projet=id_projet,
                id_auteur=id_utilisateur,
            ),
        )
        db.flush()  # l'INSERT part ici, dans le try : un refus de la base donne le 422 avec rollback
        # L'import ne crée pas de version (dossier, § 4.2.5 et 4.2.9, RG-17) : si le responsable veut figer
        # l'état importé, il crée lui-même une version nommée (CU 3.1). id_version_produite reste donc vide.
        # Le rapport est complété par le serveur (P2) : il compte lui-même les éléments créés.
        rapport = {
            "elements_crees": resume,
            "non_repris": [i.model_dump() for i in requete.rapport.non_repris],
            "avertissements": [a.model_dump() for a in avertissements],
        }
        # RG-24 : seules les caractéristiques du fichier et le rapport sont enregistrés, jamais le contenu du dump.
        id_import = db.execute(
            insert(ImportDump)
            .values(
                nom_fichier=requete.fichier.nom,
                dialecte=requete.fichier.dialecte,
                taille_octets=requete.fichier.taille_octets,
                nb_elements_crees=lignes.nb_elements,
                rapport=rapport,
                id_projet=id_projet,
                id_auteur=id_utilisateur,
            )
            .returning(ImportDump.id_import),  # la base fournit id_import
        ).scalar_one()
        db.add(
            EvenementJournal(
                nature="IMPORT",
                details={
                    "id_import": str(id_import),
                    "nb_elements_crees": lignes.nb_elements,
                    "remplacement": nb_tables_existantes > 0,
                },
                id_utilisateur=id_utilisateur,
                id_projet=id_projet,
            ),
        )
        db.flush()
        db.commit()
    except (IntegrityError, DataError) as erreur:  # valeur refusée par PostgreSQL (NUL) ou contrainte violée
        refuser_ecriture(db, erreur, "Diagramme refusé", "identifiant déjà utilisé ou contrainte du schéma violée")

    return ImportResponse(
        id_import=id_import,
        numero_sequence=numero_sequence,
        nb_elements_crees=lignes.nb_elements,
        avertissements=avertissements,
    )
