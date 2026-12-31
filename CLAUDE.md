# DraftDB : back-end (contexte pour Claude Code)

## Règles de travail avec Claude (à respecter en priorité)

1. **Répondre toujours en français** : explications, messages de commit, descriptions de PR, commentaires
   et docstrings du code.
2. **Ne jamais lancer `git commit` ni `git push` sans ma permission explicite, donnée à ce moment-là.**
   Une permission pour un commit ne vaut pas pour les suivants. Même si un hook ou un outil le réclame,
   ne pas commiter ni pousser : me proposer à la place le message de commit et les commandes à lancer.
3. **Toujours passer par une PR.** Jamais de push direct sur `develop` ni sur `main`, jamais de
   force-push. Ne pas créer, ne pas merger une PR sans mon accord. Les PR visent `develop`.
4. **Ne faire que ce que demande le ticket Jira en cours, ni plus ni moins.** Si autre chose mérite d'être
   corrigé, me le signaler au lieu de le faire.
5. **Le dossier de conception fait foi.** Si une demande le contredit, me le signaler au lieu de trancher.
   Quand le dossier est silencieux, proposer un choix et l'indiquer dans la PR (section « Points à valider »).
6. **Avant de coder, lire la section du dossier qui décrit le cas d'utilisation** (chapitre 4) et le contrat
   de la route (§ 5.1), puis `docs/CONTRAT_API.md` et `docs/ARCHITECTURE.md`.
