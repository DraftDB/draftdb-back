"""Règle d'architecture (dossier, § 5.3) : seuls les dépôts (app/repositories) parlent à la base.

Les services et les routes n'importent ni SQLAlchemy ni les modèles ORM, et n'ont pas de session : ils reçoivent
l'objet `Depots`. Ce test lit le code source, il n'a besoin ni de base ni de serveur.
"""

import ast
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent / "app"
# /api/health vérifie la connexion elle-même (SELECT 1 sur la session asynchrone) : exception documentée.
FICHIERS = sorted(
    chemin
    for dossier in ("services", "routers")
    for chemin in (RACINE / dossier).glob("*.py")
    if chemin.name != "health.py"
)
INTERDITS = ("sqlalchemy", "app.modeles", "app.database")


def _imports(chemin: Path) -> list[str]:
    noms = []
    for noeud in ast.walk(ast.parse(chemin.read_text(encoding="utf-8"))):
        if isinstance(noeud, ast.Import):
            noms += [alias.name for alias in noeud.names]
        elif isinstance(noeud, ast.ImportFrom) and noeud.module:
            noms.append(noeud.module)
    return noms


def test_il_y_a_des_fichiers_a_controler():
    assert len(FICHIERS) > 10


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda chemin: f"{chemin.parent.name}/{chemin.name}")
def test_ni_sqlalchemy_ni_modele_ni_session_hors_des_depots(chemin):
    importes = [nom for nom in _imports(chemin) if nom.split(".")[0] in INTERDITS or nom.startswith(INTERDITS[1:])]
    assert importes == [], f"{chemin.name} importe {importes} : passer par un dépôt (app/repositories)"
