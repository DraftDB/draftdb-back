# Architecture du back-end

Ce document explique **comment le serveur est construit** : où est quoi, qui a le droit d'appeler qui, comment une
requête traverse le code, et pourquoi certains choix ont été faits. Pour le **contrat** des routes, voir
[`CONTRAT_API.md`](CONTRAT_API.md) ; pour la liste de ce qui est fait ou non, voir [`API.md`](API.md).

Le dossier de conception (chapitres 4 et 5, version 1.2) fait foi. Ce document le complète avec ce qui a été réalisé.

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
    N["Navigateur<br/>éditeur ChartDB adapté<br/>(dépôt front)"] -- "HTTP, JSON<br/>préfixe /api" --> A["Serveur FastAPI<br/>(ce dépôt)"]
    A -- "SQL (SQLAlchemy asynchrone + asyncpg)" --> P[("PostgreSQL 16<br/>19 tables")]
    N -- "WebSocket, JSON<br/>temps réel" --> A
    A -. "jamais" .-> C["Bases du client<br/>MySQL, PostgreSQL"]
```

- Le front envoie et reçoit des objets au **format JSON de ChartDB** (principe P1).
- Le serveur **fait foi** (P2) : il vérifie les droits et les règles, et calcule lui-même les numéros de séquence.
- La base ne contient que les données de DraftDB. Le serveur **ne se connecte jamais aux bases du client** et ne
  conserve jamais le contenu d'un dump (P6).
- Temps réel : **REST écrit, WebSocket diffuse** (voir « Séances temps réel », § 4).

---

## 2. Organisation du code

```text
app/
  main.py                création de l'application FastAPI, toutes les routes sous /api
  config.py              Settings (pydantic-settings) : connexion base (URL asyncpg, pool ; l'URL psycopg ne sert qu'à
                         tests/test_modeles.py), taille max d'un import
  database.py            DBEngine (engine asynchrone : dépendance de portée « lifespan », créé au démarrage, fermé à
                         l'arrêt), get_session_async : une AsyncSession par requête, validée à la fin de la route ;
                         redresse les refus de valeur d'asyncpg
  security.py            get_current_user : identification par le JWT d'accès (IdentiteCourante, CurrentUser)

  routers/               couche 1 : reçoit la requête HTTP, délègue, renvoie la réponse
    health.py            GET  /api/health
    auth.py              /api/auth : inscription, connexion, rafraichir, deconnexion, mot-de-passe ; pose le cookie
    projets.py           GET et POST /api/projets
    ouverture.py         GET  /api/projets/{id_projet}
    imports.py           POST /api/projets/{id_projet}/import
    tables.py            POST /api/projets/{id_projet}/tables
                         PATCH /api/projets/{id_projet}/tables/{id_table}
                         DELETE /api/projets/{id_projet}/tables/{id_table}
                         + les dépendances projet_concepteur et projet_modifiable (personne d'autre n'a la main)
    relations.py         POST /api/projets/{id_projet}/relations (réutilise projet_modifiable de tables.py)
                         PUT et DELETE /api/projets/{id_projet}/relations/{id_relation}
    coherence.py         GET  /api/projets/{id_projet}/coherence
    scripts.py           POST /api/projets/{id_projet}/scripts/creation (CU 3.7) et …/scripts/migration (CU 3.6)
    versions.py          POST et GET /api/projets/{id_projet}/versions, GET …/versions/{id_version},
                         POST …/versions/{id_version}/soumission (réutilise projet_concepteur de tables.py)
                         et …/decision
                         + les dépendances projet_versionnable (responsable), projet_consultable (participant)
                         et projet_a_relire (relecteur)
    participants.py      POST, GET, PATCH et DELETE /api/projets/{id_projet}/participants, PUT …/responsable
                         + la dépendance projet_administrable (responsable)
    prise_de_main.py     POST /api/projets/{id_projet}/main/demandes, DELETE …/demandes/moi,
                         POST …/demandes/{id_prise}/acceptation et /refus, DELETE /api/projets/{id_projet}/main
                         + la dépendance projet_participant
    discussions.py       GET et POST /api/projets/{id_projet}/discussions, POST …/{id_discussion}/messages, /cloture et /reouverture
    temps_reel.py        WebSocket /api/projets/{id_projet}/temps-reel
    disposition.py       PATCH /api/projets/{id_projet}/disposition

  services/              couche 2 : logique métier. Aucune requête, aucune session : ils appellent les dépôts
    acces.py             charger_projet, exiger_participant, exiger_responsable, exiger_concepteur, exiger_relecteur
    auth.py              creer_compte, connecter, rafraichir, deconnecter, changer_mot_de_passe (CU 0.1 à 0.3)
    projets.py           creer_projet, lister_projets
    ecritures.py         refuser_ecriture et refuser_valeur_rejetee (422 + rollback)
    importer.py          construire_lignes, ligne_colonne, annexes_depuis, importer_diagramme
    lecture.py           reconstituer_diagramme : met en forme (P1) ce que les dépôts ont lu
    tables.py            ajouter_table (ajout ou restauration), supprimer_table, liens_de_la_table (liens d'une
                         table, ou d'une de ses colonnes : 409 de CU 2.2 et 2.3) (+ vérifications privées)
    modification_table.py  modifier_table (CU 2.2) : six changements, un par requête, état avant et après
    relations.py         ajouter_relation (+ _charger_colonnes, _verifier_regles), modifier_relation (+ sens_du_serveur), supprimer_relation (+ _relation_visible)
    coherence.py         verifier_schema (CU 2.5) : règles pures sur le diagramme ; verifier_coherence : l'inscrit au journal
    versions.py          creer_version (CU 3.1), lister_versions et consulter_version (CU 3.2),
                         soumettre_version (CU 3.4), decider_version (CU 3.5)
    scripts.py           exporter_schema (CU 3.7), migrer_schema (CU 3.6) : choisit la version, conserve le script, inscrit au journal
    participants.py      inviter_participant, lister_participants (CU 1.2), modifier_roles et transmettre_responsable
                         (CU 1.3), retirer_participant (CU 1.4)
    disposition.py       modifier_disposition : position, largeur et couleur des tables
    prise_de_main.py     demander_main, accepter_demande, refuser_demande, annuler_demande, liberer_main (CU 2.6, 2.7),
                         exiger_main (RG-29), lire_etat
    discussions.py       lister_discussions, ouvrir_discussion (CU 2.8), repondre (CU 2.9), cloturer (CU 2.10), rouvrir (CU 2.11),
                         lister_discussions_de_la_version (EX-13)
    gardien_main.py      GardienMain : annonce l'état de la main, la libère après 30 s d'absence (RG-28)
    temps_reel.py        GestionnaireSeances et Connexion (séances en mémoire), lire_acces

  generateur_sql/        texte des scripts SQL (CU 3.6 et 3.7) : fonctions pures, sans base ni requête
    types.py             type ChartDB -> type PostgreSQL ou MySQL, et remplacements signalés
    valeurs.py           noms, textes et valeurs par défaut (analysées par sqlglot, jamais recopiées)
    construction.py      diagramme -> schéma d'un SGBD (modele.py) : clés, index, accords de types
    creation.py          écriture du script de création
    migration.py         comparaison de deux schémas et écriture de ce qui les sépare
    pertes.py            changements de type qui perdent des données (EX-04)
  repositories/          couche 3 : persistance. Seule couche qui écrit du SQL (SQLAlchemy, modèles ORM)
    depots.py            Depots (tous les dépôts d'une requête, sur la même session ; rollback())
                         et get_depots / DepotsRequete (l'injection FastAPI)
    base.py              Repository (garde la session), toutes_les_colonnes
    erreurs.py           ValeurRefusee, ContrainteViolee, ErreurBase : les erreurs de la base, vues des services
    utilisateurs.py      UtilisateurRepository : comptes, compte par son login, compteur d'échecs et blocage
    sessions.py          SessionRepository : connexions ouvertes, rotation et fermeture
    prises_de_main.py    PriseDeMainRepository : demandes, prise en cours et leur fin (CU 1.3, 1.4, 2.6 et 2.7)
    discussions.py       DiscussionRepository : fils et messages, lus en une seule requête (CU 2.8 à 2.11)
    projets.py           ProjetRepository : projet (lecture, verrou FOR UPDATE, création), participations et rôles
    historique.py        HistoriqueRepository : opérations numérotées (RG-16) et journal d'activité
    schema.py            SchemaRepository : tables et index (lecture du schéma, contrôles, ajout, restauration,
                         suppression logique), et LignesSchema
    colonnes.py          ColonneRepository : colonnes d'une table (CU 2.2)
    relations.py         RelationRepository : relations visibles (RG-15), contrôles de RG-13, ajout, modification, suppression
    versions.py          VersionRepository : versions du schéma et leur décision
    imports.py           ImportRepository : imports de dump (RG-24)
    scripts.py           ScriptRepository : scripts SQL générés (RG-22)

  modeles/               modèles ORM SQLAlchemy des 19 tables : ils décrivent db/01_schema.sql, sans le créer
    base.py              Base (DeclarativeBase) : dates en TIMESTAMPTZ, dictionnaires en JSONB
    comptes.py           Utilisateur, SessionUtilisateur (table session), Projet, Participation, EvenementJournal
    structure.py         ElementSchema, TableSchema, Colonne, IndexSchema, ColonneIndex, Relation
    historique.py        Operation, Version, Decision
    livraison.py         ScriptSql, ImportDump
    collaboration.py     Discussion, Message, PriseDeMain

  schemas/               objets de transfert (DTO) Pydantic
    chartdb.py           objets du format ChartDB : DBTable, DBField, DBIndex, DBRelationship, Diagramme
    projets.py           ProjetOuvert, ProjetCreation, ProjetCree
    imports.py           ImportRequest, ImportResponse
    tables.py            TableAjout, TableAjoutee, TableSupprimee
    modification_table.py  ModificationTable (union discriminée sur `nature`), TableModifiee
    relations.py         RelationAjout, RelationAjoutee, RelationModification, RelationModifiee, RelationSupprimee
    coherence.py         RapportCoherence, Coherence
    scripts.py           ExportDemande, MigrationDemande, ScriptGenere
    versions.py          VersionCreation, VersionCreee, VersionResume, VersionConsultee, DecisionVersion, DecisionRendue
    participants.py      Invitation, Participant, ListeParticipants, ModificationRoles, ParticipantModifie,
                         ParticipantRetrait, Transmission, TransmissionFaite
    disposition.py       DispositionModification, DispositionModifiee
    prise_de_main.py     EtatMain, PersonneMain, DemandeMain
    discussions.py       DiscussionOuverture, Reponse, Cloture, Reouverture, Discussion, ElementDiscute, MessageDiscussion
    temps_reel.py        messages du canal temps réel

  diffusion.py           SeancesRequete, GardienRequete, et diffuser_operations (dépendance DIFFUSION des routes d'écriture)
    regles.py            règles de nommage (RG-10), Avertissement, avertissements de nommage, de clé primaire et de relation
                         (compatibilité de types : FAMILLES_TYPES, compatibilite_types)
    mots_reserves.py     mots réservés de MySQL 8.4 et de PostgreSQL 16 (avec leur source)
    types_colonnes.py    types de colonnes admis selon le dialecte du projet (RG-11, listes de ChartDB v1.20.1)

db/
  01_schema.sql          schéma de la base : SOURCE DE VÉRITÉ (traduction du MLD du dossier)
  02_seed.sql            données de test, développement uniquement
tests/                   tests unitaires (sans base) et d'intégration (avec base)
e2e/                     tests de bout en bout : vrai serveur, vraie base, reliés aux cahiers de recette
docker-compose.e2e.yml   base PostgreSQL jetable des tests e2e (port 5434)
```

Pour ajouter une fonctionnalité : créer un fichier dans `app/routers/` (avec le service correspondant dans
`app/services/` et ses DTO dans `app/schemas/`), puis l'inclure dans `app/main.py`.

---

## 3. Les couches et leurs règles

```mermaid
flowchart TD
    R["routers/<br/>HTTP : paramètres, codes de retour"] --> S["services/<br/>règles métier"]
    R --> D["schemas/<br/>validation Pydantic"]
    S --> D
    S --> P["repositories/<br/>persistance : requêtes SQL"]
    P --> DB[("PostgreSQL")]
```

| Couche | Elle fait | Elle ne fait **pas** |
|---|---|---|
| **Route** (`routers/`) | Déclare l'URL, les paramètres et les codes de retour (Swagger), injecte les dépendances (dépôts, utilisateur), appelle **un** service. Elle ne valide rien : la transaction est validée à la fin de la requête (`get_session_async`) | Pas de SQL, pas de règle métier |
| **Service** (`services/`) | Applique les règles du dossier, appelle les dépôts, lève `HTTPException` pour les refus | Aucune requête, aucune session, aucun import de SQLAlchemy ni des modèles ORM (`tests/test_architecture.py`). N'appelle jamais `commit()` (voir § 4), ne connaît pas l'objet requête HTTP |
| **Dépôt** (`repositories/`) | Écrit les requêtes (`select()`, `insert()`…) avec les modèles ORM, renvoie des valeurs simples (dictionnaires, listes, nombres, booléens) | Aucune règle métier, aucune `HTTPException` : il ne décide pas, il lit et écrit |
| **Schéma** (`schemas/`) | Décrit et valide les objets échangés (types, tailles, règles internes d'un objet) | Aucun accès à la base |

Règles de dépendance : un service peut en appeler un autre (par exemple `tables.py` réutilise
`importer.construire_lignes` et `lecture.reconstituer_diagramme`), jamais l'inverse avec une route. Seuls les dépôts
parlent à la base : changer la façon de dialoguer avec elle (pilote, requêtes) ne touche pas le code métier.

**Les dépôts et leur injection.** Une requête = une session = une transaction. `get_depots` (`app/repositories/depots.py`)
bâtit un objet `Depots` sur la session de la requête (`get_session_async`) ; la route le reçoit par `DepotsRequete` et le passe au
service : `depots.projets`, `depots.schema`, `depots.colonnes`, `depots.relations`, `depots.historique`,
`depots.versions`, `depots.imports`, `depots.utilisateurs`. `Depots` expose aussi `rollback()` (un service qui refuse une
valeur annule tout avant de répondre 422), pour que ni la route ni le service ne manipulent la session. Dans les tests,
remplacer `get_session_async` suffit : les dépôts suivent. Les dépôts ne font jamais de `commit()`.

Accès à la base : **SQLAlchemy 2 asynchrone + asyncpg, avec les modèles ORM** (`app/modeles/`, DRAFTDB-130 ; le dossier, § 5,
laisse ce choix ouvert « sans refonte »). Une classe par table (`Version`, `EvenementJournal`…) ; requêtes avec
`select()`, écritures avec `db.add()` puis `db.flush()`, ou `insert()`, `update()` et `delete()` exécutés par
`db.execute()` : **dans les dépôts seulement**. Le seul `text()` restant est le `SELECT 1` de `/api/health`, qui ne lit
aucune table (la route le fait elle-même). Les valeurs sont toujours passées en paramètres : aucun SQL n'est assemblé
à partir de valeurs.

Les services interceptent les erreurs de la base sous les noms de `app/repositories/erreurs.py` (`ValeurRefusee`,
`ContrainteViolee`, `ErreurBase`), qui sont les erreurs de SQLAlchemy : ils n'importent pas SQLAlchemy.

Décisions de l'équipe : tout nouveau service s'écrit avec l'ORM, dans un dépôt ; les relations entre modèles
(`relationship()`) ne s'ajoutent que quand un dépôt en a besoin (il n'y en a aucune aujourd'hui).

Les modèles **décrivent** les tables de `db/01_schema.sql`, qui reste la source de vérité : l'API ne crée jamais les
tables (ni `create_all()`, ni Alembic), et les `CHECK` et `UNIQUE` ne sont écrits que dans le SQL.
`tests/test_modeles.py` compare chaque modèle à la vraie base (colonnes et leur ordre, types, nullabilité, présence d'un
défaut, clé primaire, clés étrangères avec `ON DELETE`) : modifier `01_schema.sql` sans le modèle le fait échouer.

Trois règles d'écriture avec l'ORM :

- `db.add()` n'envoie l'`INSERT` qu'au `flush()` (ou au `commit()`) : un dépôt appelle donc `flush()` dans la méthode
  d'écriture, que le service appelle **dans son `try`**, pour qu'un refus de la base (`ContrainteViolee`,
  `ValeurRefusee`) soit intercepté là et donne un 422 avec rollback.
  `db.execute(insert(…))`, `update(…)` et `delete(…)` partent tout de suite.
- Écritures groupées (import, ajout d'une table, `db.execute(insert(Modele), lignes)`) : avec
  `.execution_options(render_nulls=True)`, une valeur `None` est écrite NULL ; sans elle, l'ORM omettrait la colonne
  (la base appliquerait son défaut) et découperait l'envoi en plusieurs lots.
- Les lectures renvoient des valeurs (colonnes choisies, `.mappings()` puis `dict`) plutôt que des objets quand le service
  n'en a pas besoin : pas de grosse colonne JSONB lue pour rien, et pas d'objet périmé dans la session après un `update()`.

---

## 4. Transactions et concurrence

### Tout est asynchrone

Le serveur est **asynchrone de bout en bout** : routes, dépendances, services et dépôts sont des `async def`, et chaque
accès à la base est un `await`. Pendant qu'une requête attend PostgreSQL, le serveur traite les autres au lieu de rester
bloqué sur un fil d'exécution.

L'**engine asynchrone** (SQLAlchemy + asyncpg, pool réglé par `DB_POOL_SIZE` et `DB_MAX_OVERFLOW`) est une
**dépendance FastAPI de portée « lifespan »** (`DBEngine`, `app/database.py`) : `creer_engine_async` le crée une seule fois
au démarrage de l'application, le `yield` le donne à toutes les requêtes, et le `finally` appelle `dispose()` à l'arrêt
pour rendre les connexions. Il n'est stocké nulle part (ni variable globale, ni `app.state`) : une dépendance se déclare
dans la signature de ce qui en a besoin. La dépendance `get_session_async` (`AsyncDBSession`) la reçoit et donne une
`AsyncSession` par requête, fermée dans son `finally`, et validée à la fin de la route (voir « Une transaction par
requête d'écriture »). `expire_on_commit=False` : les objets restent lisibles après le `commit` (une relecture implicite
est interdite en asynchrone).

Cette portée demande FastAPI 0.168 ou plus. Dans les tests, elle n'est démarrée que si le lifespan de l'application tourne
(`TestClient` comme gestionnaire de contexte) ; les tests de routes remplacent `get_session_async` et n'en ont pas besoin.

Trois différences d'asyncpg avec psycopg, absorbées pour que le comportement de l'API reste le même :

- **Valeur refusée par la base.** psycopg refusait un caractère NUL avant l'envoi (`DataError`) ; asyncpg l'envoie et
  PostgreSQL répond une erreur de classe 22. SQLAlchemy ne la range pas parmi les `DataError` : l'engine le fait
  (`_classer_valeur_refusee`, `app/database.py`), sinon les services répondraient 500 au lieu de 422.
- **Transaction abandonnée.** Comme l'erreur vient maintenant du serveur, la transaction est « avortée » : il faut un
  `rollback()` avant toute autre requête. Les services l'appelaient déjà (`refuser_ecriture`, `table_active`).
- **Nom de la contrainte violée.** psycopg le met dans `diag.constraint_name`, asyncpg dans `constraint_name` de l'erreur
  du pilote : `nom_contrainte` (`services/ecritures.py`) sait lire les deux.

**Règles d'écriture asynchrone.** Tout appel à la base se fait avec `await` ; une fonction qui en contient un est
elle-même `async def`, et ses appelants aussi, jusqu'à la route. Une relation ORM ne se charge pas toute seule
(`MissingGreenlet`) : les dépôts lisent des colonnes ou des lignes explicites, comme avant.

### Une transaction par requête d'écriture

`get_session_async` (`app/database.py`) fournit **une session par requête** et gère la fin de la transaction : elle est
**validée une seule fois, juste après la route** si celle-ci réussit, et **annulée** si elle s'arrête sur une erreur (y
compris un refus : 403, 404, 409, 422). Ni les routes ni les services n'appellent `commit()` :

```python
projet = await creer_projet(depots, id_utilisateur, requete.nom, requete.description)   # 3 INSERT, pas de commit
return projet                                                                      # get_session_async valide : tout ou rien
```

Il n'existe donc pas de projet à moitié créé ni de table à moitié ajoutée. La dépendance est déclarée avec
`scope="function"` (`AsyncDBSession`) : la validation a lieu **avant** l'envoi de la réponse. Avec la portée par défaut, le
client recevrait le 201 avant que la base ait validé, et un échec du `commit` lui resterait invisible.

Une valeur que PostgreSQL refuse (par exemple un caractère NUL dans un texte) est interceptée (`DataError`), la
transaction est annulée explicitement, et la réponse est un **422**, jamais un 500. Les services passent par
`refuser_ecriture` ou `refuser_valeur_rejetee` (`services/ecritures.py`) : message « <Objet> refusé(e) : <cause>. ».

> **Écart avec le dossier (§ 5.1.1)** : le dossier fait appeler le `commit()` par la route, une fois, à la fin. Il est
> maintenant fait par la dépendance de session, à la même place (une fois, à la fin, tout ou rien) : seule la ligne
> `commit()` a changé de couche. L'import, qui validait lui-même sa transaction, ne le fait plus.

### Verrou du projet et numéro de séquence (RG-16)

Chaque modification du schéma est une **opération** numérotée par projet. Pour que deux requêtes simultanées ne
reçoivent jamais le même numéro :

1. `charger_projet(depots, id_projet, verrouiller=True)` fait `SELECT … FOR UPDATE` sur la ligne du projet ;
2. le service calcule `numero_sequence = projet["numero_sequence"] + 1` ;
3. il écrit ce numéro **à la fois** dans `operation` et dans `projet.numero_sequence`, par
   `depots.historique.inscrire_operation` (`repositories/historique.py`). Un état absent (`donnees_avant` d'un ajout, `donnees_apres` d'une
   suppression) est enregistré à NULL.

La base ajoute une garantie : `UNIQUE (id_projet, numero_sequence)` sur `operation`. Le verrou dure jusqu'à la fin de
la transaction. Vérifié avec 40 ajouts simultanés sur le même projet : 40 numéros distincts, de 1 à 40, sans trou.

---

### Séances temps réel (CU 1.2)

Un `GestionnaireSeances` par application (`application.state.seances`) garde en mémoire une séance par projet : le
serveur doit donc tourner en **une seule instance** (un seul *worker* uvicorn). Chaque onglet est une `Connexion`, avec
une file bornée (256 messages) et sa tâche d'écriture : annoncer un message revient à le déposer dans les files, sans
attendre le réseau. Un client trop lent est fermé en 1013.

Le canal n'utilise pas la session de la requête, qui retiendrait une connexion du pool pendant toute la séance :
`FabriqueDepots` ouvre des sessions courtes. La connexion **rejoint la séance, puis relit** les rôles et le numéro de
séquence : une nouvelle est ainsi soit dans ce qu'elle lit, soit dans sa file.

**Copie des rôles.** Chaque connexion garde les rôles de la personne (ils servent à refuser `deplacement`). Sur
`roles_modifies` et `responsable_transmis`, `notifier` les recopie dans toutes les connexions concernées avant de
diffuser. Si l'annonce passe pendant la relecture faite à la connexion, la relecture, plus ancienne, est ignorée.
`notifier` ne lève jamais : une panne n'empêche pas les tâches de fond suivantes.

**Retrait d'un participant (CU 1.4).** `AccesRetire` n'est pas diffusé : `notifier` congédie toutes les connexions de la
personne, puis les sort de la séance, sans `await`, si bien qu'aucune annonce suivante ne les atteint. `fermer` abandonne
la file ; `Connexion.congedier`, lui, envoie un dernier message puis ferme en 4403, dans une **tâche d'adieu** que ni
`quitter`, ni `fermer`, ni la fin de la route n'annulent. Le gestionnaire en garde une référence jusqu'à sa fin. Si
`auth_ok` n'est pas encore parti, la connexion est fermée sans message. `accueillir` et `recevoir` ignorent une
connexion fermée : une personne retirée pendant la relecture n'est pas annoncée, et ses trames en attente ne sont plus
relayées.

Une route annonce un message par une tâche de fond (`BackgroundTasks`) : elle part après la validation de la
transaction, et jamais si la route échoue.

**Messages éphémères.** `presence`, `deplacement` et `curseur` sont contrôlés (8 Kio, 30 par seconde, forme, droits de la
copie de la séance) puis relayés aux autres sans rien lire ni écrire en base. Une file pleine les abandonne, sans fermer la
connexion.

**Diffusion des modifications.** `HistoriqueRepository` note dans `operations` chaque opération qu'il écrit. La
dépendance `DIFFUSION` (`app/diffusion.py`), placée dans le décorateur d'une route d'écriture, programme leur envoi :
ni le corps des routes ni la signature des services ne changent. **Toute nouvelle route qui modifie le schéma doit la
porter** (`tests/test_diffusion.py` le vérifie pour les routeurs qu'il liste : y ajouter les nouveaux).

### Prise de main (CU 2.6 et 2.7)

**La base fait foi**, sous le verrou du projet : la main ne peut pas changer pendant qu'une modification s'écrit, et deux
acceptations simultanées passent l'une après l'autre. `projet_modifiable` appelle `exiger_main` : toute route qui modifie
le schéma doit utiliser cette dépendance (l'import, qui a ses propres contrôles, appelle `exiger_main` lui-même).

Un `GardienMain` par application (`application.state.gardien`) fait deux choses :

- **Annoncer.** Après la validation d'une route qui peut changer la main, `actualiser` relit l'état en base et le confie à
  la séance, qui ne diffuse que s'il a changé. Lecture et dépôt se font sous un verrou par projet, que prend aussi
  l'arrivée d'une connexion : un état périmé ne peut pas passer après un plus récent. La séance garde ce dernier état
  pour refuser les `deplacement` des autres sans lire la base.
- **Libérer.** La séance note dans `absents` depuis quand une personne n'a plus aucun onglet. Chaque seconde, le gardien
  libère la main (et annule la demande) de celles absentes depuis 30 s, après avoir pris le verrou du projet et vérifié
  qu'elles ne sont pas revenues. Au démarrage, il surveille toutes les prises et demandes en cours. Une base en panne ne
  l'arrête pas : il réessaie.

Il démarre et s'arrête avec le serveur, par une dépendance de portée « lifespan » (`app/main.py`), avant la fermeture de
l'engine. Ses écritures passent par `FabriqueDepots.ecrire()`, une transaction courte hors de toute requête.

### Discussions (CU 2.8 à 2.11)

Un fil n'est pas une modification du schéma : ces routes ne verrouillent pas le projet, ne numérotent rien et ne portent
ni `DIFFUSION` ni `projet_modifiable` (RG-29 : tous écrivent pendant une prise de main).

- **Rattachement.** `discussion.id_element` pointe vers `element_schema`, dont aucune ligne n'est jamais effacée : la
  suppression d'une table et l'import qui remplace le schéma ne font que dater `date_suppression` (P4). Le fil reste donc
  lisible, avec le dernier nom de l'élément.
- **Lecture en une requête.** `DiscussionRepository.lister` lit une ligne par message et regroupe : pas de requête par fil.
- **Verrou du fil.** Agir sur un fil prend `SELECT … FOR UPDATE` sur la seule ligne `discussion`, puis relit son statut :
  deux actions simultanées passent l'une après l'autre (RG-27). Chaque message ajouté est daté par `clock_timestamp()`,
  sous ce verrou : l'ordre des dates est celui des écritures, alors que `now()` donnerait le début de la transaction.
- **Version antérieure (EX-13).** Rien n'est copié dans la version : les messages postérieurs à sa date sont écartés, et le
  statut d'alors se déduit de la dernière clôture ou réouverture restante (`statut_d_apres`).
- **Annonce.** Le fil entier part après la validation. Deux annonces peuvent se croiser ; comme un fil ne fait que
  s'allonger, le client garde celle qui a le plus de messages.

## 5. Identification et droits

### Identification (CU 0.1 à 0.3)

| Jeton | Durée | Où | Vérification |
|---|---|---|---|
| JWT d'accès (HS256, `JWT_SECRET`) | 5 minutes | mémoire du navigateur, en-tête `Authorization: Bearer` | signature et date, **sans lire la base** |
| Refresh token (256 bits aléatoires) | 120 minutes d'inactivité | cookie `HttpOnly`, `SameSite=Strict`, `Path=/api/auth` | empreinte SHA-256 dans `session`, à usage unique |

`get_current_user` (`app/security.py`) renvoie l'utilisateur du JWT, ou répond **401**. Le JWT dit seulement **qui**
appelle : les droits sur un projet sont relus en base à chaque requête. Comme il est vérifié sans la base, fermer une
connexion ne prend effet qu'à son expiration, 5 minutes au plus.

**Un échec de connexion doit rester en base alors que la réponse est une erreur** (compteur et journal, RG-03), et une
`HTTPException` annule la transaction. `services/auth.py` renvoie donc un objet `Refus`, que la route transforme en
`JSONResponse` : la transaction est validée. Le compte est lu avec `FOR UPDATE` : des essais simultanés comptent tous.

Argon2 est lent par nature : il est calculé hors de la boucle d'événements (`run_in_threadpool`). Un login inconnu
déclenche une vérification factice, pour que le temps de réponse n'apprenne pas quels logins existent.

### Contrôles de droits (`services/acces.py`)

| Fonction | Refuse (403) quand… | Utilisée par |
|---|---|---|
| `charger_projet` | (404 si le projet n'existe pas) | toutes les routes sur un projet |
| `exiger_participant` | l'utilisateur ne participe pas au projet (le responsable est toujours accepté) | ouverture, import, versions, liste des participants, cohérence, discussions |
| `exiger_responsable` | l'utilisateur n'est pas le responsable du projet | import, création d'une version, invitation, changement de rôles, transmission, retrait |
| `exiger_concepteur` | l'utilisateur n'a pas le rôle de concepteur (`participation.est_concepteur`) ; un non-participant est refusé de la même façon | ajout, modification et suppression de table et de relation, soumission d'une version |
| `exiger_relecteur` | l'utilisateur n'a pas le rôle de relecteur (`participation.est_relecteur`), responsable compris | décision sur une version |

Le responsable n'est concepteur que s'il a ce rôle : il le reçoit à la création du projet (CU 1.1) et peut l'ajuster (CU 1.3).

### Ordre des contrôles

Pour chaque route, le dossier impose un ordre : **401, puis 403, puis 404 / 422 / 409**. Une personne sans droit ne
doit pas apprendre si sa requête était valide ou si une table existe.

FastAPI valide normalement le corps **avant** d'exécuter le code de la route, ce qui donnerait un 422 avant un 403.
Pour respecter l'ordre, les routes `tables` et `relations` utilisent une **dépendance** (`projet_modifiable`, dans
`routers/tables.py`) qui charge le projet, le verrouille et exige le rôle de concepteur : les dépendances s'exécutent
**avant** que les erreurs de validation du corps soient levées.

```text
401  get_current_user          (dépendance)
404  charger_projet            (dépendance projet_modifiable)
403  exiger_concepteur         (dépendance projet_modifiable)
409  exiger_main               (dépendance projet_modifiable : une autre personne a la main, RG-29)
422  validation du corps       (Pydantic, après les dépendances)
422  règles lues en base       (service : nom libre RG-10, types admis RG-11, identifiants P3 / restauration RG-09 ;
                                 pour une relation : éléments actifs, identifiant libre, source ≠ cible, cible unique RG-13, nom libre)
```

---

## 6. Base de données

`db/01_schema.sql` est la **source de vérité** : 19 tables en 5 domaines, traduction du MLD du dossier (§ 3.2).

| Domaine | Tables |
|---|---|
| Comptes, projets et journal | `utilisateur`, `session`, `projet`, `participation`, `evenement_journal` |
| Structure du schéma | `element_schema`, `table_schema`, `colonne`, `index_schema`, `colonne_index`, `relation` |
| Historique, versions, approbation | `operation`, `version`, `decision` |
| Livraison et reprise de l'existant | `script_sql`, `import_dump` |
| Collaboration en séance | `discussion`, `message`, `prise_de_main` |

### Conventions

- **Identifiants ChartDB** (tables, colonnes, index, relations) : `VARCHAR(25)`, fournis par le navigateur et
  **jamais régénérés** (P3). Ce sont des clés primaires **globales** : un identifiant déjà utilisé est refusé (422),
  sauf celui d'une **table supprimée du même projet**, qui est alors **restaurée** avec ses colonnes et ses index
  (RG-09 précisée : « annuler » une suppression). L'import, lui, exige des identifiants neufs.
- **Autres identifiants** : UUID générés par la base (`gen_random_uuid()`). Dates : `TIMESTAMPTZ`.
- **Suppression logique** (P4) : seule `element_schema` (donc tables et colonnes) porte `date_suppression`. Un index ou
  une relation disparaît du schéma courant avec sa table ou sa colonne. Aucune clé étrangère n'est en
  `ON DELETE CASCADE`, sauf `colonne_index`.
- **Spécialisation** : `table_schema` et `colonne` ont pour clé primaire l'identifiant de `element_schema`.
- **JSONB** pour ce qui garde le format ChartDB (`projet.annexes`, `version.instantane`) ou qui est un contexte
  (`operation.donnees_avant` et `donnees_apres`, `evenement_journal.details`, `import_dump.rapport`).

### Règles portées par la base

`UNIQUE` sur `utilisateur.login` (RG-01), `CHECK` rôle d'un participant (RG-06), type de base (RG-11), clé primaire non
nullable et rang ≥ 1 (RG-12), cardinalités (RG-13), un rang par colonne d'index (RG-14), numéro de séquence unique par
projet (RG-16), règles des versions et décisions (RG-17 à RG-20), index partiel « une seule prise de main en cours »
(RG-28). Les autres règles (RG-10 et nommage, RG-11 pour les types de colonnes, RG-13 sur la cible, P3…) sont
contrôlées par l'API.

### Correspondance ChartDB ↔ tables

| Objet ChartDB | Où il est stocké |
|---|---|
| `DBTable` (`id`, `name`, `schema`, `x`, `y`, `width`, `color`, `comments`, `isView`) | `element_schema` + `table_schema` |
| `DBField` (`id`, `name`, `type.id`, `characterMaximumLength`, `precision`, `scale`, `nullable`, `unique`, `primaryKey`, `increment`, `default`, `collation`, `comments`) | `element_schema` + `colonne` (le rang est la position dans `fields`, à partir de 1) |
| `DBIndex` (`id`, `name`, `unique`, `type`, `isPrimaryKey`, `fieldIds`) | `index_schema` + `colonne_index` (le rang est la position dans `fieldIds`) |
| `DBRelationship` | `relation` (les tables source et cible se déduisent des colonnes) |
| zones, notes, types personnalisés, dépendances | `projet.annexes` (JSONB, format ChartDB) |
| nom du diagramme | `projet.nom` ; `databaseType` ↔ `projet.type_base` |

---

## 7. Le format ChartDB

Les objets échangés sont décrits par des DTO Pydantic dans `schemas/chartdb.py`, avec les noms (en camelCase) du JSON
de ChartDB, via des alias (`primary_key` ↔ `primaryKey`). Les champs inconnus sont **conservés** (`extra="allow"`) :
le serveur renvoie ce qu'il a reçu, sans rien perdre.

Les validations se font avant toute écriture, **dans les mêmes classes pour l'ajout et l'import** :

- `Nom` (tous les noms) : règles de nommage de `schemas/regles.py` (vide, espaces en bordure, caractère de contrôle,
  guillemet, plus de 63 octets : 422) ;
- `DBTable` : règles internes à une table : identifiants uniques (la table et ses colonnes partagent une clé en base),
  deux colonnes de même nom à la casse près (RG-10), clé primaire non nullable (RG-12), index sur des colonnes de leur
  table sans doublon (RG-14). `TableAjout` (ajout) en hérite sans rien ajouter ;
- `Diagramme` (import) : règles entre tables : au moins une table, identifiants uniques, deux tables de même nom à la
  casse près dans un même schéma SQL (RG-10), relations entre deux colonnes distinctes et présentes (RG-13).

Ce qui dépend de la base est contrôlé par le service : nom de table libre dans le projet (RG-10), type de colonne admis
pour le dialecte du projet (RG-11), identifiants déjà utilisés ou à restaurer (P3, RG-09).

Les tailles viennent du dictionnaire de données : nom ≤ 63 caractères, identifiant ≤ 25, type ≤ 30, etc. (liste
complète dans [`CONTRAT_API.md`](CONTRAT_API.md#2-objets-échangés-format-chartdb)).

**RG-10 et schéma SQL :** deux tables d'un même projet ne portent pas le même nom **au sein d'un même schéma SQL**
(`schema` absent et vide sont équivalents), **sans tenir compte de la casse** : `Client` et `client` sont la même table
pour PostgreSQL (noms non protégés) et pour MySQL sous Windows et macOS. Deux tables de même nom dans des schémas
différents sont acceptées.

**Nommage et types (RG-10 et RG-11 précisées) :** un mot réservé de MySQL ou de PostgreSQL, ou un nom hors
`[A-Za-z0-9_]`, est accepté avec un **avertissement** (il devra être protégé par des guillemets à l'export) : le refuser
bloquerait l'import de dumps réels. Un type de colonne absent des listes de ChartDB pour le dialecte du projet est
**refusé à l'ajout** (422) et **signalé à l'import** (avertissement `TYPE_INCONNU`). Détail dans
[`CONTRAT_API.md`](CONTRAT_API.md).

---

## 8. Flux détaillés

### Créer un projet (CU 1.1)

```mermaid
sequenceDiagram
    participant F as Front
    participant R as route POST /api/projets
    participant S as services/projets.py
    participant P as repositories/
    participant DB as PostgreSQL
    F->>R: {nom, description} + JWT
    R->>R: get_current_user (401) puis validation Pydantic (422)
    R->>S: creer_projet(depots, utilisateur, nom, description)
    S->>P: projets.creer (generic, séquence 0)
    P->>DB: INSERT projet
    S->>P: projets.ajouter_participation (concepteur)
    P->>DB: INSERT participation
    S->>P: historique.inscrire_evenement (CREATION_PROJET)
    P->>DB: INSERT evenement_journal
    S-->>R: le projet créé
    R->>DB: COMMIT (une seule fois)
    R-->>F: 201 {id_projet, nom, description, type_base, numero_sequence}
```

### Ajouter une table (CU 2.1)

```mermaid
sequenceDiagram
    participant F as Front
    participant R as route POST …/tables
    participant S as services/tables.py
    participant DB as PostgreSQL
    F->>R: DBTable + JWT
    R->>DB: dépendance : SELECT projet FOR UPDATE, rôle de concepteur (401, 404, 403)
    R->>R: validation Pydantic de la table (422)
    R->>S: ajouter_table(db, projet, utilisateur, table)
    S->>DB: nom libre (casse ignorée) ? type admis ? identifiants libres ou table à restaurer ? (422)
    alt nouvelle table
        S->>DB: INSERT element_schema, table_schema, colonne, index_schema, colonne_index
    else identifiant d'une table supprimée du même projet (restauration)
        S->>DB: UPDATE element_schema (date_suppression vidée), table_schema, colonnes reprises
        S->>DB: INSERT colonnes nouvelles ; index du corps à la place des anciens
    end
    S->>DB: UPDATE projet (numero_sequence + 1), INSERT operation (ajout)
    R->>DB: COMMIT
    R-->>F: 201 {table, numero_sequence, avertissement, avertissements, restauree}
```

Aucun événement n'est écrit dans le journal d'activité pour un ajout : l'opération (`operation`) suffit.

### Supprimer une table en deux appels (CU 2.3)

```mermaid
sequenceDiagram
    participant F as Front
    participant R as route DELETE …/tables/{id_table}
    participant S as services/tables.py
    participant DB as PostgreSQL
    F->>R: DELETE (sans confirmation)
    R->>S: supprimer_table(…, confirme_suppression=false)
    S->>DB: table existante ? clés étrangères et index liés ?
    S-->>F: 409 {CONFIRMATION_REQUISE, cles_etrangeres, index} (rien n'est écrit)
    F->>R: DELETE ?confirme_suppression=true
    S->>DB: UPDATE element_schema SET date_suppression (table et colonnes)
    S->>DB: UPDATE projet (séquence + 1), INSERT operation (suppression, état avant)
    R->>DB: COMMIT
    R-->>F: 200 {id_table, numero_sequence}
```

Le premier appel n'écrit rien et prévient le concepteur de ce que la suppression touche. La confirmation est exigée à
chaque suppression, même sans lien (diagramme du dossier, fig. 34). L'**état avant** de la table, au format ChartDB,
est conservé dans `operation.donnees_avant` : il permet de la restituer dans l'historique.

### Modifier une table (CU 2.2)

```mermaid
sequenceDiagram
    participant F as Front
    participant R as route PATCH …/tables/{id_table}
    participant S as services/modification_table.py
    participant DB as PostgreSQL
    F->>R: PATCH {nature, …} (un seul changement ; ?confirme_suppression pour une colonne liée)
    R->>DB: SELECT projet FOR UPDATE, droits de concepteur (403)
    R->>R: forme du changement (422)
    R->>S: modifier_table(…)
    S->>DB: table active ? colonne active ? (404)
    S->>DB: état avant, noms (RG-10), types (RG-11), clé primaire (RG-12), liens (409)
    S->>DB: UPDATE table_schema / colonne / element_schema (une seule écriture métier)
    S->>DB: UPDATE projet (séquence + 1), INSERT operation (modification, état avant et après)
    R->>DB: COMMIT
    R-->>F: 200 {table, numero_sequence, avertissements, avertissement}
```

Le champ `nature` choisit l'un des six changements ; une modification de plusieurs propriétés est donc plusieurs
requêtes, donc plusieurs opérations (RG-16). L'**état après** est relu en base sous verrou, pas pris dans la requête
(P2) : deux concepteurs qui changent des propriétés différentes d'une même colonne gardent chacun leur changement.
Tous les contrôles précèdent l'écriture. Un index qui porte une colonne supprimée disparaît avec elle de l'état
renvoyé et historisé, sans que sa ligne soit modifiée (comme en CU 2.3).

### Relier deux tables par une clé étrangère (CU 2.4)

```mermaid
sequenceDiagram
    participant F as Front
    participant R as route POST …/relations
    participant S as services/relations.py
    participant DB as PostgreSQL
    F->>R: DBRelationship + JWT
    R->>DB: dépendance projet_modifiable : SELECT projet FOR UPDATE, rôle de concepteur (401, 404, 403)
    R->>R: validation Pydantic de la relation (422)
    R->>S: ajouter_relation(db, projet, utilisateur, relation)
    S->>DB: tables et colonnes actives du projet, relues avec leur type, clé primaire, unicité (422)
    S->>DB: identifiant libre (P3) ? source ≠ cible ? cible unique ? nom libre (RG-10) ? (422)
    S->>DB: relation en double ? puis avertissements (types, double, réflexive)
    S->>DB: INSERT relation
    S->>DB: UPDATE projet (numero_sequence + 1), INSERT operation (ajout, cible relation)
    R->>DB: COMMIT
    R-->>F: 201 {relation, numero_sequence, avertissements}
```

La source est la colonne qui porte la clé étrangère (côté many), la cible la colonne référencée (RG-13) : l'éditeur
retourne la relation avant l'envoi si besoin, le serveur n'inverse rien. Types, clé primaire et unicité sont relus dans la
base sous verrou (P2), pas pris dans le corps. La prise de main (RG-29) est contrôlée par
`projet_modifiable`. Les avertissements ne bloquent pas : la relation est créée.

### Importer un dump (CU 1.5)

Le dump est analysé **dans le navigateur** par le module d'import SQL de ChartDB. Le serveur ne reçoit **jamais** le
fichier : il reçoit le diagramme obtenu, les caractéristiques du fichier (nom, dialecte, taille) et le rapport des
instructions non reprises (ligne, type, raison, **jamais** le texte, RG-24). Dans une seule transaction, il supprime
logiquement l'ancien schéma si le remplacement est confirmé, enregistre le nouveau, fixe le dialecte du projet,
écrit l'opération `import`, la trace `import_dump` et un événement `IMPORT`. **L'import ne crée pas de version** : le
responsable en crée une nommée ensuite (CU 3.1).

### Ouvrir un projet (CU 1.6)

Lecture seule, sans verrou. `reconstituer_diagramme` recompose le diagramme ChartDB à partir de l'état courant :
tables et colonnes dans l'ordre du rang, index, relations dont les deux tables sont visibles, annexes. Les éléments
supprimés logiquement ne sont pas renvoyés.

---

## 9. Gestion des erreurs

Corps d'erreur : `{"detail": …}`.

| Cas | Code | `detail` |
|---|---|---|
| Non identifié | 401 | texte |
| Pas de droit | 403 | texte |
| Projet ou table introuvable | 404 | texte |
| Confirmation requise (import, suppression) | 409 | objet `{"code": "CONFIRMATION_REQUISE", …}` ; rien n'est modifié |
| Fichier trop volumineux (import) | 413 | texte |
| Validation du corps (Pydantic) | 422 | **liste** `[{type, loc, msg, input}]` |
| Règle métier (nom pris, identifiant déjà utilisé, valeur refusée par la base) | 422 | texte |
| Erreur technique en base | 500 | transaction annulée |
| Base injoignable | 503 | uniquement sur `/api/health` ; les autres routes répondent 500 |

---

## 10. Limites connues et évolutions prévues

| Sujet | État |
|---|---|
| Authentification | Réalisée (CU 0.1 à 0.3). Pas de mot de passe oublié (aucun e-mail), pas de limite du nombre d'inscriptions, connexions expirées jamais purgées. |
| Temps réel | Modifications du schéma, connectés et invitations diffusés ; présence, déplacements et curseurs relayés ; changements de rôles et retraits annoncés. Prise de main annoncée. Une seule instance du serveur. |
| Ordre des annonces de rôles | Deux changements presque simultanés sur la même personne peuvent être annoncés dans l'ordre inverse de leur validation : seule la copie de la séance serait fausse, jusqu'au prochain changement ou à la reconnexion ; la base et les routes restent justes. |
| Retrait d'un participant | Une requête de la personne déjà passée aux contrôles peut se terminer. La fermeture partant après la réponse, une personne réinvitée et reconnectée entre les deux pourrait recevoir un 4403 ; la reconnexion suivante est acceptée. Le dernier message est perdu si le serveur s'arrête. |
| Nom d'un auteur retiré (RG-07) | Les contributions restent, mais aucune route ne donne le login d'une personne retirée, sauf dans les messages des discussions. |
| Prise de main | Les 30 s partent quand le serveur voit la connexion se fermer : après une coupure réseau brutale, il ne la voit qu'à l'échec du ping d'uvicorn (20 s d'intervalle, 20 s d'attente). |
| Vérification de la cohérence (CU 2.5) | Chaque appel relit tout le schéma, sans cache. « Colonne orpheline » suit le dossier V1.6 (§ 4.16.4) : toute colonne sans clé, relation ni index est signalée, même un simple libellé. |
| Modification d'une relation | `PUT …/relations/{id_relation}` change le nom et les cardinalités, pas les colonnes reliées (dossier V1.6, § 4.14). |
| Suppression d'une relation | `DELETE …/relations/{id_relation}` retire la ligne `relation` (pas de date de suppression sur cette table) ; l'état avant reste dans l'opération (dossier V1.6, § 4.15). |
| Compatibilité de types (RG-13) | Le dossier ne la définit pas : familles de types dans `schemas/regles.py` (`FAMILLES_TYPES`), seul endroit à modifier. |
| Cible d'une relation | Colonne `unique` ou clé primaire simple ; une clé primaire composite ou un index unique mono-colonne ne comptent pas. |
| Relations et index à la suppression d'une table | Non traités : ils disparaissent du schéma avec leur table (à confirmer avec CU 2.4 et 2.5). |
| Index d'une colonne supprimée (CU 2.2) | Masqué dans la réponse et l'historique de `PATCH`, mais `GET /api/projets/{id}` et le 409 de CU 2.3 le montrent encore (leurs fonctions n'ont pas été modifiées). |
| Versions | Création d'une version nommée (CU 3.1), liste et consultation (CU 3.2), soumission (CU 3.4), décision (CU 3.5) réalisées. Comparaison : dans le navigateur (CU 3.3). Si le dernier relecteur perd son rôle, une version en attente le reste jusqu'à ce que le responsable en nomme un autre. Une soumission n'est signalée qu'aux relecteurs connectés à la séance ; les autres la voient dans la liste. |
| Scripts SQL (CU 3.6 et 3.7) | En MySQL, une clé composite de textes très longs peut encore dépasser 3072 octets une fois additionnée aux autres types ; un type composite PostgreSQL qui en contient un autre suppose l'ordre alphabétique. La CI n'exécute les scripts que dans PostgreSQL. |
| Modèles ORM | Tous les services utilisent les modèles (DRAFTDB-130). Aucune relation (`relationship()`) n'est encore déclarée : elles s'ajoutent quand un service en a besoin. Les tests préparent encore leurs données en SQL direct (`text()`), ce qui est voulu : ils vérifient la base indépendamment du code testé. |
| Doublons | `importer.py` et `tables.py` traduisent chacun les lignes de `construire_lignes` (clés `id`, `projet`, `x`, `y`…) vers les attributs des modèles ; les clés ChartDB d'une relation sont écrites dans `lecture._relations` et `tables._liens_de_la_table` (d'où le `pylint: disable=duplicate-code` de `tables.py`). À factoriser dans un commit `[REFACTOR]`. |
| Coût de l'état avant | `supprimer_table` relit tout le diagramme du projet pour en extraire une table : simple, mais à optimiser si les schémas grossissent. |
| Intégration continue | GitHub Actions : linters, `pytest` et tests e2e à chaque PR (`ci.yml`), release à chaque tag `v*` (`release.yml`). Pas encore de déploiement automatique. |

---

## Tests

1159 tests (au 31/12/2026), en deux familles :

- **Sans base** : validation des objets ChartDB (`tests/test_import_diagramme.py`, `tests/test_table_ajout.py`),
  traduction en lignes de tables, route de santé avec une session factice.
- **D'intégration** (marqueur `integration`) : contre la vraie base PostgreSQL du `docker-compose` (`test_import.py`,
  `test_ouverture.py`, `test_creation_projet.py`, `test_ajout_table.py`, `test_modification_table.py`, `test_suppression_table.py`,
  `test_ajout_relation.py`, `test_modeles.py` pour la concordance des modèles ORM avec la base…). Ils sont **sautés**
  si la base n'est pas joignable.

### Isolation

La fixture `db_session` ouvre une connexion, démarre une transaction, donne une session qui s'y rattache (`savepoint`) et
**annule tout à la fin** : aucun test ne laisse de donnée. Les identifiants ChartDB étant des clés primaires globales,
`i("nom")` les suffixe d'un code aléatoire propre à chaque exécution pour éviter toute collision avec des données déjà
présentes.

### Fixtures (`tests/conftest.py`)

`client` (session factice, sans base), `client_db` (vraie session), `db_session`, `monde` (trois utilisateurs : responsable
et concepteur, relecteur, étranger ; plus un projet), `en_tete(id)` (en-tête `Authorization`, JWT signé avec le secret des tests).

### Pièges connus

- La requête a **sa propre session** (comme en production), dans un SAVEPOINT de la transaction du test : elle voit les
  données préparées par la fixture, et son `rollback()` n'annule que ce qu'elle a écrit. Pour compter les validations,
  patcher `AsyncSession.commit` sur la classe, pas sur `db_session`.
- Les tests ne doivent pas dépendre du contenu de la base (seed, essais manuels) : tout filtre porte sur le projet ou
  les identifiants du test.
- Chaque test d'une règle « rien n'est écrit en cas d'erreur » doit pouvoir **échouer** : vérifier en cassant volontairement
  le code (par exemple un `commit()` en trop au milieu des écritures, qui validerait une écriture que la suite annule).

### Tests de bout en bout (`e2e/`)

Troisième niveau, au-dessus des deux familles précédentes : l'API est testée **de l'extérieur**.

| | Tests `tests/` | Tests `e2e/` |
|---|---|---|
| Serveur | en mémoire (`httpx.AsyncClient`) | vrai `uvicorn`, appelé en HTTP (`httpx`) |
| Base | transaction annulée | base jetable (`docker-compose.e2e.yml`), écritures réellement validées |
| Attendus | contrat du code (`docs/CONTRAT_API.md`) | **dossiers de CU et cahiers de recette** |
| Code de l'app | importé | **jamais importé** |
| Lancement | `uv run pytest` | `uv run pytest e2e` (ou `uv run task e2e:api`), jamais inclus dans `uv run pytest` |

- **Socle** (`e2e/conftest.py`) : démarre le serveur (port 8001) si `E2E_BASE_URL` n'est pas fourni ; fixture `projet` (un
  projet neuf par test, avec `responsable`, `concepteur2`, `relecteur`, `etranger` et un identifiant `inconnu`) ; fixture
  `base` (SQL direct, pour préparer ce qu'aucune route ne crée encore et pour vérifier les écritures) ; fixture `i`
  (identifiants ChartDB de 25 caractères propres au test). Les objets ChartDB et les appels de préparation sont dans
  `e2e/donnees.py`.
- **Isolation** : pas de rollback ; chaque test travaille sur son propre projet et ses propres identifiants.
- **Conventions vérifiées à la collecte** : marqueur `@pytest.mark.cu("x.y")`, nom `test_tNN_…` (numéro du test dans le
  cahier de recette) ou `test_extra_…` (cas absent du cahier), docstring dont la première ligne est l'intitulé.
- **Écart dossier / code** : le test garde l'attendu du dossier et porte
  `@pytest.mark.xfail(reason="Écart dossier/code : …", strict=True)`. Si le code est corrigé, le test passe en XPASS, ce
  qui fait échouer la session : retirer alors le marqueur.
- **Pas de faux vert** : avec `E2E_REQUIRED=1` (job CI `e2e-api`), un serveur ou une base injoignable fait échouer la
  session ; en local, les tests sont sautés.
- **Rapport** : `e2e/resultats_recette.md` (un tableau par CU puis le bilan général au format des cahiers : xfail compté
  KO, tests non automatisables en « Manuel ») et `e2e/junit.xml` (`--junitxml`), publiés en artefacts par la CI.
- **Base arrêtée** : `e2e/test_cu_0_0_sante_base_arretee.py` démarre son propre serveur avec une base injoignable (503 sur
  `/api/health`, 500 ailleurs, dossier § 5.6.3). Avec asyncpg, « connexion refusée » est une `OSError` et non une erreur
  SQLAlchemy : la route de santé attrape les deux.
- **Ajouter un CU** : un fichier `e2e/test_cu_x_y_<sujet>.py` dont la docstring commence par « CU x.y · Titre » ; rien à
  changer dans le socle.

---

## Conventions de code

- Trois niveaux (route, service, schéma). Pas de SQL dans une route.
- Domaine et commentaires **en français** (`projet`, `table`, `colonne`, `participation`), avec la référence de la règle
  appliquée : `RG-10`, `P3`, `EX-05`…
- Valeurs SQL toujours en **paramètres nommés**.
- Une écriture = une transaction, validée une seule fois par `get_session_async` ; ni route ni service n'appelle `commit()`.
- Une route documente ses codes de retour (`responses={…}`) pour que Swagger soit complet.
- Pas de refactor hors ticket ; un refactor important se fait dans un commit à part, préfixé `[REFACTOR]`.
- Toute nouvelle route met à jour [`CONTRAT_API.md`](CONTRAT_API.md) et [`API.md`](API.md).

### Principes de conception (dossier, § 1.6) et où ils sont appliqués

| Principe | Application dans le code |
|---|---|
| **P1** Brancher plutôt que réécrire : format JSON de ChartDB | `schemas/chartdb.py`, `lecture.reconstituer_diagramme` |
| **P2** Le serveur fait foi | `acces.py`, validations avant écriture, numéros de séquence calculés sous verrou |
| **P3** Identifiants stables | Identifiant refusé s'il est déjà utilisé, sauf restauration d'une table supprimée du même projet (`tables._restauration`, `tables._restaurer`) |
| **P4** Rien ne s'efface | `date_suppression`, `operation` avec l'état avant et après |
| **P5** Un schéma neutre | `projet.type_base = 'generic'` tant qu'aucun dump n'a été importé |
| **P6** Aucune donnée chez un tiers | Le dump n'est jamais reçu ni conservé ; le rapport ne contient pas le texte des instructions |
