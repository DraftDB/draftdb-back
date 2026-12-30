"""Relations (CU 2.4) : requête et réponse de POST /api/projets/{id_projet}/relations (ajout, DRAFTDB-17), de PUT
(modification, DRAFTDB-84) et réponse de DELETE /api/projets/{id_projet}/relations/{id_relation} (suppression)."""

from pydantic import BaseModel

from app.schemas.avertissements import Avertissement
from app.schemas.chartdb import DBRelationship


class RelationAjout(DBRelationship):
    """Une relation (clé étrangère) au format ChartDB (P1), dont la forme est contrôlée avant toute écriture.

    DBRelationship valide déjà les identifiants (25 caractères au plus), le nom obligatoire (RG-10) et les
    cardinalités « one » ou « many » (RG-13). Sens de la relation : la **source** est la colonne qui porte la clé
    étrangère (côté many), la **cible** la colonne référencée, clé primaire ou unique. L'éditeur retourne la relation
    avant l'envoi si besoin : le serveur n'inverse rien. Ce qui dépend de la base (éléments actifs, identifiant libre,
    cible unique, nom libre) est contrôlé par le service.
    """


class RelationAjoutee(BaseModel):
    relation: dict  # objet DBRelationship de ChartDB tel qu'il est enregistré (P1)
    numero_sequence: int
    avertissements: list[Avertissement]  # toujours présent, liste vide si rien à signaler (EX-05)


class RelationModification(RelationAjout):
    """La relation entière après le changement : seuls le nom et les cardinalités peuvent différer (DRAFTDB-84)."""


class RelationModifiee(RelationAjoutee):
    """Réponse de PUT /api/projets/{id_projet}/relations/{id_relation} : même forme que l'ajout."""


class RelationSupprimee(BaseModel):
    """Réponse de DELETE /api/projets/{id_projet}/relations/{id_relation} (suite du CU 2.4)."""

    id_relation: str
    numero_sequence: int
