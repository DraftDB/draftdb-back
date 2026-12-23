# Dossier d'architecture et de conception : modifications pour le refactor (repository, asynchrone)

Ce document liste, section par section, les changements à reporter dans le dossier (Overleaf) pour qu'il décrive le code
des trois PR de refactor : socle asynchrone (`feature/async-socle`), couche repository (`feature/couche-repository`) et
passage en asynchrone (`feature/passage-async`). Ce refactor n'a pas de ticket Jira : aucune règle de gestion ni aucune
route ne change, seule l'organisation du code change. Les pages citées sont celles du PDF **V1.3** du dépôt
(`docs/DraftDB_Dossier_Architecture_Conception_V1.3.pdf`, pied de page « x / 83 ») ; les tests e2e citent déjà la V1.5 :
retrouver les mêmes passages dans la version en cours.

Le dossier fait foi (`CLAUDE.md`, règle 5) : ces changements **contredisent** le § 5.3 (trois niveaux, « SQL direct »,
psycopg 3). Ils sont à faire valider par l'équipe avant d'être reportés. Une fois le dossier mis à jour, ce fichier peut
être supprimé du dépôt.

---

## 1. § 5.3 Architecture du serveur (p. 77)

**Remplacer** « Le serveur est une application FastAPI (Python) en trois niveaux : des routes qui reçoivent les requêtes,
des services qui portent la logique métier, et l'accès à la base PostgreSQL 16. »

**par**

> Le serveur est une application FastAPI (Python) **asynchrone**, en quatre niveaux : des routes qui reçoivent les
> requêtes, des services qui portent la logique métier, des dépôts (*repositories*) qui portent la persistance, et la
> base PostgreSQL 16. Seuls les dépôts écrivent des requêtes ; un service ne connaît ni la session ni SQLAlchemy.

Mettre à jour le schéma de la figure : ajouter la boîte « dépôts » entre les services et PostgreSQL. « Les routes
appellent les services, qui lisent et écrivent dans PostgreSQL » devient « Les routes appellent les services, qui
passent par les dépôts pour lire et écrire dans PostgreSQL ».

## 2. § 5.3.1 Choix techniques (p. 77)

**Remplacer** la puce « Accès à la base : SQLAlchemy 2 et psycopg 3, en SQL direct. Aucun modèle objet pour l'instant […] »

**par**

> • Accès à la base : SQLAlchemy 2 **asynchrone** et le pilote **asyncpg**, avec des modèles ORM (un par table, DRAFTDB-130).
> Le schéma reste défini par `db/01_schema.sql` : l'API utilise ces tables et ne les crée pas (ni `create_all()`, ni
> Alembic). Le serveur est asynchrone de bout en bout (`async def` et `await`) : pendant qu'une requête attend la base,
> les autres sont traitées. Une session est ouverte par requête et ne valide jamais toute seule (§ 5.1.1).

Ajouter une puce :

> • Persistance : un dépôt par domaine (projets, schéma, colonnes, relations, historique, versions, imports,
> utilisateurs), regroupés dans un objet `Depots` fourni à chaque route par injection de dépendance. Les dépôts renvoient
> des valeurs simples (dictionnaires, listes, nombres) et ne lèvent jamais d'erreur HTTP.

## 3. § 5.3.2 Organisation du code (p. 78-79)

Ajouter, après `services/`, le dossier `app/repositories/` :

