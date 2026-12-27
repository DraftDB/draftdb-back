"""Écriture de l'opération (dépôt de l'historique, RG-16) et refus de la base (app/services/ecritures.py)."""

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError

from app.repositories.historique import HistoriqueRepository
from app.services.ecritures import refuser_ecriture, refuser_valeur_rejetee


async def _operation(db, monde, numero):
    return (
        (
            await db.execute(
                text("""SELECT cible, action, id_entite, id_auteur, donnees_avant, donnees_apres,
                           donnees_avant IS NULL AS sans_avant, donnees_apres IS NULL AS sans_apres
                    FROM operation WHERE id_projet = :p AND numero_sequence = :n"""),
                {"p": monde["projet"], "n": numero},
            )
        )
        .mappings()
        .one()
    )


@pytest.mark.integration
async def test_ajout_sans_etat_avant_enregistre_null_sql(db_session, monde):
    """Un état absent est un NULL SQL, pas la valeur JSON « null » (les e2e testent `donnees_avant IS NULL`)."""
    await HistoriqueRepository(db_session).inscrire_operation(
        monde["projet"],
        monde["responsable"],
        1,
        {"cible": "table", "action": "ajout", "id_entite": "t1", "apres": {"id": "t1"}},
    )
    operation = await _operation(db_session, monde, 1)
    assert operation["sans_avant"] is True
    assert operation["donnees_apres"] == {"id": "t1"}
    assert (operation["cible"], operation["action"], operation["id_entite"]) == ("table", "ajout", "t1")
    assert operation["id_auteur"] == monde["responsable"]


@pytest.mark.integration
async def test_suppression_sans_etat_apres_enregistre_null_sql(db_session, monde):
    await HistoriqueRepository(db_session).inscrire_operation(
        monde["projet"],
        monde["responsable"],
        1,
        {"cible": "relation", "action": "suppression", "id_entite": "r1", "avant": {"id": "r1"}},
    )
    operation = await _operation(db_session, monde, 1)
    assert operation["sans_apres"] is True
    assert operation["donnees_avant"] == {"id": "r1"}


@pytest.mark.integration
async def test_le_numero_de_sequence_du_projet_suit_l_operation(db_session, monde):
    """RG-16 : le même numéro est écrit dans `projet` et dans `operation`."""
    await HistoriqueRepository(db_session).inscrire_operation(
        monde["projet"],
        monde["responsable"],
        7,
        {"cible": "table", "action": "modification", "id_entite": "t1", "avant": {}, "apres": {}},
    )
    sequence = (
        await db_session.execute(
            text("SELECT numero_sequence FROM projet WHERE id_projet = :p"),
            {"p": monde["projet"]},
        )
    ).scalar_one()
    assert sequence == 7
    assert (await _operation(db_session, monde, 7))["sans_avant"] is False


class _Session:
    """Dépôts factices : seul rollback() est appelé par les fonctions de refus."""

    def __init__(self):
        self.rollbacks = 0

    async def rollback(self):
        self.rollbacks += 1


class _Diag:
    constraint_name = "uq_exemple"


class _Orig(Exception):
    diag = _Diag()


async def test_valeur_refusee_422_avec_rollback():
    db = _Session()
    with pytest.raises(HTTPException) as erreur:
        await refuser_ecriture(db, DataError("INSERT", {}, Exception("NUL")), "Table refusée")
    assert erreur.value.status_code == 422
    assert erreur.value.detail == (
        "Table refusée : une valeur n'est pas acceptée par la base (caractère NUL, par exemple)."
    )
    assert db.rollbacks == 1


async def test_contrainte_violee_cite_la_contrainte():
    db = _Session()
    with pytest.raises(HTTPException) as erreur:
        await refuser_ecriture(db, IntegrityError("INSERT", {}, _Orig()), "Relation refusée")
    assert erreur.value.detail == "Relation refusée : contrainte du schéma violée (uq_exemple)."
    assert db.rollbacks == 1


async def test_cause_personnalisee():
    with pytest.raises(HTTPException) as erreur:
        await refuser_ecriture(
            _Session(),
            IntegrityError("INSERT", {}, _Orig()),
            "Diagramme refusé",
            "identifiant déjà utilisé ou contrainte du schéma violée",
        )
    assert erreur.value.detail == (
        "Diagramme refusé : identifiant déjà utilisé ou contrainte du schéma violée (uq_exemple)."
    )


async def test_refuser_valeur_rejetee_laisse_l_integrity_error_a_l_appelant():
    db = _Session()
    await refuser_valeur_rejetee(db, IntegrityError("INSERT", {}, _Orig()), "Version refusée")  # ne lève rien
    assert db.rollbacks == 1