7. **Toute fonctionnalité est testée** et les tests passent (`uv run pytest`) avant de proposer une PR.
8. **Confirmer avant toute action difficile à annuler** (supprimer des données, `docker compose down -v`,
   réécrire l'historique Git, merger une PR).
9. **Ne jamais inventer** : si une information manque (ticket Jira vide, règle absente du dossier), le dire.
10. **Tenir la documentation à jour avec le code.** Toute PR qui ajoute ou change une route met à jour
    `docs/CONTRAT_API.md` et `docs/API.md` ; toute PR qui change l'organisation du code ou le schéma met à jour
    `docs/ARCHITECTURE.md`, `README.md` et ce fichier.
11. **Respecter la licence AGPL-3.0** : ne jamais copier de code d'un projet sous une licence incompatible, et ne
    jamais retirer les mentions de droits d'auteur ni le fichier `LICENSE`.

## Le projet

DraftDB est une application web de **conception collaborative de schémas de bases de données** (SAÉ 5.A.01,
BUT 3 Informatique, IUT de Montreuil, client : Thomas LOUVET). Plusieurs personnes éditent le même schéma
en atelier, le versionnent, le font approuver par un relecteur, puis en tirent les scripts SQL de création
et de migration pour **MySQL et PostgreSQL**. Elle ne se connecte jamais aux bases du client : elle produit
des fichiers `.sql`.

- Le **front** est l'éditeur open source **ChartDB** (AGPL-3.0) adapté (TypeScript, React 18, React Flow),
  dans un **dépôt séparé**. **Ce dépôt ne contient que le serveur (back-end).**
- Profils : utilisateur, participant, **responsable** de projet (unique, transmissible), **concepteur** (modifie
  le schéma), **relecteur** (approuve ou refuse une version). Les rôles se cumulent, projet par projet.
- Processus : P0 accéder à l'application, P1 mettre en place un projet, P2 concevoir le schéma en atelier,
  P3 valider et livrer une évolution.

## Documentation du dépôt

| Fichier | Contenu |
|---|---|
| `README.md` | Présentation, installation (Windows compris), lancement, configuration, tests, dépannage, licence |
| `docs/ARCHITECTURE.md` | Organisation du code, couches, transactions, droits, base de données, flux, tests, limites |
| `docs/CONTRAT_API.md` | Contrat de chaque route : entrées, sorties, erreurs, exemples réels |
| `docs/API.md` | Vue d'ensemble : routes, droits, exigences du client, ce qui reste à faire |
| `docs/*.pdf` | Cahier des charges, étude de faisabilité, dossier de conception, soutenance |
| `LICENSE` | GNU AGPL-3.0 |

## Stack

| Élément | Choix |
|---|---|
| API | Python 3.13+, FastAPI (Swagger sur `/api/docs`, montré en soutenance) |
| Accès à la base | SQLAlchemy 2 **asynchrone** + asyncpg, **modèles ORM** (`app/modeles/`), dans la couche **repositories** uniquement |
| Validation | Pydantic 2 (DTO dans `app/schemas/`), `pydantic-settings` pour la configuration |
| Base de l'application | PostgreSQL 16, lancée par `docker-compose.yml` (port hôte **5433**) |
| Tests | pytest (+ pytest-asyncio), `httpx.AsyncClient`, vraie base PostgreSQL |
| Temps réel | WebSocket de FastAPI, messages JSON (**sans Yjs**) : REST écrit, le canal diffuse. Séances en mémoire, une seule instance |
| Sprints suivants | Docker et Jenkins (livraison) |

## Structure du dépôt

```text
app/
  main.py            création de l'application, toutes les routes sous /api
  config.py          configuration lue dans .env (connexion base, pool, taille max d'un import)
  database.py        DBEngine (engine asynchrone, asyncpg, dépendance de portée « lifespan ») + get_session_async : une session par requête, validée à la fin de la route (annulée sur erreur)
  security.py        get_current_user : identification par le JWT d'accès (en-tête Authorization: Bearer)
  diffusion.py       accès des routes aux séances temps réel
  routers/           une route par sujet (auth, coherence, discussions, disposition, health, imports, ouverture, participants, prise_de_main, projets, relations, scripts, tables, temps_reel, versions)
  services/          logique métier (acces, auth, coherence, discussions, disposition, ecritures, gardien_main, importer, lecture, modification_table, participants, prise_de_main, projets, relations, scripts, tables, temps_reel, versions) : AUCUNE requête SQL
  generateur_sql/    texte des scripts SQL (CU 3.6 et 3.7) : fonctions pures, diagramme en entrée, sans base
  repositories/      persistance : seule couche qui écrit du SQL (un dépôt par domaine) ; `Depots` les regroupe, injecté par `DepotsRequete`
  schemas/           DTO Pydantic : objets ChartDB (chartdb.py), requêtes et réponses
  modeles/           modèles ORM des 19 tables (un fichier par domaine), décrivent db/01_schema.sql sans le créer
db/
  01_schema.sql      schéma de la base, SOURCE DE VÉRITÉ (traduction du MLD)
  02_seed.sql        données de test, développement uniquement
tests/               tests unitaires (sans base) et d'intégration (avec base)
e2e/                 tests de bout en bout : vrai serveur, base jetable, attendus des cahiers de recette
docs/                documentation (Markdown) et documents de référence (PDF)
docker-compose.e2e.yml  base PostgreSQL jetable des tests e2e (port 5434)
```

Pour ajouter une fonctionnalité : un fichier dans `app/routers/` (+ `app/services/` et `app/schemas/`),
puis l'inclure dans `app/main.py`.
Une route qui modifie le schéma porte `dependencies=DIFFUSION` (`app/diffusion.py`), pour que les participants
connectés reçoivent l'opération, et la dépendance `GetProjetModifiable` (`app/routers/tables.py`), qui la refuse si une
autre personne a la main (RG-29).

## Lancer le projet

```bash
cp .env.example .env                       # une seule fois (PowerShell : Copy-Item)
docker compose up -d                       # PostgreSQL 16 (schéma + seed au 1er démarrage du volume)
uv sync --all-groups                       # crée .venv et installe les dépendances (développement compris)
uv run fastapi dev                         # http://127.0.0.1:8000/api/docs
```

- Le schéma et le seed ne se jouent qu'au **premier démarrage du volume**. Pour les rejouer :
  `docker compose down -v` puis `docker compose up -d` (**efface les données locales**). Pour garder les
  données après une modification du schéma, écrire un `ALTER TABLE` et le communiquer à l'équipe.
- Données de test : comptes `responsable` (responsable et concepteur), `relecteur`, `etranger` (hors projet), mots de passe
  de développement en tête de `db/02_seed.sql` ; projet `00000000-0000-0000-0000-0000000000a1`.
- Ne jamais commiter `.env` ni `.idea/`.

## Tester

```bash
uv run pytest                              # tout
uv run pytest tests/test_x.py -v           # un fichier
```

- Tests marqués `integration` : ils ont besoin de la base démarrée et d'un `.env`, sinon ils sont **sautés**.
- Chaque test d'intégration tourne dans une **transaction annulée** à la fin : rien ne reste en base.
- Fixtures de `tests/conftest.py` : `client_db` (`httpx.AsyncClient` dont la session est une session de la transaction du test : les dépôts la suivent), `client` (session factice), `db_session`, `monde` (3 utilisateurs et un projet),
  `en_tete(id)`, et `i("nom")` qui suffixe les identifiants ChartDB pour qu'ils soient uniques à chaque exécution.
- La requête a sa propre session (dans un SAVEPOINT de la transaction du test) : son `rollback()` n'annule pas les
  données préparées par la fixture. Filtrer quand même sur les identifiants du test, jamais sur des totaux.
- Tous les tests qui touchent l'API ou la base sont `async def` (pytest-asyncio, mode auto) : `await client_db.get(…)`,
  `await db_session.execute(…)`. Pas de `TestClient` (il lance sa propre boucle : la session du test ne marcherait plus).
- Le `StarletteDeprecationWarning` sur `httpx` est connu et sans conséquence.

**Tests de bout en bout (`e2e/`)** : `uv run task e2e:up` puis `uv run task e2e:api`, ou `uv run pytest e2e` (jamais inclus dans `uv run pytest`) ; les commandes sans `uv` ni `task` sont dans le README.
- Attendus tirés des **dossiers de CU et des cahiers de recette**, jamais de `docs/CONTRAT_API.md`. Aucun import de `app`.
- Chaque test : `@pytest.mark.cu("x.y")`, nom `test_tNN_…` (numéro du cahier) ou `test_extra_…`, docstring = intitulé
  (contrôlé à la collecte). Un projet neuf par test (fixture `projet`).
- Écart dossier / code : garder l'attendu du dossier et marquer `xfail(reason="Écart dossier/code : …", strict=True)`.
  Ne jamais modifier le code applicatif pour faire passer un test e2e.
- `E2E_REQUIRED=1` (CI) : serveur ou base injoignable = échec. Rapport : `e2e/resultats_recette.md`.

## API : conventions

(Le détail est dans `docs/CONTRAT_API.md`.)

- Préfixe `/api`, JSON, documentation sur `/api/docs`. Les objets du schéma suivent le format **ChartDB** (P1).
- **Identification** : JWT d'accès de 5 minutes (`Authorization: Bearer`, 401 sinon), vérifié sans lire la base ; refresh
  token à usage unique dans un cookie `HttpOnly`. Un échec de connexion est renvoyé (`Refus`), jamais levé : une
  `HTTPException` annulerait son enregistrement.
- **Ordre des contrôles** : 401, puis 403 (droits), puis 404/422/409. Les droits sont vérifiés avant de valider
  le corps (voir `projet_modifiable` dans `app/routers/tables.py`).
- **Erreurs** : `{"detail": ...}`. Liste pour une validation du corps, texte ou objet pour une erreur métier.
  Confirmation requise : **409** `{"detail": {"code": "CONFIRMATION_REQUISE", ...}}`, rien n'est modifié.
- Une valeur refusée par la base (caractère NUL) donne un **422** avec rollback, jamais un 500.
- Routes : `GET /api/health`, `/api/auth/…` (inscription, connexion, rafraichir, deconnexion, mot-de-passe), `GET` et `POST /api/projets`, `GET /api/projets/{id}`, `POST /api/projets/{id}/import`,
  `POST /api/projets/{id}/tables`, `PATCH /api/projets/{id}/tables/{id_table}`, `DELETE /api/projets/{id}/tables/{id_table}`,
  `POST /api/projets/{id}/relations` (source = colonne qui porte la clé étrangère, cible = colonne référencée),
  `PUT /api/projets/{id}/relations/{id_relation}` (nom et cardinalités seulement, DRAFTDB-84),
  `DELETE /api/projets/{id}/relations/{id_relation}` (retire la ligne, l'état avant reste dans l'opération),
  `GET /api/projets/{id}/coherence` (CU 2.5, participant ; ne modifie jamais le schéma, inscrit `VERIFICATION` au journal : `services/coherence.py`),
  `POST /api/projets/{id}/scripts/creation` et `…/migration` (CU 3.7 et 3.6, responsable : `services/scripts.py`, texte produit par `generateur_sql/`),
  `POST /api/projets/{id}/versions` (responsable), `GET /api/projets/{id}/versions` et `GET …/versions/{id_version}` (participant),
  `POST …/versions/{id_version}/soumission` (CU 3.4, concepteur ; message `version` à la séance, la main ne bloque pas),
  `POST …/versions/{id_version}/decision` (CU 3.5, relecteur ; motif obligatoire pour un refus, une seule décision par version, même message),
  `POST /api/projets/{id}/participants` (responsable), `GET /api/projets/{id}/participants` (participant),
  `PATCH /api/projets/{id}/participants/{id_utilisateur}` et `PUT /api/projets/{id}/responsable` (CU 1.3, responsable),
  `DELETE /api/projets/{id}/participants/{id_utilisateur}` (CU 1.4, responsable ; jamais le responsable lui-même),
  `POST /api/projets/{id}/main/demandes` (concepteur), `DELETE …/main/demandes/moi`, `POST …/main/demandes/{id_prise}/acceptation`
  et `/refus` (responsable), `DELETE /api/projets/{id}/main` (détenteur ou responsable) (CU 2.6 et 2.7),
  `POST` et `GET /api/projets/{id}/discussions` (CU 2.8, participant ; aucune opération numérotée, possible pendant une prise de main),
  `POST /api/projets/{id}/discussions/{id_discussion}/messages` (CU 2.9, participant),
  `POST …/discussions/{id_discussion}/cloture` (CU 2.10, participant) et `/reouverture` (CU 2.11, participant), `GET …/discussions?id_version=…` (état à la date d'une version, EX-13),
  WebSocket `/api/projets/{id}/temps-reel` (participant), `PATCH /api/projets/{id}/disposition` (concepteur).

## Base de données

- `db/01_schema.sql` est la source de vérité : **l'API utilise les tables, elle ne les crée pas.**
- Les modèles ORM (`app/modeles/`) **décrivent** ces tables : ni `create_all()`, ni Alembic. Toute modification de
  `01_schema.sql` se reporte dans le modèle, sinon `tests/test_modeles.py` échoue (colonnes, types, nullabilité,
  défauts, clés). Les `CHECK` et `UNIQUE` restent dans le SQL seulement.
- 19 tables en 5 domaines : comptes et projets (`utilisateur`, `session`, `projet`, `participation`,
  `evenement_journal`), structure du schéma (`element_schema`, `table_schema`, `colonne`, `index_schema`,
  `colonne_index`, `relation`), historique (`operation`, `version`, `decision`), livraison (`script_sql`,
  `import_dump`), collaboration (`discussion`, `message`, `prise_de_main`).
- Identifiants des tables, colonnes, index et relations : **id ChartDB, `VARCHAR(25)`**, fournis par le
  navigateur et jamais régénérés. Les autres identifiants sont des UUID. Dates en `TIMESTAMPTZ`.
- Noms (RG-10 précisée, `app/schemas/regles.py`) : refus si vide, bordé d'espaces, caractère de contrôle, guillemet ou
  plus de 63 octets ; unicité **sans tenir compte de la casse** ; avertissement pour un mot réservé ou un nom à protéger.
- Types de colonnes (RG-11 précisée, `app/schemas/types_colonnes.py`) : listes de ChartDB v1.20.1 selon le dialecte du
  projet ; 422 à l'ajout, avertissement à l'import.
- Seul `element_schema` (tables et colonnes) porte `date_suppression` : la visibilité d'un index ou d'une
  relation dépend de sa table ou de sa colonne.
- Les règles de gestion (RG-xx) sont portées par des `CHECK`, des `UNIQUE` et un index partiel ; les autres
  sont contrôlées par l'API.
- **L'import ne crée pas de version** (dossier V1.2, § 4.2.5) : `import_dump.id_version_produite` reste vide.

## Principes de conception (dossier, § 1.6)

- **P1** Le serveur reçoit et renvoie les objets au format JSON de ChartDB.
- **P2** Le serveur fait foi : droits, règles et numéros de séquence vérifiés ou calculés côté serveur.
- **P3** Les identifiants ChartDB sont conservés tels quels ; un identifiant déjà utilisé est refusé (422), sauf pour
  **restaurer** une table supprimée du même projet (RG-09 précisée, « annuler » une suppression).
- **P4** Rien ne s'efface : suppressions **logiques**, historique et décisions conservés.
- **P5** Les projets sont « generic » ; le dialecte n'est choisi qu'à l'import, à l'export ou à la migration.
- **P6** Aucune donnée vers un service extérieur ; un dump importé n'est jamais conservé (RG-24).

## Conventions de code

- Quatre niveaux : **route** (reçoit, délègue), **service** (logique métier), **dépôt** (`app/repositories/`, accès à la
  base par les modèles ORM : `select()`, `insert()`, `update()`, `delete()`, `db.add(…)`), **base**. Les services et les
  routes n'importent ni SQLAlchemy ni `app.modeles` (vérifié par `tests/test_architecture.py`) : ils reçoivent `depots`
  (`DepotsRequete`) et appellent `depots.projets`, `depots.schema`, etc. Jamais de SQL construit par concaténation de valeurs.
  Une nouvelle requête = une méthode de dépôt, qui renvoie des valeurs simples (dict, list, int, bool), jamais de `HTTPException`.
- **ORM (décisions de l'équipe, DRAFTDB-130)** : tous les dépôts sont écrits avec les modèles ORM, et tout nouveau
  dépôt aussi : pas de `text()` (seule exception : le `SELECT 1` de `/api/health`, qui ne lit aucune table). Les
  relations entre modèles (`relationship()`) ne s'ajoutent que quand un service en a besoin.
  - `db.add()` n'envoie l'`INSERT` qu'au `flush()` : le dépôt appelle `flush()` dans sa méthode d'écriture, que le service
    appelle **dans son `try`**, pour qu'un refus de la base y soit intercepté (sinon il n'arrive qu'au `commit()` de la
    route). `db.execute(insert(…))` part tout de suite.
  - Écritures groupées (`db.execute(insert(Modele), lignes)`) : ajouter `.execution_options(render_nulls=True)`, sinon
    l'ORM omet les colonnes à `None` (la base appliquerait son défaut) et découpe l'envoi en plusieurs lots.
  - Lire des colonnes précises (`select(Version.id_version, …)`) plutôt que des objets quand on n'a besoin que de
    valeurs, et ne jamais charger une grosse colonne JSONB (`instantane`) inutile.
- **Asynchrone** : routes, services et dépôts sont des `async def` ; tout accès à la base est un `await` (oublier un
  `await` ne lève rien tout de suite : la coroutine n'est simplement pas exécutée, `RuntimeWarning` à la clé).
- **Transactions** : `get_session_async` valide la transaction **une seule fois, juste après la route** (`scope="function"`)
  et l'annule si la route s'arrête sur une erreur (refus compris). Ni les routes ni les services n'appellent `commit()` ;
  une route qui écrit regroupe simplement ses écritures dans la requête. `await depots.rollback()` reste pour un service
  qui refuse une valeur (422).
- **Numéro de séquence (RG-16)** : charger le projet avec `charger_projet(depots, id, verrouiller=True)`
  (`FOR UPDATE`), prendre `numero_sequence + 1`, l'écrire dans `operation` **et** dans `projet`.
- Domaine en français (`projet`, `table`, `colonne`, `participation`), commentaires et docstrings en français,
  avec la référence de la règle appliquée (RG-xx, P1 à P6, EX-xx).
- Pas de refactor hors ticket. Un refactor important se fait dans un commit à part préfixé `[REFACTOR]`.

## Conventions Git et PR

- Branches : `main` (versions taguées), `develop` (intégration), `feature/DRAFTDB-<n>-<sujet>`
  (`<n>` = ticket Jira de dev back, par exemple `feature/DRAFTDB-43-supprimer-table`).
- Chaque message de commit commence par la clé Jira : `DRAFTDB-43 ajoute la route de suppression d'une table`.
- Une PR par ticket, vers `develop`, relue par un **autre membre de l'équipe back** (GitHub exige des
  approbations avant le merge).
- Description de PR : contexte et dépendances, ce que ça fait, fichiers, **points à valider**, tests
  (nombre et résultat), comment tester dans Swagger.
- PR empilées : indiquer la dépendance en tête de description et viser la branche parente tant qu'elle n'est
  pas mergée. **Quand la PR parente est mergée, changer la base de la suivante vers `develop` avant de la
  merger** (sinon son code reste dans la branche parente et n'arrive jamais dans `develop`). Merger avec
  « Create a merge commit », en cochant « Delete branch ».
- Un push sur une branche de PR écarte les approbations déjà données : mettre la branche à jour **avant** de
  demander les relectures.
- La CI GitHub Actions (`.github/workflows/ci.yml`) lance les linters, `pytest` et les tests e2e sur chaque PR vers
  `develop` et `main` : elle doit être verte avant le merge. Lancer quand même `uv run pytest` avant d'ouvrir la PR.
- Release : un tag `v*` poussé sur `main` crée la release GitHub (`.github/workflows/release.yml`). La version affichée
  par Swagger (`version=` dans `app/main.py`) doit suivre le tag.

## Périmètre et interdits

- Ne travailler que sur le back (API, accès base, logique métier, tests). Ne pas toucher au front, à
  l'intégration continue ni au déploiement : ce sont d'autres rôles.
- Ne jamais exécuter le SQL d'un dump, ni se connecter aux bases du client.
- Ne jamais stocker le contenu d'un dump (RG-24) : seulement ses caractéristiques et le rapport.
- Ne jamais mettre de secret dans le dépôt.

## Documents de référence

Cahier des charges (le « quoi », EX-01 à EX-17), étude de faisabilité, **dossier d'architecture et de
conception** (le « comment » : modèles, cas d'utilisation, contrats de l'API). La version à jour est la **V1.2**
(chapitres 4 et 5 : détail des cas d'utilisation et spécifications techniques).

## Calendrier et suivi

Méthode Scrum, 4 sprints : S1 du 04/11 au 26/11/2026 (revue le 26/11), S2 jusqu'au 10/12, S3 jusqu'au 06/01
(comité de pilotage le 16/12, version V1), S4 du 07/01 au 15/01/2027 (recette). Le suivi des tickets est dans
Jira ; **l'état d'avancement se lit dans Jira, dans les PR ouvertes et dans `docs/API.md`**, pas ici.
