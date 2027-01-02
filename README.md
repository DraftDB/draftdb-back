# DraftDB — API (back-end)

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![SQLAlchemy 2](https://img.shields.io/badge/SQLAlchemy-2.1-D71F00?logo=sqlalchemy&logoColor=white)
![Pydantic 2](https://img.shields.io/badge/Pydantic-2-E92063?logo=pydantic&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![pytest](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)
![OpenAPI Swagger](https://img.shields.io/badge/API-OpenAPI%20%2F%20Swagger-85EA2D?logo=swagger&logoColor=black)
![SAÉ 5.A.01](https://img.shields.io/badge/SA%C3%89-5.A.01-8A2BE2)
[![Licence AGPL-3.0](https://img.shields.io/badge/licence-AGPL--3.0-blue)](LICENSE)

API de **DraftDB**, une application web de conception collaborative de schémas de bases de données :
plusieurs personnes dessinent le même schéma, le versionnent, le font approuver, puis en tirent les scripts SQL
de création et de migration pour **MySQL** et **PostgreSQL**.

Projet de SAÉ 5.A.01 (BUT 3 Informatique, IUT de Montreuil), pour le client Thomas LOUVET.

Ce dépôt contient le **back-end** : une API REST en Python (FastAPI) et le schéma de la base PostgreSQL.
L'éditeur de schémas est **ChartDB** (projet open source, voir [Licence](#licence)), adapté par l'équipe dans un
**dépôt séparé** : le front a besoin de cette API pour enregistrer quoi que ce soit.

| Document | Contenu |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Organisation du code, règles entre les couches, transactions, base de données, tests, décisions |
| [`docs/CONTRAT_API.md`](docs/CONTRAT_API.md) | Contrat détaillé de chaque route : entrées, sorties, erreurs, exemples réels |
| [`docs/API.md`](docs/API.md) | Vue d'ensemble : routes, droits, correspondance avec les exigences du client, ce qui reste à faire |
| [`docs/RECETTE.md`](docs/RECETTE.md) | Recette : cahiers de chaque cas d'utilisation et tests automatisés qui les rejouent |
| [`CLAUDE.md`](CLAUDE.md) | Consignes de travail pour Claude Code (règles, conventions, commandes) |
| [`db/01_schema.sql`](db/01_schema.sql) | Schéma de la base : **source de vérité** |
| [`.env.example`](.env.example) | Variables de configuration |
| [`docs/`](docs/) | Cahier des charges, étude de faisabilité, dossier de conception (chapitres 1 à 3 en V1.1, complet en V1.3 ; la version à jour, V1.8, est hors du dépôt), présentation de soutenance (PDF) |
| [`docs/MODIFICATIONS_DOSSIER_V1.3.md`](docs/MODIFICATIONS_DOSSIER_V1.3.md) | Historique : modifications apportées par la V1.3 du dossier de conception |
| [`.github/workflows/`](.github/workflows/) | Intégration continue (tests) et création des releases |

---

## Où en est le projet

Au 02/01/2027, **19 cas d'utilisation sur 27** sont réalisés sur `develop`. Le tableau donne ceux qui passent par le serveur ;
la comparaison de deux versions (CU 3.3) est calculée dans l'éditeur, à partir des routes du CU 3.2.

| Cas d'utilisation | Route | Droits |
|---|---|---|
| Santé de l'API | `GET /api/health` | public |
| CU 0.1 Créer un compte | `POST /api/auth/inscription` | public |
| CU 0.2 S'authentifier, lister mes projets | `POST /api/auth/connexion`, `…/rafraichir`, `…/deconnexion`, `GET /api/projets` | public ; liste : utilisateur identifié |
| CU 0.3 Modifier son mot de passe | `PUT /api/auth/mot-de-passe` | utilisateur identifié |
| CU 1.1 Créer un projet | `POST /api/projets` | utilisateur identifié |
| CU 1.2 Inviter un participant, lister les participants | `POST` et `GET /api/projets/{id_projet}/participants` | responsable ; liste : participant |
| CU 1.3 Modifier les rôles d'un participant | `PATCH /api/projets/{id_projet}/participants/{id_utilisateur}` | responsable du projet |
| CU 1.3 Transmettre le rôle de responsable | `PUT /api/projets/{id_projet}/responsable` | responsable du projet |
| CU 1.4 Retirer un participant | `DELETE /api/projets/{id_projet}/participants/{id_utilisateur}` | responsable du projet |
| CU 2.6 Demander la main, annuler sa demande | `POST /api/projets/{id_projet}/main/demandes`, `DELETE …/main/demandes/moi` | concepteur du projet |
| CU 2.6 Accepter ou refuser une demande | `POST /api/projets/{id_projet}/main/demandes/{id_prise}/acceptation` ou `/refus` | responsable du projet |
| CU 2.7 Rendre la main (ou la retirer) | `DELETE /api/projets/{id_projet}/main` | celui qui a la main, ou le responsable |
| CU 1.2 Canal temps réel de la séance | WebSocket `/api/projets/{id_projet}/temps-reel` | participant du projet |
| CU 1.2 Position, largeur et couleur des tables | `PATCH /api/projets/{id_projet}/disposition` | concepteur du projet |
| CU 1.6 Ouvrir un projet | `GET /api/projets/{id_projet}` | participant du projet |
| CU 1.5 Importer le dump d'une base existante | `POST /api/projets/{id_projet}/import` | responsable du projet |
| CU 2.1 Ajouter une table | `POST /api/projets/{id_projet}/tables` | concepteur du projet |
| CU 2.2 Modifier une table et ses colonnes | `PATCH /api/projets/{id_projet}/tables/{id_table}` | concepteur du projet |
| CU 2.3 Supprimer une table | `DELETE /api/projets/{id_projet}/tables/{id_table}` | concepteur du projet |
| CU 2.4 Relier deux tables par une clé étrangère (création) | `POST /api/projets/{id_projet}/relations` | concepteur du projet |
| Suite du CU 2.4 : modifier une relation (nom, cardinalités) | `PUT /api/projets/{id_projet}/relations/{id_relation}` | concepteur du projet |
| Suite du CU 2.4 : supprimer une relation | `DELETE /api/projets/{id_projet}/relations/{id_relation}` | concepteur du projet |
| CU 2.5 Vérifier la cohérence du schéma | `GET /api/projets/{id_projet}/coherence` | participant du projet |
| CU 3.1 Créer une version nommée | `POST /api/projets/{id_projet}/versions` | responsable du projet |
| CU 3.2 Lister les versions, consulter une version antérieure | `GET /api/projets/{id_projet}/versions` et `…/versions/{id_version}` | participant du projet |

**Prévus au sprint 4**, pas encore dans `develop` : les discussions (CU 2.8 à 2.11), la soumission et l'approbation d'une version
(CU 3.4 et 3.5), le script de migration et l'export SQL par le serveur (CU 3.6 et 3.7).

Le détail des routes est dans [`docs/CONTRAT_API.md`](docs/CONTRAT_API.md), la liste de ce qui reste à faire et les
écarts connus avec le dossier dans [`docs/API.md`](docs/API.md).

---

## Versions utilisées

Ce sont celles avec lesquelles le projet est développé et testé. D'autres versions récentes fonctionneront
sans doute, mais elles n'ont pas été vérifiées.

| Outil | Version | Où elle intervient |
|---|---|---|
| Docker Desktop (Windows, macOS) ou Docker Engine (Linux) | version récente, avec `docker compose` (v2) | PostgreSQL (rien d'autre à installer pour la base) |
| WSL 2 (Windows seulement) | avec une distribution Ubuntu | Moteur de Docker Desktop |
| Python | **3.13** ou plus récent (testé en 3.13 et 3.14 ; la CI utilise 3.14) | API |
| PostgreSQL | **16** | Base de données (image `postgres:16`) |
| FastAPI / Uvicorn | >=0.168.4 / >=0.55.0 | API et serveur |
| SQLAlchemy / psycopg / asyncpg | >=2.1.9 / >=3.3.9 / >=0.32.0 | Accès à la base (modèles ORM) ; asyncpg est le pilote de l'accès asynchrone ; psycopg ne sert plus que pour `tests/test_modeles.py` et les tests e2e |
| Pydantic / pydantic-settings | >=2.14.4 / >=2.16.4 | Validation et configuration |
| pytest / httpx2 | >=9.2.0 / >=2.17.1 | Tests |
| pytest-asyncio | >=1.5.0 | Tests asynchrones (`async def`) |
| pytest-cov | >=7.1.0 | Couverture des tests |
| Git | récent | Clonage |
| uv | >=0.13.7 | Gestionnaire de paquet et configuration des dépendances de dev |
| ruff | >=0.17.6 | Qualité de code et formatage |
| ty | >=1.1.0 | Qualité de code |
| pylint | >=4.1.5 | Qualité de code |
| mypy | >=2.4.1 | Qualité de code |
| task | >=3.55.0 | Exécution de script YAML (lancer tous les outils de qualité de code en même temps) |
| bandit | >=1.9.4 | Qualité de code |

Le détail des dépendances est dans `pyproject.toml`.

---

## Windows : installer les outils (une seule fois)

La base PostgreSQL tourne dans un conteneur **Linux**. Sous Windows, il faut donc **Docker Desktop**, qui s'appuie
sur **WSL 2**. Sans eux, la commande `docker compose` n'existe pas ou ne trouve pas de moteur. L'API demande
**Python 3.13 ou plus récent**.

1. **Vérifier la virtualisation** : Gestionnaire des tâches, onglet *Performances*, *UC* : « Virtualisation » doit
   indiquer « Activé ». Sinon, l'activer dans le BIOS (*Intel VT-x*, *SVM* ou *Virtualization Technology*).
2. **Installer WSL 2** : dans un PowerShell **en administrateur**, `wsl --install`, puis redémarrer. Au redémarrage,
   Ubuntu demande un nom d'utilisateur et un mot de passe Linux (sans rapport avec Windows). Vérifier avec `wsl -l -v` :
   la colonne `VERSION` doit afficher `2` (sinon `wsl --update`).
3. **Installer Docker Desktop** (https://www.docker.com/products/docker-desktop/) en laissant cochée l'option
   *Use WSL 2 instead of Hyper-V*, puis le **lancer** et attendre « Engine running ». Il doit rester ouvert tant qu'on
   utilise le projet.
4. **Installer Python 3.13 ou plus récent** (https://www.python.org/downloads/). Avec l'installateur classique, cocher
   **« Add python.exe to PATH »** sur le premier écran : sans cette case, la commande `python` n'est pas trouvée.
   Si `python` ouvre le **Microsoft Store** au lieu de répondre, désactiver les raccourcis de Windows : *Paramètres*,
   *Applications*, *Paramètres avancés des applications*, *Alias d'exécution d'application*, puis désactiver
   `python.exe` et `python3.exe`.
5. **Installer Git pour Windows** (https://git-scm.com/download/win).
6. **Installer uv**. Exécutez cette commande dans PowerShell pour installer uv : `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`. Vous devrez ensuite redémarrer votre PowerShell une fois.

Vérifier dans un **nouveau** PowerShell :

```powershell
python --version             # doit afficher 3.13 ou plus
git --version
uv --version
docker --version
docker compose version
docker run --rm hello-world
```

La dernière commande doit afficher « Hello from Docker! ».

## Linux et macOS : installer les outils (une seule fois)

- **Docker** :
  - macOS : Docker Desktop (https://www.docker.com/products/docker-desktop/) ;
  - Linux : Docker Engine et le plugin `docker compose` (https://docs.docker.com/engine/install/). Pour lancer `docker`
    sans `sudo`, ajouter son utilisateur au groupe `docker` (`sudo usermod -aG docker $USER`), puis se déconnecter et
    se reconnecter.
- **Python 3.13 ou plus récent** : vérifier avec `python3 --version`.
  - Ubuntu : **Ubuntu 24.04 fournit Python 3.12, trop ancien**. Le plus simple est de laisser `uv` installer la bonne
    version : `uv python install 3.13`.
  - macOS : l'installateur de https://www.python.org/downloads/ ou `brew install python@3.13`.
- **Git** : `sudo apt install git` (Ubuntu) ; sur macOS, il est proposé au premier appel de `git`.
- **uv** : `curl -LsSf https://astral.sh/uv/install.sh | sh` ou avec wget si vous n'avez pas curl `wget -qO- https://astral.sh/uv/install.sh | sh` à exécuter dans le terminal.

`uv` crée et gère lui-même l'environnement virtuel (`.venv`) : inutile de le créer ou de l'activer à la main. Toutes
les commandes passent par `uv run`.

---

## Démarrage rapide

Docker Desktop doit être **lancé** (Windows, macOS) avant `docker compose`.

**Windows (PowerShell)** :

```powershell
git clone https://github.com/DraftDB/draftdb-back.git
cd draftdb-back

Copy-Item .env.example .env          # configuration (les valeurs par défaut conviennent au développement)
docker compose up -d                 # PostgreSQL 16 : crée la base, joue db/01_schema.sql puis db/02_seed.sql

uv sync --all-groups                 # crée .venv et installe les dépendances, outils de développement compris

uv run fastapi dev
```

**Linux et macOS** :

```bash
git clone https://github.com/DraftDB/draftdb-back.git
cd draftdb-back

cp .env.example .env
docker compose up -d

uv sync --all-groups                 # crée .venv et installe les dépendances, outils de développement compris

uv run fastapi dev
```

Au **tout premier** `docker compose up -d`, PostgreSQL met quelques secondes à créer la base et à jouer les scripts de
`db/`. Pendant ce temps, `/api/health` répond `503` avec `{"detail": "database indisponible"}` : attendre puis recharger. La base
est prête quand `docker compose logs db` affiche « database system is ready to accept connections » après la ligne
« PostgreSQL init process complete ».

Dans un nouveau terminal, rien à activer : `uv run` utilise toujours l'environnement du projet.

| Adresse | Rôle |
|---|---|
| http://127.0.0.1:8000/api/docs | Documentation interactive (Swagger), pour essayer les routes |
| http://127.0.0.1:8000/api/redoc | Documentation en lecture (ReDoc) |
| http://127.0.0.1:8000/api/health | État de l'API et de la base : `{"status": "ok", "database": "ok"}` |

Vérifier que la base tourne : `docker compose ps` (le service `db` doit être « running »).

### Essayer l'API dans Swagger

Les routes qui ne sont pas publiques demandent un **JWT d'accès**, valable 5 minutes. Avec les données de test (voir plus
bas) :

1. Ouvrir http://127.0.0.1:8000/api/docs, appeler `POST /api/auth/connexion` avec un compte de test, copier `jeton_acces`,
   puis le coller dans **Authorize** (en haut de la page). Dérouler ensuite `POST /api/projets/{id_projet}/tables`, puis **Try it out**.
2. Renseigner `id_projet` = `00000000-0000-0000-0000-0000000000a1`.
3. Coller un corps, par exemple :

```json
{
  "id": "tbl_client_001",
  "name": "client",
  "fields": [
    {"id": "col_client_id", "name": "id", "type": {"id": "integer"}, "primaryKey": true, "nullable": false}
  ]
}
```

4. **Execute** : réponse **201** avec la table, son numéro de séquence et ses avertissements éventuels (clé primaire
   absente, mot réservé, nom à protéger par des guillemets).

> Les identifiants ChartDB (`id` de la table, des colonnes, des index) sont uniques dans toute la base. Renvoyer une table
> **supprimée** du même projet, avec les mêmes `id`, la **restaure** (`"restauree": true`). Sinon, pour rejouer l'exemple,
> changer les `id` : un identifiant déjà utilisé donne un **422** « Identifiant ChartDB déjà utilisé ».
>
> Les noms et les types sont contrôlés : guillemet, espace en bordure ou deux tables `Client` et `client` donnent un
> **422** ; le type d'une colonne doit être un type ChartDB admis pour le dialecte du projet (`int`, `varchar`, `uuid`…
> pour un projet `generic`).

Chaque route, avec ses réponses d'erreur, est décrite dans [`docs/CONTRAT_API.md`](docs/CONTRAT_API.md).

### Avec le front (ChartDB adapté)

Le front est dans un **dépôt séparé** de l'organisation [DraftDB](https://github.com/DraftDB) ; son installation est
décrite dans son propre README. Ce serveur doit tourner en même temps, sur http://127.0.0.1:8000, avec ses routes sous
`/api`.

Le canal temps réel (modifications en direct) est un **WebSocket** : un proxy placé devant le serveur (celui de développement du front compris) doit
laisser passer l'`Upgrade`. Les séances sont en mémoire : lancer **une seule instance** (pas de `--workers`).

L'API ne configure pas de **CORS** : le front et l'API doivent avoir la même adresse. En développement, le proxy de Vite s'en
charge ; en déploiement, le nginx du front transmet `/api/` au serveur (variable `BACK_URL` de son image).

### Démonstration complète avec Docker

`docker-compose.demo.yml` lance la base, l'API et le front derrière nginx, sans rien installer d'autre que Docker. Le dépôt
du front doit être à côté de celui-ci (sinon, `FRONT_DIR`). Les secrets et les options sont décrits en tête du fichier.

```bash
export JWT_SECRET="$(openssl rand -base64 48)" POSTGRES_PASSWORD="$(openssl rand -hex 16)"
docker compose -f docker-compose.demo.yml up -d --build --wait
```

Puis http://localhost:8080. Les comptes de test y sont chargés : ne pas l'exposer sur Internet. Swagger ne s'affiche pas à
travers nginx (sa politique de sécurité bloque les scripts externes) : l'ouvrir sur le serveur de développement, port 8000.

### Image publiée

Quand tous les tests passent, la CI publie l'image de l'API sur `ghcr.io/draftdb/draftdb-back`. Une PR ne publie rien.

| Événement | Tags de l'image |
|---|---|
| Push ou merge sur `develop` (préproduction) | `develop`, `sha-<commit>` |
| Push ou merge sur `main` | `main`, `latest`, `sha-<commit>` |
| Tag `v1.2.3` (production : viser `1.2.3`, qui ne change pas) | `1.2.3`, `1.2`, `latest`, `sha-<commit>` |

L'image ne contient ni secret ni base : les variables de la section [Configuration](#configuration) se donnent au démarrage, et
le schéma vient de `db/01_schema.sql`. Aucun déploiement n'est encore automatique.

---

## Configuration

Elle se lit dans le fichier `.env` (modèle : [`.env.example`](.env.example)) ou dans l'environnement. `.env` n'est
jamais versionné. Les variables `POSTGRES_*` servent **à la fois** au conteneur de la base et à l'API.

| Variable | Rôle | Défaut |
|---|---|---|
| `POSTGRES_USER` | Utilisateur de la base | — (obligatoire) |
| `POSTGRES_PASSWORD` | Mot de passe de la base | — (obligatoire) |
| `POSTGRES_DB` | Nom de la base | — (obligatoire) |
| `JWT_SECRET` | Signature des JWT d'accès, 32 caractères au moins, propre à chaque déploiement | — (obligatoire) |
| `COOKIE_SECURE` | Cookie du refresh token réservé au HTTPS ; `false` en développement (HTTP) | `true` |
| `BLOCAGE_SEUIL`, `BLOCAGE_MINUTES` | Échecs de connexion avant blocage, et durée du blocage | `5`, `5` |
| `POSTGRES_HOST` | Où l'API joint la base | `localhost` |
| `POSTGRES_PORT` | Port de la base vu depuis la machine | `5433` (port publié par `docker-compose.yml`) |
| `DB_POOL_SIZE` | Connexions gardées ouvertes par le pool asynchrone | `5` |
| `DB_MAX_OVERFLOW` | Connexions supplémentaires tolérées en pointe | `10` |
| `IMPORT_TAILLE_MAX_OCTETS` | Taille maximale déclarée d'un dump importé | `52428800` (50 Mo, valeur provisoire) |

---

## Données de test

`docker compose up -d` joue `db/02_seed.sql` à la **création du volume**. Il contient, pour le **développement
uniquement** (ne jamais l'utiliser en production) :

| Login | Mot de passe | Rôle dans le projet de test `00000000-0000-0000-0000-0000000000a1` |
|---|---|---|
| `responsable` | `responsable-dev` | Responsable et concepteur |
| `relecteur` | `relecteur-dev-1` | Relecteur seulement (ne peut pas modifier le schéma) |
| `etranger` | `etranger-dev-12` | Ne participe pas |

Base créée avant l'arrivée des comptes : ses empreintes factices ne permettent pas de se connecter. Rejouer le seed
(ci-dessous) ou créer un compte.

Projet de test : `00000000-0000-0000-0000-0000000000a1`.

Pour **rejouer** le schéma et les données de test : `docker compose down -v` puis `docker compose up -d`. Attention,
cela **efface la base locale**.

---

## Tests

```powershell
uv run pytest --cov
```

- Les tests marqués `integration` ont besoin de la base démarrée (`docker compose up -d`) et d'un `.env`. Sinon, ils
  sont **sautés** (`skipped`), pas en échec.
- Chaque test d'intégration s'exécute dans une **transaction annulée** à la fin : aucune donnée ne reste en base.
- Les tests unitaires (validation des objets ChartDB, traduction en lignes de tables) tournent **sans base**.
- Un test précis : `uv run pytest tests/test_table_ajout.py -v --cov`.
- Au 02/01/2027 : 908 tests ici, et 228 tests de bout en bout (224 passent, 4 sont à jouer dans l'éditeur).

La stratégie de test est détaillée dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#tests).

### Tests de bout en bout (e2e)

Ils testent l'API **de l'extérieur** : un vrai serveur, appelé en HTTP, sur une base PostgreSQL jetable. Leurs attendus
viennent des **dossiers de CU et des cahiers de recette**, et chaque test porte le numéro du test du cahier.

```powershell
uv run task e2e:up      # base neuve sur le port 5434 (docker-compose.e2e.yml) ; la base de développement n'est pas touchée
uv run task e2e:api     # lance uv run pytest e2e : démarre le serveur sur le port 8001, écrit e2e/resultats_recette.md
uv run task e2e:down    # supprime la pile e2e et ses données
```

`task` est installé dans le venv par `uv sync --all-groups` : il faut donc le lancer avec `uv run`. Sans `uv` ni `task`
(venv activé avec `.venv\Scripts\Activate.ps1`), les commandes équivalentes sont :

```powershell
docker compose -f docker-compose.e2e.yml up -d --wait --force-recreate --renew-anon-volumes   # e2e:up
python -m pytest e2e -v -rs --junitxml=e2e/junit.xml                                           # e2e:api
docker compose -f docker-compose.e2e.yml down -v                                               # e2e:down
```

- Un seul CU : `python -m pytest e2e/test_cu_2_1_ajouter_table.py` (ou `uv run pytest ...`) ; un seul test : ajouter `-k t01`.
- `uv run pytest` (sans argument) ne lance **pas** les tests e2e.
- Variables : `E2E_BASE_URL` (viser un serveur déjà démarré), `E2E_PORT` (8001), `E2E_PG_HOST`, `E2E_PG_PORT` (5434),
  `E2E_PG_USER`, `E2E_PG_PASSWORD`, `E2E_PG_DB`, et `E2E_REQUIRED=1` pour qu'un serveur ou une base injoignable fasse
  **échouer** la session au lieu de la sauter (utilisé par la CI).
- Statuts du rapport : OK, KO, Reporté, Manuel (à jouer dans l'éditeur), xfail (écart connu entre le dossier et le code,
  compté KO dans le bilan).
- Le journal du serveur démarré par les tests est dans `e2e/serveur.log`.
- Conventions pour écrire un test : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#tests-de-bout-en-bout-e2e).

---

## Qualité du code
### Usage
```bash
uv run task check
```
Cette commande permet de lancer l'**entièreté** des outils d'évaluation de la qualité de code et de formatage. Vous pouvez également les lancer séparemment :
- Formatage : `uv run ruff format`
- Ruff : `uv run ruff check --fix` (`--fix` permet d'appliquer les fix safe)
- Pylint : `uv run pylint app/`
- MyPy : `uv run mypy app/`
- Bandit : `uv run bandit -r app/`
- Ty : `uv run ty check`

À noter que dans le Taskfile, les outils s'exécutent dans l'ordre listé ci-dessus.
L'échec de validation de n'importe quel outil stop le Taskfile, vous invitant à régler les problèmes au fur et à mesure.
Les outils se basant sur des règles, il est possible que ces dernières soient parfois impertinente auquel cas il est possible de les désactiver.
Si une règles vous pose un doute, contactez Lino (Zar0102).
Pour la procédure de désactivation, il s'agit de mettre un commentaire dans le code sur la ligne qui pose problème.
Je vous renvoie à la documentation de chaque outil pour la marche à suivre précise.
Notez que chaques règles y est expliqué clairement avec des exemples donc en première instance, n'hésitez pas.

Par ailleurs, la pipeline CI demande à ce que chaques outils valident le code.
### Des conseils
Si vous exécutez les outils un à un, nous vous conseillons de rendre le code conforme à Ruff en premier lieu.
Il s'agit d'un agrégateur de règles, par conséquent il en valide beaucoup plus que les autres outils.
Vous aurez donc plus de chance de valider les règles d'autres outils ainsi.
N'oubliez pas le formatage avant un push.

## Intégration continue et releases

Deux workflows GitHub Actions sont dans [`.github/workflows/`](.github/workflows/) :

| Workflow | Quand | Ce qu'il fait |
|---|---|---|
| `ci.yml` | À chaque push et pull request sur `develop` et `main` | Démarre un PostgreSQL 16, joue `db/01_schema.sql` et `db/02_seed.sql`, puis lance toute la suite `pytest` (tests d'intégration compris) avec Python 3.14. Lance également les tests de qualité du code, et les tests e2e (job `e2e-api`, avec `E2E_REQUIRED=1`), dont le rapport de recette est publié en artefact (`recette-e2e-api`). |
| `release.yml` | À chaque tag `v*` poussé | Crée la release GitHub avec des notes générées à partir des PR, sauf si elle existe déjà |

Le résultat s'affiche dans l'onglet **Actions** du dépôt et en bas de chaque pull request. Dans le journal du job
`tests`, aucun test ne doit être « skipped » pour « Base PostgreSQL indisponible ».

Publier une version (après le merge de `develop` dans `main`) :

```powershell
git checkout main
git pull
git tag -a v1.2.0 -m "v1.2.0 : V1"
git push origin v1.2.0
```

Puis, dans l'onglet **Releases**, ouvrir la version et la modifier pour compléter les notes si besoin.

---

## Commandes utiles

| Besoin | Commande |
|---|---|
| Voir les logs de la base | `docker compose logs -f db` |
| Arrêter la base | `docker compose down` |
| Repartir d'une base vide (rejoue le schéma et le seed) | `docker compose down -v` puis `docker compose up -d` |
| Ouvrir un terminal SQL | `docker compose exec db psql -U draftdb -d draftdb` |
| Migrer une base existante sans la perdre | écrire un `ALTER TABLE` (voir les notes de la PR qui change le schéma) |

> Le dossier `db/` n'est rejoué **qu'à la création du volume**. Après une modification du schéma, `docker compose up`
> ne suffit pas.

---

## Organisation du dépôt

```text
app/
  main.py          création de l'application, toutes les routes sous /api
  config.py        configuration lue dans .env
  database.py      connexion PostgreSQL asynchrone (asyncpg), une session par requête, validée à la fin de la route ; engine créé au démarrage (dépendance de portée « lifespan »)
  security.py      identification de l'utilisateur (JWT d'accès)
  jetons.py        JWT et refresh tokens
  mots_de_passe.py empreintes Argon2
  diffusion.py     envoi des modifications aux participants connectés
  routers/         une route par sujet : auth, coherence, disposition, health, imports, ouverture, participants, prise_de_main, projets, relations, tables, temps_reel, versions
  services/        logique métier (aucune requête SQL) : acces, auth, coherence, disposition, ecritures, gardien_main, importer, lecture, modification_table, participants, prise_de_main, projets, relations, tables, temps_reel, versions
  repositories/    persistance : les requêtes SQL, un dépôt par domaine (projets, schéma, colonnes, relations, historique, versions…)
  schemas/         objets Pydantic : format ChartDB, requêtes et réponses
  modeles/         modèles ORM des 19 tables, qui décrivent db/01_schema.sql sans le créer
db/
  01_schema.sql    schéma de la base (19 tables), source de vérité
  02_seed.sql      données de test, développement uniquement
tests/             tests unitaires (sans base) et d'intégration (avec base)
e2e/               tests de bout en bout (vrai serveur, base jetable), reliés aux cahiers de recette
docs/              documentation du projet (Markdown) et documents de référence (PDF)
docker-compose.e2e.yml   base PostgreSQL jetable des tests e2e (port 5434)
docker-compose.demo.yml  démonstration complète : base, API et front
Dockerfile               image de l'API
```

Les règles entre les couches sont dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Dépannage

**`python` n'est pas reconnu, ou ouvre le Microsoft Store** : Python n'est pas installé ou pas dans le `PATH`.
Réinstaller en cochant « Add python.exe to PATH », et désactiver les alias `python.exe` et `python3.exe` (voir
l'installation sous Windows). Sous Linux et macOS, utiliser `python3`.

**`uv sync` échoue, ou l'API ne démarre pas avec une erreur de syntaxe ou d'import** : vérifier la version de Python
utilisée par le projet avec `uv run python --version` (3.13 au minimum). Si elle est trop ancienne, supprimer le
dossier `.venv`, puis relancer `uv sync --all-groups` (au besoin après `uv python install 3.13`).

**`ModuleNotFoundError: No module named 'fastapi'`** (ou un autre module) : la commande a été lancée sans `uv run`, ou
les dépendances ne sont pas installées. Relancer `uv sync --all-groups`, puis passer par `uv run`.

**`/api/health` répond `503`** : la base n'est pas joignable. Au premier démarrage, attendre quelques secondes
(voir le démarrage rapide) ; sinon vérifier `docker compose ps` et le fichier `.env`.

**`500 Internal Server Error`, avec une `ValidationError` sur `postgres_user` (ou `postgres_password`, `postgres_db`)
dans le terminal de l'API** : l'API démarre, mais la configuration n'est lue qu'au premier appel qui touche la base ;
le fichier `.env` est absent. Lancer `Copy-Item .env.example .env` (ou `cp .env.example .env`) **à la racine du dépôt**, et lancer
l'API depuis ce dossier.

**Le port 8000 est déjà utilisé** : lancer l'API sur un autre port,
`uv run fastapi dev --port 8001`, et utiliser http://127.0.0.1:8001/api/docs.

**`401` « jeton d'accès absent, invalide ou expiré »** : se reconnecter (le JWT vaut 5 minutes) et l'envoyer dans l'en-tête
`Authorization: Bearer <jeton>`.

**`401` « Login ou mot de passe incorrect » avec un compte de test** : la base ne contient pas les données de test, ou date
d'avant les comptes. Le seed ne se joue qu'à la création du
volume : `docker compose down -v` puis `docker compose up -d`.

**`405 Method Not Allowed` sur `/api/docs`** : `/api/docs` est la page Swagger et n'accepte que des `GET`. Les routes de
l'API sont sous `/api/projets/...`.

**Les tests d'intégration sont « skipped »** : la base n'est pas joignable. Vérifier `docker compose ps`, le fichier
`.env` (`POSTGRES_HOST`, `POSTGRES_PORT`) et que Docker Desktop est lancé.

**Après un `git pull`, les imports ou les tests échouent sur la base** : le schéma a peut-être changé. Voir « Repartir
d'une base vide » plus haut.

**« Une stratégie de contrôle d'application a bloqué ce fichier »** : Windows peut bloquer les exécutables de
`.venv\Scripts\` (`uvicorn.exe`, `pytest.exe`…). Passer par uv et Python : `uv run python -m uvicorn app.main:app`,
`uv run python -m pytest`.

**PowerShell refuse de lancer le script d'installation de uv** :

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**`docker` n'est pas reconnu, ou « Cannot connect to the Docker daemon »** : Docker Desktop n'est pas installé, pas
lancé, ou le terminal a été ouvert avant l'installation (en ouvrir un nouveau). « WSL 2 installation is incomplete » :
`wsl --update` dans un PowerShell administrateur, puis relancer Docker Desktop.

**Le port 5433 est déjà utilisé** : dans `docker-compose.yml`, remplacer `"5433:5432"` par un autre port (par exemple
`"5434:5432"`) et mettre le même dans `POSTGRES_PORT` du `.env`.

---

## Contribuer

- Branches : `main` (versions taguées), `develop` (intégration), `feature/DRAFTDB-<n>-<sujet>`.
- Messages de commit : ils commencent par la clé Jira, par exemple `DRAFTDB-43 ajoute la route de suppression d'une table`.
- Toute modification passe par une **pull request vers `develop`**, relue par un autre membre de l'équipe back
  (GitHub exige des approbations avant le merge).
- Avant une PR : `uv run pytest` et `uv run task check`, et mettre à jour la documentation (`docs/CONTRAT_API.md`, `docs/API.md`) si une
  route change.
- Sur la PR, le job `tests` de l'intégration continue doit être **vert** avant le merge.
- Chaque PR doit obligatoirement valider les tests de qualité de code.

Les conventions de code sont dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#conventions-de-code).

---

## Licence

Ce projet est publié sous la licence **GNU Affero General Public License version 3 (AGPL-3.0)**. Le texte complet est
dans [`LICENSE`](LICENSE).

**Pourquoi l'AGPL-3.0.** DraftDB est construit à partir de **ChartDB** (https://github.com/chartdb/chartdb), un éditeur
de diagrammes de bases de données open source publié sous AGPL-3.0, dont l'équipe a étudié la version 1.20.1 et qu'elle
a **adapté** : la partie visible (l'éditeur) est une version modifiée de ChartDB. L'AGPL-3.0 impose que toute version
modifiée, y compris celle qu'on met à disposition à travers un réseau (un site web), soit publiée avec son code
source sous la même licence. Ce dépôt (le serveur) ne reprend pas de code de ChartDB : il reprend son **format de
données** (tables, champs, index, relations). Il est publié sous la même licence pour que l'ensemble de DraftDB
(front et back) ait **une seule licence cohérente**, et parce que l'AGPL est faite pour les applications servies
sur un réseau.

Vous pouvez donc utiliser, étudier, modifier et redistribuer ce code, **y compris commercialement**, à condition de :

- **conserver la licence AGPL-3.0** et les mentions de droits d'auteur sur toute copie ou version modifiée ;
- **publier le code source de vos modifications** sous la même licence ;
- **proposer le code source à ses utilisateurs** si vous faites tourner une version modifiée en ligne (article 13).

**Ce que la licence ne couvre pas :**
- les dépendances listées dans `pyproject.toml` (versions figées dans `uv.lock`), qui gardent chacune leur propre licence ;
- les documents du dossier `docs/` rédigés pour la SAÉ (cahier des charges, étude de faisabilité, dossier de conception) :
  ils sont fournis pour information.

Le projet est un travail pédagogique, fourni « en l'état », sans garantie d'aucune sorte.

Copyright (c) 2026 Fabio GUERREIRO MARQUES, Edin DUPUIS, Nicolas QUEMENER, Lino COUTURIER et Yohann LE COGUIC,
BUT Informatique, IUT de Montreuil.

---

## Crédits

- **ChartDB** (https://github.com/chartdb/chartdb, AGPL-3.0) : l'éditeur de schémas dont DraftDB est dérivé.
- Client : Thomas LOUVET.
- Équipe : Fabio GUERREIRO MARQUES, Edin DUPUIS, Nicolas QUEMENER, Lino COUTURIER, Yohann LE COGUIC (BUT 3
  Informatique, IUT de Montreuil, Université Paris 8).
