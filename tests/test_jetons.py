"""Tests unitaires des jetons et de l'empreinte des mots de passe (sans base)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.jetons import Identite, empreinte_refresh_token, lire_jwt, nouveau_refresh_token, signer_jwt
from app.mots_de_passe import hacher_mot_de_passe, verifier_mot_de_passe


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


@pytest.mark.parametrize("secret", ["", "trop-court"])
def test_secret_absent_ou_trop_court_refuse_sans_etre_affiche(secret):
    with pytest.raises(ValidationError) as erreur:
        _reglages(secret)
    assert not secret or secret not in str(erreur.value)


def test_lire_jwt():
    reglages, u, s, maintenant = _reglages("s" * 32), uuid4(), uuid4(), datetime.now(UTC)
    valable = signer_jwt(reglages, u, s, maintenant, maintenant + timedelta(minutes=5))
    assert lire_jwt(reglages, valable) == Identite(id_utilisateur=u, id_session=s)
    assert lire_jwt(_reglages("t" * 32), valable) is None
    assert lire_jwt(reglages, signer_jwt(reglages, u, s, maintenant, maintenant - timedelta(seconds=1))) is None


@pytest.mark.parametrize(
    "revendications",
    [
        {"sub": str(uuid4()), "sid": str(uuid4())},  # sans expiration
        {"sub": str(uuid4()), "exp": 4102444800},  # sans connexion
        {"sub": "pas-un-uuid", "sid": str(uuid4()), "exp": 4102444800},
    ],
)
def test_lire_jwt_incomplet(revendications):
    assert lire_jwt(_reglages("s" * 32), jwt.encode(revendications, "s" * 32, algorithm="HS256")) is None


def test_lire_jwt_refuse_l_algorithme_none():
    jeton = jwt.encode({"sub": str(uuid4()), "sid": str(uuid4()), "exp": 4102444800}, None, algorithm="none")
    assert lire_jwt(_reglages("s" * 32), jeton) is None


def test_verifier_mot_de_passe():
    empreinte = hacher_mot_de_passe("un-mot-de-passe-solide")
    assert verifier_mot_de_passe(empreinte, "un-mot-de-passe-solide")
    assert not verifier_mot_de_passe(empreinte, "un-autre-mot-de-passe")
    assert not verifier_mot_de_passe("seed-pas-un-vrai-hash", "un-mot-de-passe-solide")
    assert not verifier_mot_de_passe(None, "un-mot-de-passe-solide")  # login inconnu


def test_empreinte_argon2_avec_sel():
    a, b = hacher_mot_de_passe("un-mot-de-passe-solide"), hacher_mot_de_passe("un-mot-de-passe-solide")
    assert a.startswith("$argon2id$") and a != b  # sel aléatoire
    assert PasswordHasher().verify(a, "un-mot-de-passe-solide")
