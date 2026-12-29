"""Santé · API démarrée alors que la base est arrêtée

Attendus : dossier de conception, § 5.6.3 (limites) : « Base arrêtée : seule la route de santé répond 503 ; les autres
routes répondent 500 ».
Routes : GET /api/health et GET /api/projets/{id_projet}.
"""

import os
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx
import jwt
import pytest

from e2e.conftest import RACINE, SECRET_JWT, _env

pytestmark = pytest.mark.cu("0.0")

DELAI_S = 30


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def serveur_sans_base():
    """Un second serveur, démarré avec le port d'une base qui n'existe pas (aucun service n'écoute dessus)."""
    port = _port_libre()
    # Configuration complète : sans .env (en CI), l'API refuse de démarrer s'il manque un identifiant.
    env = os.environ | {
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": str(_port_libre()),
        "POSTGRES_USER": _env("E2E_PG_USER", "draftdb"),
        "POSTGRES_PASSWORD": _env("E2E_PG_PASSWORD", "draftdb"),
        "POSTGRES_DB": _env("E2E_PG_DB", "draftdb"),
        "JWT_SECRET": SECRET_JWT,
    }
    serveur = subprocess.Popen(  # noqa: S603 (commande fixe, sans entrée extérieure)
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=RACINE,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        fin = time.monotonic() + DELAI_S
        while time.monotonic() < fin:
            try:
                httpx.get(f"{url}/api/health", timeout=2)  # n'importe quelle réponse : le serveur est démarré
                break
            except httpx.HTTPError:
                time.sleep(0.3)
        else:
            pytest.fail(f"Le serveur sans base ne démarre pas en {DELAI_S} s")
        yield url
    finally:
        serveur.terminate()
        try:
            serveur.wait(timeout=10)
        except subprocess.TimeoutExpired:
            serveur.kill()


def test_extra_sante_repond_503(serveur_sans_base):
    """La route de santé répond 503 quand la base est arrêtée

    Référence : § 5.6.3 (limites), § 5.1 (GET /api/health, sortie 503).
    """
    r = httpx.get(f"{serveur_sans_base}/api/health", timeout=10)

    assert r.status_code == 503
    assert r.json() == {"detail": "database indisponible"}


def test_extra_autres_routes_repondent_500(serveur_sans_base):
    """Les autres routes répondent 500 quand la base est arrêtée

    Référence : § 5.6.3 (limites). Le serveur reste en vie et répond : il ne s'arrête pas.
    """
    revendications = {"sub": str(uuid4()), "sid": str(uuid4()), "exp": int(time.time()) + 60}
    jeton = jwt.encode(revendications, SECRET_JWT, algorithm="HS256")  # sans base, aucun compte ne peut se connecter
    en_tetes = {"Authorization": f"Bearer {jeton}"}

    r = httpx.get(f"{serveur_sans_base}/api/projets/{uuid4()}", headers=en_tetes, timeout=10)

    assert r.status_code == 500
    assert httpx.get(f"{serveur_sans_base}/api/health", timeout=10).status_code == 503  # toujours debout
