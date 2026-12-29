"""Socle des tests de bout en bout (e2e) de l'API DraftDB.

Les tests e2e parlent à un VRAI serveur (uvicorn) par HTTP, sur une base PostgreSQL dédiée :
aucun module de ``app`` n'est importé ici. Les attendus viennent des dossiers de CU et des cahiers
de recette, pas du code.

Configuration (variables d'environnement, valeurs par défaut = pile ``docker-compose.e2e.yml``) :

- ``E2E_BASE_URL`` : URL d'un serveur déjà démarré. Sans elle, le socle démarre lui-même
  ``uvicorn app.main:app`` sur ``E2E_PORT`` (8001) et l'arrête à la fin de la session.
- ``E2E_PG_HOST``, ``E2E_PG_PORT`` (5434), ``E2E_PG_USER``, ``E2E_PG_PASSWORD``, ``E2E_PG_DB`` : base
  utilisée pour préparer les données (comptes, participations) et pour les vérifications en base.
- ``E2E_REQUIRED=1`` (en CI) : si le serveur ou la base ne répond pas, la session ÉCHOUE au lieu de
  passer les tests en « skipped » (pas de faux vert).

Conventions imposées à la collecte (un écart fait échouer la collecte) :

- chaque test porte ``@pytest.mark.cu("x.y")`` ;
- son nom est ``test_tNN_…`` (NN = numéro du test dans le cahier de recette du CU) ou
  ``test_extra_…`` (cas absent du cahier, à y ajouter) ;
- la première ligne de sa docstring est l'intitulé du test ; la première ligne de la docstring du
  module est le titre du CU (« CU 2.1 · Ajouter une table »).

En fin de session, le socle écrit ``e2e/resultats_recette.md`` (un tableau par CU, puis le bilan
général au format des cahiers de recette).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import OperationalError

from e2e.donnees import JETONS

DOSSIER_E2E = Path(__file__).resolve().parent
RACINE = DOSSIER_E2E.parent
FICHIER_RAPPORT = DOSSIER_E2E / "resultats_recette.md"
JOURNAL_SERVEUR = DOSSIER_E2E / "serveur.log"
DELAI_DEMARRAGE_S = 30
SECRET_JWT = "secret-e2e-0123456789-0123456789-0123"  # serveur jetable des tests, jamais un vrai déploiement
MOT_DE_PASSE = "mot-de-passe-e2e"

NOM_TEST = re.compile(r"^test_(t(?P<num>\d{2})|extra)_\w+")


# ---------------------------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------------------------


def _env(nom: str, defaut: str) -> str:
    return os.environ.get(nom) or defaut


def _obligatoire() -> bool:
    return os.environ.get("E2E_REQUIRED") == "1"


def _indisponible(message: str) -> None:
    """Serveur ou base injoignable : échec de la session en CI, test sauté en local."""
    if _obligatoire():
        pytest.exit(f"E2E_REQUIRED=1 : {message}", returncode=1)
    pytest.skip(f"{message} (lancer `uv run task e2e:up`, ou définir E2E_BASE_URL)")


def _url_base() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=_env("E2E_PG_USER", "draftdb"),
        password=_env("E2E_PG_PASSWORD", "draftdb"),
        host=_env("E2E_PG_HOST", "localhost"),
        port=int(_env("E2E_PG_PORT", "5434")),
        database=_env("E2E_PG_DB", "draftdb"),
    )


# ---------------------------------------------------------------------------------------------
# Serveur et base
# ---------------------------------------------------------------------------------------------


def _attendre_sante(url: str, delai_s: float) -> str | None:
    """Attend que GET /api/health réponde 200. Renvoie None si c'est bon, sinon la dernière erreur."""
    fin = time.monotonic() + delai_s
    derniere = "aucune réponse"
    while time.monotonic() < fin:
        try:
            r = httpx.get(f"{url}/api/health", timeout=2)
            if r.status_code == 200:
                return None
            derniere = f"/api/health répond {r.status_code} : {r.text}"
        except httpx.HTTPError as err:
            derniere = f"/api/health injoignable : {err}"
        time.sleep(0.5)
    return derniere


