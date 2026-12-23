"""Ajout (CU 2.4, DRAFTDB-17) et suppression (suite du CU 2.4) d'une relation, c'est-à-dire d'une clé étrangère entre
deux colonnes.

Les lectures et écritures passent par les dépôts (app/repositories) : ce module ne contient aucune requête.
"""

from typing import Any, NoReturn
from uuid import UUID

from fastapi import HTTPException

from app.repositories import ContrainteViolee, Depots, ErreurBase, ValeurRefusee
from app.schemas.avertissements import avertissements_relation
from app.schemas.chartdb import Diagramme
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.relations import RelationAjout, RelationAjoutee, RelationSupprimee
from app.services.ecritures import refuser_ecriture
from app.services.importer import construire_lignes


def _refuser(detail: str) -> NoReturn:
    raise HTTPException(status_code=422, detail=detail)


async def _charger_colonnes(
    depots: Depots,
    id_projet: UUID,
    relation: RelationAjout,
) -> tuple[dict[str, Any], dict[str, Any]]:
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
    tables = await depots.relations.tables_actives(id_projet, [relation.source_table_id, relation.target_table_id])
    # Colonnes source et cible actives du projet, indexées par identifiant, avec ce que RG-13 demande de relire.
    colonnes = await depots.relations.colonnes_pour_relation(
        id_projet,
        [relation.source_field_id, relation.target_field_id],
    )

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


async def _verifier_regles(depots: Depots, id_projet: UUID, relation: RelationAjout, cible: dict[str, Any]) -> None:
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
    if await depots.relations.existe(relation.id):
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

    if await depots.relations.nom_pris(id_projet, relation.name):
        _refuser(f"Une relation du projet porte déjà le nom {relation.name!r} (sans tenir compte de la casse, RG-10).")


async def ajouter_relation(
    depots: Depots,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    relation: RelationAjout,
) -> RelationAjoutee:
    """Ajoute la relation au schéma du projet et inscrit l'opération d'ajout (cible « relation »).

    `projet` est la ligne du projet, chargée avec verrou et dont le rôle de concepteur de l'utilisateur
    a déjà été contrôlé (routers/relations.py, dépendance projet_modifiable). Les écritures forment un bloc
    indivisible ; cette fonction n'appelle pas commit() : `get_session_async` valide la transaction, une seule fois.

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
        source, cible = await _charger_colonnes(depots, id_projet, relation)
        await _verifier_regles(depots, id_projet, relation, cible)

        # même couple de colonnes, même sens (colonnes actives : elles viennent d'être relues)
        en_double = await depots.relations.en_double(relation.source_field_id, relation.target_field_id)
        avertissements = avertissements_relation(
            relation,
            source["type_donnee"],
            cible["type_donnee"],
            nom_source=f"{source['nom_table']}.{source['nom']}",
            nom_cible=f"{cible['nom_table']}.{cible['nom']}",
            en_double=en_double,
        )

        # La ligne vient de construire_lignes, comme à l'import (importer.py) : mêmes valeurs enregistrées.
        await depots.relations.ajouter(
            ligne,
        )  # l'INSERT part ici, dans le try : un refus de la base donne le 422 avec rollback
        operation = {"cible": "relation", "action": "ajout", "id_entite": relation.id, "apres": enregistree}
        await depots.historique.inscrire_operation(id_projet, id_utilisateur, numero_sequence, operation)
    except (ContrainteViolee, ValeurRefusee) as erreur:
        # Valeur refusée par PostgreSQL (NUL), ou contrainte violée : course improbable, le projet est verrouillé.
        await refuser_ecriture(depots, erreur, "Relation refusée")

    return RelationAjoutee(relation=enregistree, numero_sequence=numero_sequence, avertissements=avertissements)


async def _relation_visible(depots: Depots, id_projet: UUID, id_relation: str) -> dict | None:
    """Relit la relation au format ChartDB (P1) si elle est visible dans le schéma courant du projet, sinon None.

    Visible : ses deux colonnes et leurs tables appartiennent au projet et ne sont pas supprimées logiquement (RG-15),
    comme à l'ouverture du projet (lecture.py). Une relation inconnue, d'un autre projet ou masquée par la suppression
    de sa table ou de sa colonne est donc « introuvable », sans dire laquelle de ces raisons (ne rien révéler d'un
    autre projet).
    """
    ligne = await depots.relations.visible(id_projet, id_relation)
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


async def supprimer_relation(
    depots: Depots,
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

    Les écritures forment un bloc indivisible ; cette fonction n'appelle pas commit() : `get_session_async` valide.
    """
    id_projet = projet.id_projet

    # RG-29 (prise de main, CU 2.6) : le contrôle « aucun autre concepteur ne détient la main » viendra ici.

    avant = await _relation_visible(depots, id_projet, id_relation)
    if avant is None:
        # Motif métier explicite : le front le distingue du 404 par défaut de FastAPI (« Not Found », route absente).
        raise HTTPException(status_code=404, detail="Relation introuvable dans ce projet.")

    numero_sequence = projet.numero_sequence + 1  # le projet est verrouillé : personne d'autre ne le prend (RG-16)

    try:
        await depots.relations.supprimer(id_relation)  # part tout de suite
        operation = {"cible": "relation", "action": "suppression", "id_entite": id_relation, "avant": avant}
        await depots.historique.inscrire_operation(id_projet, id_utilisateur, numero_sequence, operation)
    except ErreurBase:  # échec technique : tout est annulé, la relation reste en place
        await depots.rollback()
        raise

    return RelationSupprimee(id_relation=id_relation, numero_sequence=numero_sequence)
