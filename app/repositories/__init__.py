"""Couche de persistance (repositories) : seule couche qui écrit des requêtes SQL.

Routes -> services -> dépôts -> base. Les services n'importent ni SQLAlchemy ni les modèles ORM : ils appellent les
dépôts, reçus dans l'objet `Depots` que FastAPI injecte (`DepotsRequete`).
"""

from app.repositories.colonnes import PROPRIETES_MODIFIABLES
from app.repositories.depots import Depots, DepotsRequete, FabriqueDepots, FabriqueDepotsRequete, get_depots
from app.repositories.erreurs import ContrainteViolee, ErreurBase, ValeurRefusee
from app.repositories.schema import LignesSchema

__all__ = [
    "PROPRIETES_MODIFIABLES",
    "ContrainteViolee",
    "Depots",
    "DepotsRequete",
    "ErreurBase",
    "FabriqueDepots",
    "FabriqueDepotsRequete",
    "LignesSchema",
    "ValeurRefusee",
    "get_depots",
]