@pytest.fixture(scope="session")
def base_url():
    """URL du serveur testé. Démarre uvicorn si E2E_BASE_URL n'est pas fourni."""
    url = os.environ.get("E2E_BASE_URL")
    if url:
        erreur = _attendre_sante(url.rstrip("/"), DELAI_DEMARRAGE_S)
        if erreur:
            _indisponible(f"serveur {url} : {erreur}")
        yield url.rstrip("/")
        return

    port = _env("E2E_PORT", "8001")
    url = f"http://127.0.0.1:{port}"
    env = os.environ | {
        "POSTGRES_HOST": _env("E2E_PG_HOST", "localhost"),
        "POSTGRES_PORT": _env("E2E_PG_PORT", "5434"),
        "POSTGRES_USER": _env("E2E_PG_USER", "draftdb"),
        "POSTGRES_PASSWORD": _env("E2E_PG_PASSWORD", "draftdb"),
        "POSTGRES_DB": _env("E2E_PG_DB", "draftdb"),
        "JWT_SECRET": SECRET_JWT,
        "COOKIE_SECURE": "false",
    }
    with JOURNAL_SERVEUR.open("w", encoding="utf-8") as journal:
        serveur = subprocess.Popen(  # noqa: S603 (commande fixe, sans entrée extérieure)
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port],
            cwd=RACINE,
            env=env,
            stdout=journal,
            stderr=subprocess.STDOUT,
        )
        try:
            erreur = _attendre_sante(url, DELAI_DEMARRAGE_S)
            if erreur:
                _indisponible(f"serveur démarré sur le port {port} : {erreur} (voir {JOURNAL_SERVEUR.name})")
            yield url
        finally:
            serveur.terminate()
            try:
                serveur.wait(timeout=10)
            except subprocess.TimeoutExpired:
                serveur.kill()


@pytest.fixture(scope="session")
def api(base_url):
    """Client HTTP vers le serveur testé."""
    with httpx.Client(base_url=base_url, timeout=30) as client:
        yield client


@pytest.fixture(scope="session")
def moteur() -> Engine:
    moteur = create_engine(_url_base())
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1"))
    except OperationalError as err:
        _indisponible(f"base PostgreSQL {_url_base().render_as_string()} injoignable : {err.orig}")
    return moteur


