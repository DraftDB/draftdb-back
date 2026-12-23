"""Tests de la liste et de la consultation des versions (CU 3.2) contre la vraie base PostgreSQL.

Les versions nommées sont créées par la route de CU 3.1 ; les versions automatiques, qu'aucune route ne crée
encore, sont insérées en SQL. Rappel : la route et les fixtures partagent la même session, un rollback annule
aussi les données de la fixture (voir CLAUDE.md) : les cas de rollback ne comparent que des comptes filtrés.
"""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from tests.conftest import en_tete, i

integration = pytest.mark.integration

CHAMPS_LISTE = {
    "id_version", "id_projet", "nature", "numero", "nom", "description", "statut", "numero_sequence",
    "date_creation", "id_auteur",
}


def _un(db, sql, **p):
    return db.execute(text(sql), p).scalar_one()


def _url(monde, id_version=None, projet=None):
    base = f"/api/projets/{projet or monde['projet']}/versions"
    return base if id_version is None else f"{base}/{id_version}"


def _get(client, monde, id_version=None, utilisateur="responsable", projet=None):
    return client.get(_url(monde, id_version, projet), headers=en_tete(monde[utilisateur]))


def _ajouter_table(client, monde, suffixe="a", nom="client"):
    corps = {
        "id": i(f"t_{suffixe}"), "name": nom,
        "fields": [{"id": i(f"c_{suffixe}"), "name": "id", "type": {"id": "integer"}, "primaryKey": True,
                    "nullable": False}],
    }
    r = client.post(f"/api/projets/{monde['projet']}/tables", json=corps, headers=en_tete(monde["responsable"]))
    assert r.status_code == 201, r.text


def _version_nommee(client, monde, nom="V1"):
    r = client.post(_url(monde), json={"nom": nom, "description": f"Description {nom}"},
                    headers=en_tete(monde["responsable"]))
    assert r.status_code == 201, r.text
    return r.json()


def _version_auto(db, monde, sequence=0, date=None, diagramme=None, projet=None):
    """Insère une version automatique (sans numéro, nom, description ni statut : RG-18)."""
    return db.execute(
        text("""INSERT INTO version (nature, numero_sequence, instantane, date_creation, id_projet)
                VALUES ('AUTOMATIQUE', :s, CAST(:i AS jsonb), COALESCE(:d, now()), :p) RETURNING id_version"""),
        {"s": sequence, "i": json.dumps(diagramme or {"tables": [], "relationships": []}), "d": date,
         "p": projet or monde["projet"]},
    ).scalar_one()


def _compteurs(db, projet):
    """(versions, opérations, éléments, numéro de séquence, événements du journal) du projet."""
    return (
        _un(db, "SELECT count(*) FROM version WHERE id_projet = :p", p=projet),
        _un(db, "SELECT count(*) FROM operation WHERE id_projet = :p", p=projet),
        _un(db, "SELECT count(*) FROM element_schema WHERE id_projet = :p", p=projet),
        _un(db, "SELECT numero_sequence FROM projet WHERE id_projet = :p", p=projet),
        _un(db, "SELECT count(*) FROM evenement_journal WHERE id_projet = :p", p=projet),
    )


def _consultations(db, projet):
    return _un(db, "SELECT count(*) FROM evenement_journal WHERE id_projet = :p AND nature = 'CONSULTATION'",
               p=projet)


# --- Liste ---------------------------------------------------------------------------------------------

@integration
def test_liste_vide(client_db, monde):
    r = _get(client_db, monde)
    assert r.status_code == 200 and r.json() == []


@integration
def test_liste_plusieurs_versions_sans_instantane(client_db, monde, db_session):
    _ajouter_table(client_db, monde)
    nommee = _version_nommee(client_db, monde)
    _version_auto(db_session, monde, sequence=0)
    r = _get(client_db, monde, utilisateur="relecteur")  # tout participant, quel que soit son rôle
    assert r.status_code == 200
    liste = r.json()
    assert len(liste) == 2
    for element in liste:
        assert set(element) == CHAMPS_LISTE  # ni « diagramme » ni « instantane »
    par_nature = {e["nature"]: e for e in liste}
    assert par_nature["NOMMEE"]["id_version"] == nommee["id_version"]
    assert (par_nature["NOMMEE"]["numero"], par_nature["NOMMEE"]["nom"], par_nature["NOMMEE"]["statut"]) == (
        1, "V1", "BROUILLON")
    assert par_nature["NOMMEE"]["description"] == "Description V1"
    assert par_nature["NOMMEE"]["id_auteur"] == str(monde["responsable"])
    auto = par_nature["AUTOMATIQUE"]
    assert (auto["numero"], auto["nom"], auto["description"], auto["statut"]) == (None, None, None, None)


