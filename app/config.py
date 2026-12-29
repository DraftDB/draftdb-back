"""Configuration de l'API, lue depuis les variables d'environnement et le fichier .env."""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

# Le reverse proxy transmet /api/ au serveur (dossier de conception, figure 1).
API_PREFIX = "/api"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5433

    # Pool de connexions de l'engine asynchrone : connexions gardées ouvertes, et connexions en plus tolérées en pointe.
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # Taille maximale du dump déclarée par le navigateur (cahier des charges, CU 1.5 : « à fixer »).
    import_taille_max_octets: int = 50 * 1024 * 1024

    # Authentification (CU 0.1, CU 0.2) : JWT d'accès signé en HS256, refresh token opaque dont seule l'empreinte est
    # stockée. Le secret vient de l'environnement (JWT_SECRET), jamais du code ; absent ou trop court (HS256 demande
    # 256 bits), le serveur refuse de démarrer.
    jwt_secret: Annotated[SecretStr, Field(min_length=32)]
    jwt_duree_minutes: int = 5  # durée du JWT d'accès (proposée : entre 5 et 10 minutes, plutôt 5)
    refresh_inactivite_minutes: int = 120  # inactivité avant expiration d'une connexion (proposée : 2 heures)
    cookie_secure: bool = True  # cookie du refresh token en HTTPS seulement ; COOKIE_SECURE=false en développement

    # Blocage d'un compte (RG-03) : après ce nombre d'échecs successifs, pendant cette durée (proposée : 5 minutes).
    blocage_seuil: int = 5
    blocage_minutes: int = 5

    def _url(self, pilote: str) -> URL:
        return URL.create(
            pilote,
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def database_url(self) -> URL:
        """URL synchrone (psycopg 3) : l'application n'en a plus besoin.

        Seul `tests/test_modeles.py` la lit (l'inspecteur de SQLAlchemy est synchrone)."""
        return self._url("postgresql+psycopg")

    @property
    def database_url_async(self) -> URL:
        """URL asynchrone (asyncpg) : celle de l'engine créé au démarrage de l'application (app/database.py)."""
        return self._url("postgresql+asyncpg")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