class Base:
    """Accès direct à la base : préparer ce qu'aucune route ne crée encore, et vérifier les écritures.

    Chaque appel est une transaction validée immédiatement (les données e2e restent en base, ce qui
    est voulu : la pile e2e est jetable et chaque test travaille sur son propre projet).
    """

    def __init__(self, moteur: Engine, base_url: str) -> None:
        self._moteur = moteur
        self._base_url = base_url

    def executer(self, sql: str, **params: Any) -> None:
        with self._moteur.begin() as connexion:
            connexion.execute(text(sql), params)

    def valeur(self, sql: str, **params: Any) -> Any:
        with self._moteur.connect() as connexion:
            return connexion.execute(text(sql), params).scalar_one()

    def ligne(self, sql: str, **params: Any) -> dict[str, Any] | None:
        with self._moteur.connect() as connexion:
            r = connexion.execute(text(sql), params).mappings().first()
            return dict(r) if r else None

    def lignes(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        with self._moteur.connect() as connexion:
            return [dict(r) for r in connexion.execute(text(sql), params).mappings()]

    # Raccourcis utilisés par plusieurs CU
    def sequence(self, id_projet: UUID) -> int:
        return self.valeur("SELECT numero_sequence FROM projet WHERE id_projet = :p", p=id_projet)

    def nb_operations(self, id_projet: UUID) -> int:
        return self.valeur("SELECT count(*) FROM operation WHERE id_projet = :p", p=id_projet)

    def nb_evenements(self, id_projet: UUID) -> int:
        return self.valeur("SELECT count(*) FROM evenement_journal WHERE id_projet = :p", p=id_projet)

    def tables_actives(self, id_projet: UUID) -> set[str]:
        lignes = self.lignes(
            """SELECT t.nom FROM table_schema t JOIN element_schema e ON e.id_element = t.id_element
               WHERE e.id_projet = :p AND e.date_suppression IS NULL""",
            p=id_projet,
        )
        return {l["nom"] for l in lignes}

    def creer_utilisateur(self, prefixe: str) -> UUID:
        """Crée un compte par la vraie route d'inscription (CU 0.1) et garde son JWT pour `en_tete`."""
        r = httpx.post(
            f"{self._base_url}/api/auth/inscription",
            json={"login": f"e2e-{prefixe}-{uuid4().hex[:12]}", "mot_de_passe": MOT_DE_PASSE},
            timeout=30,
        )
        r.raise_for_status()
        id_utilisateur = UUID(r.json()["utilisateur"]["id_utilisateur"])
        JETONS[id_utilisateur] = r.json()["jeton_acces"]
        return id_utilisateur


@pytest.fixture(scope="session")
def base(moteur, base_url) -> Base:
    return Base(moteur, base_url)


# ---------------------------------------------------------------------------------------------
# Jeu de données : un projet neuf par test
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProjetE2E:
    """Projet neuf et ses utilisateurs.

    - ``responsable`` : responsable et concepteur (comme après CU 1.1) ;
    - ``concepteur2`` : concepteur non responsable (U2 des cahiers du sprint 2) ;
    - ``relecteur`` : participant avec le seul rôle de relecteur ;
    - ``etranger`` : utilisateur existant qui ne participe pas au projet ;
    - ``inconnu`` : UUID absent de la table ``utilisateur``.
    """

    id: UUID
    responsable: UUID
    concepteur2: UUID
    relecteur: UUID
    etranger: UUID
    inconnu: UUID = field(default_factory=uuid4)


@pytest.fixture
def projet(base, api) -> ProjetE2E:  # api : le serveur doit répondre avant de préparer les données
    """Crée par SQL un projet vide (generic, séquence 0) et ses participants.

    Les comptes passent par la route d'inscription (CU 0.1). Le SQL direct remplace la route d'invitation, qui
    n'existe pas encore (CU 1.2).
    """
    responsable = base.creer_utilisateur("responsable")
    concepteur2 = base.creer_utilisateur("concepteur2")
    relecteur = base.creer_utilisateur("relecteur")
    etranger = base.creer_utilisateur("etranger")
    id_projet = uuid4()
    base.executer(
        "INSERT INTO projet (id_projet, nom, id_responsable) VALUES (:p, :nom, :r)",
        p=id_projet,
        nom=f"Projet e2e {id_projet.hex[:8]}",
        r=responsable,
    )
    for utilisateur, concepteur, relecteur_ in (
        (responsable, True, False),
        (concepteur2, True, False),
        (relecteur, False, True),
    ):
        base.executer(
            """INSERT INTO participation (id_utilisateur, id_projet, est_concepteur, est_relecteur)
               VALUES (:u, :p, :c, :r)""",
            u=utilisateur,
            p=id_projet,
            c=concepteur,
            r=relecteur_,
        )
    return ProjetE2E(id_projet, responsable, concepteur2, relecteur, etranger)


@pytest.fixture
def i():
    """Identifiants ChartDB propres au test : ``i("t_client")`` donne toujours la même valeur dans un test,
    et une valeur différente d'un test à l'autre. 25 caractères, comme ceux de ChartDB.

    Les identifiants ChartDB sont des clés primaires globales en base : sans ce suffixe, deux tests
    (ou deux exécutions) entreraient en collision (P3).
    """
    suffixe = uuid4().hex

    def fabrique(prefixe: str) -> str:
        if len(prefixe) > 16:
            raise ValueError(f"Préfixe d'identifiant trop long (16 caractères au plus) : {prefixe!r}")
        return f"{prefixe}_{suffixe}"[:25]

    return fabrique


# ---------------------------------------------------------------------------------------------
# Collecte : conventions et marqueurs
# ---------------------------------------------------------------------------------------------


@dataclass
class FicheTest:
    cu: str
    titre_cu: str
    numero: str  # "t01"… ou "extra"
    intitule: str
    statut: str = "Non exécuté"
    detail: str = ""


FICHES: dict[str, FicheTest] = {}


def _premiere_ligne(doc: str | None) -> str:
    return (doc or "").strip().splitlines()[0].strip() if (doc or "").strip() else ""


def pytest_collection_modifyitems(config, items):
    erreurs = []
    for item in items:
        if DOSSIER_E2E not in Path(str(item.path)).parents:
            continue
        item.add_marker(pytest.mark.e2e)
        marqueur = item.get_closest_marker("cu")
        nom = getattr(item, "originalname", item.name)
        correspondance = NOM_TEST.match(nom)
        intitule = _premiere_ligne(getattr(item.obj, "__doc__", None))
        if marqueur is None or not marqueur.args:
            erreurs.append(f"{item.nodeid} : marqueur @pytest.mark.cu(\"x.y\") manquant")
        if correspondance is None:
            erreurs.append(f"{item.nodeid} : le nom doit commencer par test_tNN_ ou test_extra_")
        if not intitule:
            erreurs.append(f"{item.nodeid} : docstring manquante (sa première ligne est l'intitulé du test)")
        if marqueur is None or correspondance is None or not intitule:
            continue
        cu = str(marqueur.args[0])
        numero = f"t{correspondance['num']}" if correspondance["num"] else "extra"
        titre_cu = _premiere_ligne(item.module.__doc__) or f"CU {cu}"
        if item.name != nom:  # test paramétré : on garde la variante dans l'intitulé
            intitule = f"{intitule} [{item.name[len(nom) + 1 : -1]}]"
        FICHES[item.nodeid] = FicheTest(cu, titre_cu, numero, intitule)
        item.user_properties.extend([("cu", cu), ("test_cahier", numero), ("intitule", intitule)])
    if erreurs:
        raise pytest.UsageError("Conventions des tests e2e non respectées :\n  " + "\n  ".join(erreurs))


# ---------------------------------------------------------------------------------------------
# Rapport de recette
# ---------------------------------------------------------------------------------------------


def _message_skip(report) -> str:
    longrepr = report.longrepr
    message = longrepr[2] if isinstance(longrepr, tuple) else str(longrepr)
    return message.removeprefix("Skipped: ").strip()


def _resume_echec(report) -> str:
    texte = getattr(report, "longreprtext", "") or str(report.longrepr)
    lignes = [l.strip() for l in texte.splitlines() if l.strip().startswith("E ")]
    resume = lignes[0][2:].strip() if lignes else texte.strip().splitlines()[-1] if texte.strip() else ""
    return resume[:200]


def pytest_runtest_logreport(report):
    fiche = FICHES.get(report.nodeid)
    if fiche is None:
        return
    if report.when == "setup":
        if report.failed:
            fiche.statut, fiche.detail = "KO", f"Erreur de préparation : {_resume_echec(report)}"
        elif report.skipped:
            message = _message_skip(report)
            fiche.statut = "Manuel" if message.startswith("Manuel") else "Reporté"
            fiche.detail = message
    elif report.when == "call":
        if hasattr(report, "wasxfail"):
            if report.skipped:
                motif = report.wasxfail.removeprefix("reason: ").strip()
                fiche.statut, fiche.detail = "xfail", motif
            else:  # xpass non strict : ne devrait pas arriver, les xfail sont stricts
                fiche.statut, fiche.detail = "KO", "XPASS : l'écart semble corrigé, retirer le xfail"
        elif report.passed:
            fiche.statut, fiche.detail = "OK", ""
        elif report.failed:
            if "XPASS(strict)" in str(report.longrepr):
                fiche.statut = "KO"
                fiche.detail = "XPASS(strict) : l'écart dossier/code semble corrigé, retirer le xfail"
            else:
                fiche.statut, fiche.detail = "KO", _resume_echec(report)
        elif report.skipped:
            message = _message_skip(report)
            fiche.statut = "Manuel" if message.startswith("Manuel") else "Reporté"
            fiche.detail = message
    elif report.when == "teardown" and report.failed and fiche.statut != "KO":
        fiche.statut, fiche.detail = "KO", f"Erreur au nettoyage : {_resume_echec(report)}"


def _cle_tri(fiche: FicheTest) -> tuple:
    return (fiche.numero == "extra", fiche.numero, fiche.intitule)


def _cellule(texte: str) -> str:
    return texte.replace("|", "\\|").replace("\n", " ")


def _rapport() -> str:
    par_cu: dict[str, list[FicheTest]] = {}
    for fiche in FICHES.values():
        par_cu.setdefault(fiche.cu, []).append(fiche)

    lignes = [
        "# Résultats de la recette automatisée (tests e2e de l'API)",
        "",
        f"Généré le {time.strftime('%d/%m/%Y à %H:%M')} par `pytest e2e`. Statuts : OK, KO, Reporté, Manuel "
        "(non automatisable, à jouer dans l'éditeur), xfail (écart dossier/code connu, compté KO).",
        "",
    ]
    total = {"OK": 0, "KO": 0, "Reporté": 0, "Manuel": 0, "xfail": 0}
    for cu in sorted(par_cu, key=lambda c: [int(x) for x in c.split(".") if x.isdigit()]):
        fiches = sorted(par_cu[cu], key=_cle_tri)
        lignes += [f"## {fiches[0].titre_cu}", "", "| N° | Intitulé | Statut |", "|---|---|---|"]
        for f in fiches:
            numero = "Test " + str(int(f.numero[1:])) if f.numero != "extra" else "Extra"
            statut = f"xfail : {f.detail}" if f.statut == "xfail" else f.statut
            detail = re.sub(r"^(Manuel|Reporté)\s*:\s*", "", f.detail)
            if detail and f.statut not in {"xfail", "OK"}:
                statut += f" ({detail})"
            lignes.append(f"| {numero} | {_cellule(f.intitule)} | {_cellule(statut)} |")
            total[f.statut] = total.get(f.statut, 0) + 1
        lignes.append("")

    nb_ko = total["KO"] + total["xfail"]
    nb_total = sum(total.values())
    lignes += [
        "## Bilan général",
        "",
        "| Total des tests | OK | KO | Reporté | Manuel |",
        "|---|---|---|---|---|",
        f"| {nb_total} | {total['OK']} | {nb_ko} | {total['Reporté']} | {total['Manuel']} |",
        "",
        f"Sur {nb_total} tests, {total['OK']} sont conformes à l'attendu, {nb_ko} en échec "
        f"(dont {total['xfail']} écart(s) dossier/code connu(s), marqué(s) xfail), {total['Reporté']} reporté(s) "
        f"et {total['Manuel']} à jouer manuellement.",
        "",
    ]
    if total.get("Non exécuté"):
        lignes.append(f"{total['Non exécuté']} tests n'ont pas été exécutés (sélection partielle ou arrêt).")
        lignes.append("")
    return "\n".join(lignes)


def pytest_sessionfinish(session, exitstatus):
    if not FICHES:
        return
    contenu = _rapport()
    FICHIER_RAPPORT.write_text(contenu, encoding="utf-8")
    resume_ci = os.environ.get("GITHUB_STEP_SUMMARY")
    if resume_ci:
        with Path(resume_ci).open("a", encoding="utf-8") as f:
            f.write(contenu + "\n")