@integration
def test_liste_triee_par_sequence_puis_date(client_db, monde, db_session):
    maintenant = datetime.now(UTC)
    a = _version_auto(db_session, monde, sequence=1, date=maintenant)
    b = _version_auto(db_session, monde, sequence=3, date=maintenant - timedelta(days=2))
    c = _version_auto(db_session, monde, sequence=3, date=maintenant)  # même séquence que b, plus récente
    d = _version_auto(db_session, monde, sequence=2, date=maintenant + timedelta(days=2))
    ordre = [e["id_version"] for e in _get(client_db, monde).json()]
    assert ordre == [str(c), str(b), str(d), str(a)]


@integration
def test_liste_ne_lit_pas_l_instantane_et_n_ecrit_rien(client_db, monde, db_session):
    _version_nommee(client_db, monde)
    _version_auto(db_session, monde)
    avant = _compteurs(db_session, monde["projet"])
    requetes: list[str] = []

    def espion(conn, curseur, statement, *args):
        requetes.append(statement)

    connexion = db_session.get_bind()
    event.listen(connexion, "before_cursor_execute", espion)
    try:
        assert _get(client_db, monde).status_code == 200
    finally:
        event.remove(connexion, "before_cursor_execute", espion)
    lectures = [q for q in requetes if "FROM version" in q]
    assert lectures, "la liste doit lire la table version"
    assert all("instantane" not in q for q in lectures)
    assert _compteurs(db_session, monde["projet"]) == avant  # y compris le journal : liste non tracée


# --- Consultation --------------------------------------------------------------------------------------

@integration
def test_consultation_version_nommee(client_db, monde, db_session):
    _ajouter_table(client_db, monde)
    nommee = _version_nommee(client_db, monde)
    _ajouter_table(client_db, monde, "b", "commande")  # le schéma courant évolue après la version
    stocke = _un(db_session, "SELECT instantane FROM version WHERE id_version = :v", v=nommee["id_version"])
    r = _get(client_db, monde, nommee["id_version"])
    assert r.status_code == 200, r.text
    corps = r.json()
    assert set(corps) == CHAMPS_LISTE | {"diagramme"}
    assert corps["diagramme"] == stocke
    assert [t["id"] for t in corps["diagramme"]["tables"]] == [i("t_a")]  # état figé, sans la table ajoutée après
    assert {k: corps[k] for k in CHAMPS_LISTE} == {**nommee, "date_creation": corps["date_creation"]}


@integration
def test_consultation_version_automatique(client_db, monde, db_session):
    diagramme = {"id": "d", "tables": [{"id": "t1", "name": "x"}], "relationships": []}
    id_version = _version_auto(db_session, monde, sequence=5, diagramme=diagramme)
    r = _get(client_db, monde, id_version)
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["nature"] == "AUTOMATIQUE" and corps["numero_sequence"] == 5
    assert (corps["numero"], corps["nom"], corps["description"], corps["statut"]) == (None, None, None, None)
    assert corps["diagramme"] == diagramme


@integration
def test_consultation_par_un_relecteur(client_db, monde):
    nommee = _version_nommee(client_db, monde)
    assert _get(client_db, monde, nommee["id_version"], utilisateur="relecteur").status_code == 200


@integration
def test_consultation_inscrit_un_evenement(client_db, monde, db_session):
    nommee = _version_nommee(client_db, monde)
    assert _consultations(db_session, monde["projet"]) == 0
    assert _get(client_db, monde, nommee["id_version"], utilisateur="relecteur").status_code == 200
    ligne = db_session.execute(
        text("SELECT id_utilisateur, id_projet, details, horodatage FROM evenement_journal "
             "WHERE id_projet = :p AND nature = 'CONSULTATION'"), {"p": monde["projet"]},
    ).one()
    assert ligne.id_utilisateur == monde["relecteur"] and ligne.id_projet == monde["projet"]
    assert ligne.details["id_version"] == nommee["id_version"] and ligne.horodatage is not None
    assert _get(client_db, monde, nommee["id_version"]).status_code == 200
    assert _consultations(db_session, monde["projet"]) == 2  # un événement par consultation


@integration
def test_consultation_n_ecrit_que_dans_le_journal(client_db, monde, db_session):
    _ajouter_table(client_db, monde)
    nommee = _version_nommee(client_db, monde)
    _version_auto(db_session, monde, sequence=1)
    avant = _compteurs(db_session, monde["projet"])
    versions_avant = db_session.execute(text("SELECT * FROM version WHERE id_projet = :p ORDER BY id_version"),
                                        {"p": monde["projet"]}).all()
    assert _get(client_db, monde, nommee["id_version"]).status_code == 200
    apres = _compteurs(db_session, monde["projet"])
    assert apres[:4] == avant[:4]  # version, operation, element_schema, projet.numero_sequence inchangés
    assert apres[4] == avant[4] + 1  # seul le journal reçoit un événement
    assert db_session.execute(text("SELECT * FROM version WHERE id_projet = :p ORDER BY id_version"),
                              {"p": monde["projet"]}).all() == versions_avant


