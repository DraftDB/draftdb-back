# syntax=docker/dockerfile:1
# Image de l'API DraftDB, en deux étapes : la première installe les dépendances avec uv,
# la seconde ne contient que Python, ces dépendances et le code.
#   docker build -t draftdb-back .
# Configuration : variables d'environnement (voir .env.example), jamais copiées dans l'image.

FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim AS dependances

WORKDIR /app

# - bytecode compilé à la construction : démarrage plus rapide, et l'utilisateur final n'a rien à écrire ;
# - copie au lieu de liens : le cache de uv est un volume de construction, absent de l'image ;
# - Python de l'image, jamais téléchargé : son chemin doit être le même dans l'étape finale.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

# Ces deux fichiers seuls : une modification du code ne réinstalle pas les dépendances (cache de couches).
COPY pyproject.toml uv.lock ./

# --locked : échoue si uv.lock ne correspond plus à pyproject.toml. --no-dev : ni pytest, ni ruff, etc.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project


# Même version de Python et même Debian que l'étape précédente (le .venv pointe vers /usr/local/bin/python3.14).
FROM python:3.14-slim-trixie AS production

RUN groupadd --system --gid 999 draftdb \
 && useradd --system --gid 999 --uid 999 --no-create-home --shell /usr/sbin/nologin draftdb

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Fichiers détenus par root : le processus peut les lire, pas les modifier.
COPY --from=dependances /app/.venv ./.venv
COPY app ./app

USER draftdb

EXPOSE 8000

# /api/health interroge aussi la base : « unhealthy » si PostgreSQL est injoignable.
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]

# Forme « exec » : uvicorn est le processus 1 et reçoit SIGTERM. Il laisse 8 s aux requêtes en cours :
# prévoir un délai d'arrêt de 10 s (docker stop -t 10, stop_grace_period).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "8"]
