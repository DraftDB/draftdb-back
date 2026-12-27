"""Tests unitaires des jetons et de l'empreinte des mots de passe (sans base)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from pydantic import SecretStr

from app.config import Settings
from app.jetons import empreinte_refresh_token, nouveau_refresh_token, signer_jwt
from app.mots_de_passe import hacher_mot_de_passe


def _reglages(secret: str) -> Settings:
    return Settings(postgres_user="u", postgres_password="p", postgres_db="d", jwt_secret=SecretStr(secret))


def test_refresh_token_aleatoire_de_256_bits():
    jetons = {nouveau_refresh_token() for _ in range(50)}
    assert len(jetons) == 50 and all(len(j) == 43 for j in jetons)


def test_empreinte_deterministe_de_64_caracteres():
    jeton = nouveau_refresh_token()
    assert empreinte_refresh_token(jeton) == empreinte_refresh_token(jeton)
    assert len(empreinte_refresh_token(jeton)) == 64 and jeton not in empreinte_refresh_token(jeton)
    assert empreinte_refresh_token(jeton) != empreinte_refresh_token(nouveau_refresh_token())


def test_signer_jwt_contient_sub_sid_et_expiration():
    u, s = uuid4(), uuid4()
    maintenant = datetime.now(UTC)
    jeton = signer_jwt(
        _reglages("secret-0123456789-0123456789-0123"), u, s, maintenant, maintenant + timedelta(minutes=5)
    )
    d = jwt.decode(jeton, "secret-0123456789-0123456789-0123", algorithms=["HS256"])
    assert d["sub"] == str(u) and d["sid"] == str(s) and d["exp"] - d["iat"] == 300


def test_jwt_refuse_avec_un_autre_secret():
    maintenant = datetime.now(UTC)
    jeton = signer_jwt(_reglages("secret-0123456789-0123456789-0123"), uuid4(), uuid4(), maintenant, maintenant)
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(jeton, "un-autre-secret-0123456789-0123456789", algorithms=["HS256"], options={"verify_exp": False})


def test_signer_jwt_sans_secret_est_refuse():
    maintenant = datetime.now(UTC)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        signer_jwt(_reglages(""), uuid4(), uuid4(), maintenant, maintenant)


def test_empreinte_argon2_avec_sel():
    a, b = hacher_mot_de_passe("un-mot-de-passe-solide"), hacher_mot_de_passe("un-mot-de-passe-solide")
    assert a.startswith("$argon2id$") and a != b  # sel aléatoire
    assert PasswordHasher().verify(a, "un-mot-de-passe-solide")