@integration
def test_consultation_un_seul_commit(client_db, monde, db_session, monkeypatch):
    nommee = _version_nommee(client_db, monde)
    appels = []
    reel = Session.commit  # la requête a sa propre session (get_db) : on compte sur la classe
    monkeypatch.setattr(Session, "commit", lambda self: (appels.append(1), reel(self))[1])
    assert _get(client_db, monde, nommee["id_version"]).status_code == 200
    assert appels == [1]


# --- Contrôles d'accès ---------------------------------------------------------------------------------

@integration
@pytest.mark.parametrize("en_tetes", [{}, {"X-User-Id": "pas-un-uuid"}, {"X-User-Id": str(uuid4())}])
def test_401_sur_les_deux_routes(client_db, monde, db_session, en_tetes):
    id_version = _version_auto(db_session, monde)
    avant = _compteurs(db_session, monde["projet"])
    assert client_db.get(_url(monde), headers=en_tetes).status_code == 401
    assert client_db.get(_url(monde, id_version), headers=en_tetes).status_code == 401
    assert _compteurs(db_session, monde["projet"]) == avant  # rien de tracé


@integration
def test_403_etranger_sur_les_deux_routes(client_db, monde, db_session):
    id_version = _version_auto(db_session, monde)
    avant = _compteurs(db_session, monde["projet"])
    r1 = _get(client_db, monde, utilisateur="etranger")
    r2 = _get(client_db, monde, id_version, utilisateur="etranger")
    assert (r1.status_code, r2.status_code) == (403, 403)
    assert _compteurs(db_session, monde["projet"]) == avant


@integration
def test_404_version_inexistante(client_db, monde, db_session):
    avant = _compteurs(db_session, monde["projet"])
    r = _get(client_db, monde, uuid4())
    assert r.status_code == 404 and r.json()["detail"] == "Version introuvable."
    assert _compteurs(db_session, monde["projet"]) == avant


@integration
def test_404_version_d_un_autre_projet(client_db, monde, db_session):
    autre = uuid4()
    db_session.execute(text("INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, 'Autre', :r)"),
                       {"p": autre, "r": monde["responsable"]})
    version_autre = _version_auto(db_session, monde, projet=autre)
    avant = _compteurs(db_session, monde["projet"])
    r = _get(client_db, monde, version_autre)  # le participant connaît l'identifiant, mais pas dans ce projet
    inexistante = _get(client_db, monde, uuid4())
    assert r.status_code == 404 and r.json() == inexistante.json()  # même réponse : l'existence n'est pas révélée
    assert _compteurs(db_session, monde["projet"]) == avant
    assert _consultations(db_session, autre) == 0


@integration
def test_404_projet_inconnu(client_db, monde):
    assert _get(client_db, monde, projet=uuid4()).status_code == 404


@integration
@pytest.mark.parametrize("chemin", ["/api/projets/{p}/versions/pas-un-uuid", "/api/projets/pas-un-uuid/versions",
                                    "/api/projets/pas-un-uuid/versions/pas-un-uuid"])
def test_422_identifiant_invalide(client_db, monde, db_session, chemin):
    avant = _compteurs(db_session, monde["projet"])
    r = client_db.get(chemin.format(p=monde["projet"]), headers=en_tete(monde["responsable"]))
    assert r.status_code == 422
    assert _compteurs(db_session, monde["projet"]) == avant


# --- Atomicité -----------------------------------------------------------------------------------------

@integration
def test_rollback_si_le_journal_echoue(client_db, monde, db_session, monkeypatch):
    """Si l'inscription au journal échoue, rien n'est validé : la consultation n'est pas tracée."""
    from app.repositories import historique

    id_version = _version_auto(db_session, monde)
    # Événement que PostgreSQL refuse (nature de 41 caractères pour un VARCHAR(40)) : vraie DataError de la base.
    reel = historique.EvenementJournal
    monkeypatch.setattr(historique, "EvenementJournal", lambda **k: reel(**{**k, "nature": "X" * 41}))
    with pytest.raises(DataError):
        _get(client_db, monde, id_version)
    assert _consultations(db_session, monde["projet"]) == 0


@integration
def test_swagger_expose_les_deux_routes(client_db):
    chemins = client_db.get("/api/openapi.json").json()["paths"]
    assert "get" in chemins["/api/projets/{id_projet}/versions"]
    assert "get" in chemins["/api/projets/{id_projet}/versions/{id_version}"]