| Fichier | Rôle |
|---|---|
| `app/repositories/depots.py` | `Depots` (tous les dépôts d'une requête, sur la même session, avec `rollback()` ; plus de `commit()`) et son injection |
| `app/repositories/erreurs.py` | Erreurs de la base vues par les services (`ValeurRefusee`, `ContrainteViolee`, `ErreurBase`) |
| `app/repositories/projets.py`, `schema.py`, `colonnes.py`, `relations.py`, `historique.py`, `versions.py`, `imports.py`, `utilisateurs.py` | Un dépôt par domaine |

Mettre à jour `app/database.py` : « moteur asynchrone (dépendance FastAPI de portée lifespan : créé au démarrage, fermé
à l'arrêt), une session par requête, validée à la fin de la route et annulée sur erreur ».

## 4. § 5.2 Services fonctionnels (tableaux des méthodes, p. 74-77)

Dans les colonnes « Entrées », remplacer `db` par `depots` (les services reçoivent les dépôts, plus la session), et noter
que toutes les méthodes sont des coroutines (`async`). `inscrire_operation` et l'écriture au journal ne sont plus dans
`ecritures.py` mais dans le dépôt de l'historique. Les noms `_verifier_nom_libre`, `_restauration`, `_restaurer`,
`liens_de_la_table` (ex-`_liens_de_la_table`) et `verifier_types` (ex-`_verifier_types`) sont inchangés ou rendus publics.

## 5. § 5.1.1 Transactions (une transaction par requête)

**Écart à signaler : le `commit` quitte la route.** Le dossier fait appeler `db.commit()` par la route, une fois, à la
fin. Sur demande de la relecture, il est maintenant dans la dépendance de session (`get_session_async`, déclarée avec
`scope="function"`) : elle valide une seule fois, juste après la route et avant l'envoi de la réponse, et annule si la
route s'arrête sur une erreur (y compris un refus 403, 404, 409 ou 422). Supprimer `db.commit()` des exemples de routes ;
le principe (une session par requête, tout ou rien, un seul `commit`) ne change pas. L'import ne valide plus lui-même sa
transaction. Conséquence : une route de lecture (GET) valide aussi, sans effet quand elle n'a rien écrit.

## 6. § 5.6.2 Tests

Remplacer le nombre de tests automatiques par **498 tests** `pytest` (sur une vraie base, dans une transaction annulée) et
**134 tests de bout en bout** (132 + 2 sur la base arrêtée), dont 4 sautés (manuels). Les tests sont asynchrones
(`httpx.AsyncClient`). Ajouter : un test d'architecture (`tests/test_architecture.py`) qui échoue si un service ou une
route importe SQLAlchemy.

## 7. § 5.6.3 Limites (p. 82)

La puce « Base arrêtée : seule la route de santé répond 503 ; les autres routes répondent 500 » reste vraie. La
préciser : « vérifié par les tests de bout en bout (`test_cu_0_0_sante_base_arretee.py`) ».

## 8. § 5.7 Précisions sur les règles de gestion (p. 82)

**Remplacer la ligne n° 1** : « La couche d'accès à la base est SQLAlchemy 2 et psycopg 3, en SQL direct »
**par** « La couche d'accès à la base est SQLAlchemy 2 asynchrone et asyncpg, avec des modèles ORM, derrière une couche de
dépôts ».

**Ajouter** :

| N° | Règle ou section | Précision apportée par l'implémentation |
|---|---|---|
| 12 | § 5.1 (erreurs 422), tableau des erreurs | Une valeur refusée par la base (caractère NUL, texte trop long…) donne un 422 avec annulation de la transaction, jamais un 500. Avec asyncpg, la base reçoit la valeur et la refuse : le serveur range ces refus (SQLSTATE de classe 22) parmi les erreurs de valeur, comme avec psycopg. |
| 13 | § 5.6.3 | Base arrêtée : la route de santé attrape aussi l'erreur de connexion brute d'asyncpg (`OSError`) et répond 503 ; les autres routes répondent 500. |

## 9. Points à faire valider par l'équipe

1. Le passage de « trois niveaux » à « quatre niveaux » et l'abandon de « SQL direct » (déjà abandonné par l'ORM de
   DRAFTDB-130, jamais reporté dans le dossier : la V1.3 dit encore « aucun modèle objet »).
2. Le choix d'asyncpg plutôt que psycopg 3 en mode asynchrone (plus rapide, mais les erreurs de valeur sont traduites
   par le serveur, voir la précision n° 12). psycopg 3 reste utilisé par les tests (inspection du schéma) et les e2e.
