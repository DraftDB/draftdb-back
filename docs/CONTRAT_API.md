# Contrat de l'API DraftDB

Contrat entre le **front** (éditeur ChartDB adapté) et le **back** (ce dépôt) : pour chaque route, ce que le front
envoie, ce que le serveur renvoie, et dans quels cas il refuse. **Les exemples sont de vraies réponses du serveur**
(sprint 1 au 22/11/2026 ; routes des versions au 15/12/2026 ; routes des CU 1.3 et 1.4 au 29/12/2026 ; prise de main, modification d'une relation et cohérence au 30/12/2026 ; soumission et décision d'une version au 31/12/2026).

Source : dossier de conception V1.2, chapitre 5.1, complété par ce qui a été réalisé ; pour le CU 1.3, les documents
« CU 1.3 V2.1 » (§ 4.3) et « CU 1.2 à 1.4, ajouts au chapitre 05 » (§ 5.1.10 et 5.1.11) ; pour le CU 1.4, le § 4.4 et le § 5.1.12. Les écarts avec le dossier sont
listés au [§ 5](#5-écarts-et-choix-par-rapport-au-dossier). Toute modification de ce contrat se discute avec le
développeur du front **avant** d'être codée.

Voir aussi : [`API.md`](API.md) (vue d'ensemble) et [`ARCHITECTURE.md`](ARCHITECTURE.md) (comment c'est construit).

| Route | Cas d'utilisation | Droits |
|---|---|---|
| [`GET /api/health`](#31-get-apihealth) | — | public |
| `/api/auth/inscription`, `/connexion`, `/rafraichir`, `/deconnexion`, `/mot-de-passe` ([§ 3.12](#312-comptes-et-connexion-cu-01-à-03)) | CU 0.1 à 0.3 | public, sauf le mot de passe |
| [`GET /api/projets`](#313-get-apiprojets-cu-02) | CU 0.2 | utilisateur identifié |
| [`POST /api/projets`](#32-post-apiprojets-cu-11) | CU 1.1 | utilisateur identifié |
| [`GET /api/projets/{id_projet}`](#33-get-apiprojetsid_projet-cu-16) | CU 1.6 | participant |
| [`POST /api/projets/{id_projet}/import`](#34-post-apiprojetsid_projetimport-cu-15) | CU 1.5 | responsable |
| [`POST /api/projets/{id_projet}/tables`](#35-post-apiprojetsid_projettables-cu-21) | CU 2.1 | concepteur |
| [`PATCH /api/projets/{id_projet}/tables/{id_table}`](#37-patch-apiprojetsid_projettablesid_table-cu-22) | CU 2.2 | concepteur |
| [`DELETE /api/projets/{id_projet}/tables/{id_table}`](#36-delete-apiprojetsid_projettablesid_table-cu-23) | CU 2.3 | concepteur |
| [`POST /api/projets/{id_projet}/relations`](#37-post-apiprojetsid_projetrelations-cu-24) | CU 2.4 | concepteur |
| [`DELETE /api/projets/{id_projet}/relations/{id_relation}`](#38-delete-apiprojetsid_projetrelationsid_relation-suite-du-cu-24) | suite du CU 2.4 | concepteur |
| [`PUT /api/projets/{id_projet}/relations/{id_relation}`](#322-put-apiprojetsid_projetrelationsid_relation-suite-du-cu-24) | suite du CU 2.4 | concepteur |
| [`GET /api/projets/{id_projet}/coherence`](#323-get-apiprojetsid_projetcoherence-cu-25) | CU 2.5 | participant |
| [`POST /api/projets/{id_projet}/versions`](#39-post-apiprojetsid_projetversions-cu-31) | CU 3.1 | responsable |
| [`POST /api/projets/{id_projet}/scripts/creation`](#324-post-apiprojetsid_projetscriptscreation-cu-37) | CU 3.7 | responsable |
| [`POST /api/projets/{id_projet}/scripts/migration`](#327-post-apiprojetsid_projetscriptsmigration-cu-36) | CU 3.6 | responsable |
| [`GET /api/projets/{id_projet}/versions`](#310-get-apiprojetsid_projetversions-cu-32) | CU 3.2 | participant |
| [`GET /api/projets/{id_projet}/versions/{id_version}`](#311-get-apiprojetsid_projetversionsid_version-cu-32) | CU 3.2 | participant |
| [`POST /api/projets/{id_projet}/versions/{id_version}/soumission`](#325-post-apiprojetsid_projetversionsid_versionsoumission-cu-34) | CU 3.4 | concepteur |
| [`POST /api/projets/{id_projet}/versions/{id_version}/decision`](#326-post-apiprojetsid_projetversionsid_versiondecision-cu-35) | CU 3.5 | relecteur |
| [`PATCH /api/projets/{id_projet}/participants/{id_utilisateur}`](#318-patch-apiprojetsid_projetparticipantsid_utilisateur-cu-13) | CU 1.3 | responsable |
| [`PUT /api/projets/{id_projet}/responsable`](#319-put-apiprojetsid_projetresponsable-cu-13) | CU 1.3 | responsable |
| [`DELETE /api/projets/{id_projet}/participants/{id_utilisateur}`](#320-delete-apiprojetsid_projetparticipantsid_utilisateur-cu-14) | CU 1.4 | responsable |
| [`/api/projets/{id_projet}/main…`](#321-prise-de-main-cu-26-et-27) (5 routes) | CU 2.6 et 2.7 | voir § 3.21 |
| [`GET` et `POST /api/projets/{id_projet}/discussions`](#328-ouvrir-et-lister-les-discussions-cu-28) | CU 2.8 | participant |
| [`POST /api/projets/{id_projet}/discussions/{id_discussion}/messages`](#329-répondre-dans-une-discussion-cu-29) | CU 2.9 | participant |
| [`POST /api/projets/{id_projet}/discussions/{id_discussion}/cloture`](#330-clôturer-une-discussion-cu-210) | CU 2.10 | participant |
| [`GET /api/projets/{id_projet}/discussions?id_version=…`](#330-clôturer-une-discussion-cu-210) | CU 3.2 (EX-13) | participant |
| [`POST /api/projets/{id_projet}/discussions/{id_discussion}/reouverture`](#331-rouvrir-une-discussion-cu-211) | CU 2.11 | participant |

---

## 1. Conventions

| Sujet | Règle |
|---|---|
| Préfixe | `/api` pour toutes les routes, Swagger compris (`/api/docs`, `/api/redoc`, `/api/openapi.json`) |
| Format | JSON, UTF-8. Les objets du schéma suivent le **format ChartDB** (noms en camelCase : `primaryKey`, `fieldIds`…) |
| Identification | En-tête **`Authorization: Bearer <JWT>`** (voir § 3.12). Absent, mal signé ou expiré : **401** avec `WWW-Authenticate: Bearer` |
| Identifiants du schéma | Identifiants ChartDB (table, colonne, index, relation) : chaîne de **25 caractères au plus**, fournie par le navigateur, **jamais régénérée** par le serveur. Un identifiant déjà utilisé est refusé, sauf pour **restaurer** une table supprimée du même projet (RG-09 précisée, voir l'ajout d'une table) |
| Noms et types | Voir « Règles de nommage » et « Types de colonnes » au § 2 (RG-10 et RG-11 précisées) |
| Autres identifiants | UUID (projet, import, utilisateur) |
| Dates | Dans le diagramme renvoyé, `createdAt` et `updatedAt` sont des **millisecondes depuis 1970** (comme ChartDB) |
| Droits | Vérifiés côté serveur à chaque requête. Un utilisateur qui ne participe pas au projet reçoit **403** |
| Ordre des contrôles | **401, puis 403, puis 404 / 422 / 409.** Une route qui écrit n'écrit **rien** en cas d'erreur |
| Transactions | Une requête qui écrit est « tout ou rien » |

### Format des erreurs

```json
{ "detail": "…" }
```

`detail` est :
- un **texte** pour 401, 403, 404, 413 et les erreurs métier en 422 ;
- une **liste** pour une erreur de validation du corps ou des paramètres (422), au format Pydantic :
  `[{"type", "loc", "msg", "input"}]`, où `loc` indique le champ fautif (par exemple `["body", "fields", 0, "type"]`) ;
- un **objet** pour une demande de confirmation (409).

### Confirmation (409)

Quand une action destructrice demande une confirmation, la route répond **409** sans rien modifier, avec
`{"detail": {"code": "CONFIRMATION_REQUISE", …}}`. Le front demande confirmation à l'utilisateur, puis **renvoie la même
requête** avec le paramètre de confirmation (`confirme_remplacement` pour l'import, `confirme_suppression` pour la
suppression d'une table ou d'une colonne, dans la requête ; `confirme_transmission` pour la transmission du rôle de
responsable, dans le corps). Le serveur impose cette confirmation : elle ne dépend pas du comportement du front.

### Codes de retour

| Code | Signification |
|---|---|
| 200 | Succès (lecture, modification, suppression) |
| 201 | Création faite |
| 401 | Utilisateur non identifié |
| 403 | L'utilisateur n'a pas le droit |
| 404 | Projet, table ou colonne introuvable (sauf pour une relation : table ou colonne absente = 422) |
| 409 | Confirmation requise, ou état du projet incompatible (une autre personne a la main, par exemple) : rien n'est modifié |
| 413 | Fichier déclaré trop volumineux (import) |
| 422 | Requête invalide ou règle de gestion violée : rien n'est créé |
| 500 | Erreur technique : tout est annulé, l'état précédent est intact |
| 503 | Base injoignable, **uniquement** sur `/api/health` |

---

## 2. Objets échangés (format ChartDB)

Les champs inconnus de ChartDB (par exemple `createdAt`) sont **acceptés et conservés** à la réception.

### Règles de nommage (RG-10 précisée)

Elles s'appliquent à l'ajout d'une table **et** à l'import (cahier des charges, § 3.3.1.4).

| Niveau | Cas |
|---|---|
| **Refus (422)** | nom vide ou fait d'espaces ; espace au début ou à la fin ; caractère de contrôle (tabulation, NUL…) ; guillemet droit `"` ou accent grave `` ` `` ; plus de **63 octets** en UTF-8 (limite de PostgreSQL : un `é` compte 2 octets) |
| **Refus (422)** | deux tables d'un même schéma SQL, ou deux colonnes d'une même table, portant le même nom **sans tenir compte de la casse** (`Client` et `client`) |
| **Avertissement** `NOM_RESERVE` | nom de table ou de colonne qui est un mot réservé de MySQL 8.4 ou de PostgreSQL 16 (`select`, `user`, `order`…) : il devra être protégé par des guillemets dans les scripts |
| **Avertissement** `NOM_A_PROTEGER` | nom de table ou de colonne hors `[A-Za-z0-9_]` ou commençant par un chiffre (`Nom client`, `café`, `1ere`) |

Les mots réservés ne sont pas refusés : des noms comme `user` ou `order` sont courants dans les dumps réels (EX-14).
Les listes sont dans `app/schemas/mots_reserves.py`, avec leur source.

### Types de colonnes (RG-11 précisée)

`type.id` est comparé **sans tenir compte de la casse** aux types de ChartDB v1.20.1 :

| Dialecte du projet | Types admis |
|---|---|
| `generic` | types génériques de ChartDB (`int`, `varchar`, `text`, `boolean`, `date`, `timestamp`, `decimal`, `uuid`, `json`…) et les synonymes communs `integer`, `bool` |
| `mysql` | les précédents et les types MySQL de ChartDB (`tinyint`, `mediumtext`, `year`…) |
| `postgresql` | les types génériques et les types PostgreSQL de ChartDB (`jsonb`, `serial`, `timestamptz`…) avec leurs synonymes (`character varying`, `int4`…) |
| tous | les types personnalisés du projet (`customTypes` de ChartDB, conservés dans `projet.annexes`) |

À l'ajout d'une table, un type non admis donne un **422**. À l'import, il donne un avertissement `TYPE_INCONNU` sans
bloquer l'import. La liste complète est dans `app/schemas/types_colonnes.py`.

### `DBTable`

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `id` | texte | oui | 1 à 25 caractères |
| `name` | texte | oui | 63 caractères et 63 octets au plus, règles de nommage ci-dessus |
| `schema` | texte | non | schéma SQL, 63 caractères au plus |
| `x`, `y` | nombre | non (0) | entre -999999,99 et 999999,99 |
| `width` | nombre | non | idem |
| `color` | texte | non | 7 caractères au plus (`#8eb7ff`) |
| `comments` | texte | non | |
| `isView` | booléen | non (`false`) | vue plutôt que table |
| `fields` | liste de `DBField` | non (`[]`) | l'ordre devient le **rang** des colonnes (à partir de 1) |
| `indexes` | liste de `DBIndex` | non (`[]`) | |

### `DBField` (colonne)

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `id` | texte | oui | 1 à 25 caractères |
| `name` | texte | oui | règles de nommage ci-dessus ; unique dans la table, sans tenir compte de la casse (RG-10) |
| `type` | objet `{id, name?}` | **oui** | `type.id` : 30 caractères au plus, dans la liste admise pour le dialecte du projet (RG-11, ci-dessus) |
| `primaryKey` | booléen | non (`false`) | |
| `nullable` | booléen | non (**`true`**) | une clé primaire doit être non nullable (RG-12) |
| `unique`, `increment` | booléen | non (`false`) | |
| `characterMaximumLength` | **texte** | non | 10 caractères au plus (`"100"`) |
| `precision`, `scale` | entier | non | 0 à 32767 |
| `default` | texte | non | 255 caractères au plus |
| `collation` | texte | non | 63 caractères au plus |
| `comments` | texte | non | |

### `DBIndex`

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `id` | texte | oui | 1 à 25 caractères |
| `name` | texte | oui | règles de nommage (refus seulement, sans avertissement) |
| `fieldIds` | liste de textes | oui | identifiants de colonnes **de la même table**, sans doublon (RG-14) ; l'ordre est conservé |
| `unique`, `isPrimaryKey` | booléen | non (`false`) | |
| `type` | texte | non | 10 caractères au plus (`btree`, `hash`…) |

### `DBRelationship` (clé étrangère)

| Champ | Type | Règle |
|---|---|---|
| `id`, `name` | texte | 25 caractères au plus pour `id` ; `name` suit les règles de nommage (refus seulement) |
| `sourceTableId`, `targetTableId`, `sourceFieldId`, `targetFieldId` | texte | les colonnes source et cible sont **distinctes** et présentes dans le diagramme (RG-13) |
| `sourceCardinality`, `targetCardinality` | `"one"` ou `"many"` | |

### `Diagram` (diagramme complet)

| Champ | Type | Règle |
|---|---|---|
| `id`, `name` | texte | à l'import : `name` est ignoré (le nom du projet est conservé) |
| `tables` | liste de `DBTable` | **au moins une** pour un import |
| `relationships` | liste de `DBRelationship` | |
| `areas`, `notes`, `customTypes`, `dependencies` | listes d'objets | conservés tels quels dans `projet.annexes` |

---

## 3. Routes

### 3.1 `GET /api/health`

Vérifie que l'API et la base répondent. Aucune identification.

**Réponse 200**

```json
{ "status": "ok", "database": "ok" }
```

**Réponse 503** (base injoignable) : `{ "detail": "database indisponible" }`

---

### 3.2 `POST /api/projets` (CU 1.1)

Crée un **projet vide**. L'utilisateur identifié en devient le **responsable** et reçoit le rôle de **concepteur**. Le
dialecte n'est pas demandé : il est fixé plus tard (import ou export).

**Droits** : utilisateur identifié.

**Entrée**

| Paramètre | Où | Obligatoire | Règle |
|---|---|---|---|
| `Authorization` | en-tête | oui | `Bearer <JWT d'accès>` |
| `nom` | corps | oui | 1 à 100 caractères ; les espaces autour sont retirés ; non vide |
| `description` | corps | non | 500 caractères au plus ; les espaces autour sont retirés ; **vide ou absente : enregistrée comme `null`** |

**Réponse 201**

```json
{
  "id_projet": "2de2ad68-662f-472e-ba89-e993b9961073",
  "nom": "Boutique en ligne",
  "description": "Schéma de la boutique",
  "type_base": "generic",
  "numero_sequence": 0
}
```

`type_base` vaut `generic` à la création ; `numero_sequence` vaut `0` (aucune opération pour l'instant).

**Écrit en base** (une seule transaction) : une ligne `projet`, la `participation` du créateur (concepteur), un événement
`CREATION_PROJET` dans le journal d'activité. Aucun élément de schéma.

**Erreurs**

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié (`"Utilisateur non identifié : jeton d'accès absent, invalide ou expiré."`) |
| 422 | `nom` absent, vide ou de plus de 100 caractères ; `description` de plus de 500 caractères ; valeur refusée par la base (caractère NUL) |

Deux projets peuvent porter le même nom : aucune règle n'impose un nom unique.

---

### 3.3 `GET /api/projets/{id_projet}` (CU 1.6)

Ouvre un projet : ses informations et le **dernier état de son schéma**, au format ChartDB. Lecture seule : rien n'est
écrit et le projet n'est pas verrouillé.

**Droits** : participant du projet (le responsable participe d'office).

**Entrée** : `id_projet` (chemin, UUID), `Authorization` (en-tête).

**Réponse 200** (projet vide)

```json
{
  "id_projet": "2de2ad68-662f-472e-ba89-e993b9961073",
  "nom": "Boutique en ligne",
  "description": "Schéma de la boutique",
  "type_base": "generic",
  "numero_sequence": 0,
  "diagramme": {
    "id": "2de2ad68-662f-472e-ba89-e993b9961073",
    "name": "Boutique en ligne",
    "databaseType": "generic",
    "tables": [],
    "relationships": [],
    "areas": [],
    "notes": [],
    "customTypes": [],
    "dependencies": [],
    "createdAt": 1795365349868,
    "updatedAt": 1795365349868
  }
}
```

Une table du diagramme (extrait d'un projet importé) :

```json
{
  "id": "imp_cmd",
  "name": "commande",
  "x": 0.0, "y": 0.0, "isView": false,
  "fields": [
    { "id": "imp_cmd_id", "name": "id", "type": { "id": "integer", "name": "integer" },
      "primaryKey": true, "unique": false, "nullable": false, "increment": false, "createdAt": 1795365350171 },
    { "id": "imp_cmd_client", "name": "client_id", "type": { "id": "integer", "name": "integer" },
      "primaryKey": false, "unique": false, "nullable": false, "increment": false, "createdAt": 1795365350171 }
  ],
  "indexes": [],
  "createdAt": 1795365350171
}
```

- `type_base` : `generic`, `mysql` ou `postgresql` (le dialecte du dernier dump importé).
- Les colonnes sont dans l'**ordre de leur rang**. Les éléments **supprimés logiquement ne sont pas renvoyés**.
- Les clés à valeur nulle sont omises (pas de `"schema": null`).
- Approximations : `updatedAt` reprend la date de création du projet, et `type.name` reprend `type.id`.

**Erreurs**

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 403 | L'utilisateur ne participe pas au projet (`"Vous ne participez pas à ce projet."`) |
| 404 | Projet introuvable (`"Projet introuvable."`). Le 404 précède le 403 : un non-participant peut savoir qu'un projet existe |

---

### 3.4 `POST /api/projets/{id_projet}/import` (CU 1.5)

Enregistre le diagramme obtenu à partir du dump d'une base existante. **Le serveur ne reçoit jamais le dump** : il
reçoit le diagramme (produit par ChartDB dans le navigateur), les caractéristiques du fichier et le rapport d'import.

**Droits** : **responsable** du projet.

**Entrée**

| Paramètre | Où | Obligatoire | Règle |
|---|---|---|---|
| `id_projet` | chemin | oui | UUID |
| `Authorization` | en-tête | oui | `Bearer <JWT d'accès>` |
| `confirme_remplacement` | corps | non (`false`) | `true` pour remplacer un schéma non vide |
| `fichier.nom` | corps | oui | 1 à 255 caractères |
| `fichier.dialecte` | corps | oui | `mysql` ou `postgresql` |
| `fichier.taille_octets` | corps | oui | entier ≥ 0, comparé au maximum configuré (50 Mo par défaut) |
| `diagramme` | corps | oui | objet `Diagram` ; **au moins une table** |
| `rapport.non_repris` | corps | non | liste de `{ligne?, type, raison}` : `type` 50 caractères au plus, `raison` 500 ; **aucun autre champ** (le texte d'une instruction est refusé, RG-24) |

```json
{
  "confirme_remplacement": false,
  "fichier": { "nom": "boutique.sql", "dialecte": "postgresql", "taille_octets": 2048 },
  "diagramme": {
    "id": "diag1", "name": "Boutique", "databaseType": "postgresql",
    "tables": [
      { "id": "imp_client", "name": "client",
        "fields": [ { "id": "imp_c_id", "name": "id", "type": { "id": "integer" }, "primaryKey": true, "nullable": false } ] }
    ],
    "relationships": []
  },
  "rapport": { "non_repris": [ { "ligne": 42, "type": "INSERT", "raison": "instruction de données" } ] }
}
```

**Réponse 201**

```json
{
  "id_import": "b6005d51-2739-4363-a7ff-4a1825fb165f",
  "numero_sequence": 1,
  "nb_elements_crees": 6,
  "avertissements": [
    { "code": "NOM_RESERVE", "id_element": "tbl_user_001",
      "message": "Le nom de table 'user' est un mot réservé de PostgreSQL : il devra être protégé par des guillemets dans les scripts SQL." }
  ]
}
```

`nb_elements_crees` compte les tables, colonnes, index et relations ; il est **calculé par le serveur**.
`avertissements` (toujours présent, liste vide si tout va bien) signale les noms réservés ou à protéger (RG-10) et les
types inconnus du dialecte du dump (`TYPE_INCONNU`, RG-11). Ils ne bloquent pas l'import et sont aussi enregistrés dans
le rapport (`import_dump.rapport.avertissements`). L'avertissement « table sans clé primaire » reste propre à l'ajout.

**Comportement**

- Si le schéma du projet **n'est pas vide** et que `confirme_remplacement` n'est pas `true` : **409**, rien n'est modifié.
- Avec confirmation, l'ancien état est **supprimé logiquement** (rien n'est effacé) et remplacé.
- Le dialecte du projet devient celui du fichier.
- **L'import ne crée pas de version** : le responsable en crée une, nommée, ensuite (CU 3.1).
- Écrit dans une seule transaction : éléments du schéma, annexes et dialecte du projet, opération `import`, trace
  `import_dump` (avec le rapport) et événement `IMPORT` du journal.

**Erreurs** (dans cet ordre : 401, 422, puis 404, 403, 413, 409)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 422 | Diagramme ou corps invalide (voir ci-dessous) ; identifiant ChartDB déjà utilisé (l'import exige des identifiants neufs) ; valeur refusée par la base |
| 404 | Projet introuvable |
| 403 | Non participant, ou participant non responsable |
| 413 | Taille déclarée supérieure au maximum (`"Fichier trop volumineux (maximum 52428800 octets)."`) |
| 409 | Schéma non vide, remplacement non confirmé |

**409**

```json
{ "detail": { "code": "CONFIRMATION_REQUISE", "nb_tables_existantes": 2 } }
```

**422 : un diagramme est refusé quand** il ne contient aucune table, deux tables du même schéma SQL portent le même nom
à la casse près (RG-10), deux colonnes d'une table portent le même nom à la casse près, un nom enfreint les règles de
nommage, une table et une colonne partagent un identifiant, une clé primaire est nullable (RG-12), une relation relie une
colonne à elle-même ou cite une colonne absente (RG-13), un index cite deux fois la même colonne ou une colonne d'une
autre table (RG-14), un identifiant est en double ou de plus de 25 caractères.

```json
{ "detail": [ { "type": "value_error", "loc": ["body", "diagramme"],
                "msg": "Value error, Le diagramme ne contient aucune table : rien à importer.", "input": { "…": "…" } } ] }
```

---

### 3.5 `POST /api/projets/{id_projet}/tables` (CU 2.1)

Ajoute une table au schéma du projet. La table est reçue **au format ChartDB** (`DBTable`) ; le serveur la valide, l'enregistre
avec ses colonnes et ses index, attribue le numéro de séquence suivant du projet et inscrit l'opération d'ajout.

**Droits** : **concepteur** du projet.

**Entrée** : `id_projet` (chemin), `Authorization` (en-tête), et le corps : un objet `DBTable` (voir § 2).

```json
{
  "id": "tbl_client_001", "name": "client", "x": 10, "y": 20,
  "fields": [
    { "id": "col_client_id", "name": "id", "type": { "id": "integer", "name": "integer" },
      "primaryKey": true, "nullable": false, "unique": true, "increment": true },
    { "id": "col_client_nom", "name": "nom", "type": { "id": "varchar", "name": "varchar" },
      "nullable": false, "characterMaximumLength": "100" }
  ],
  "indexes": [ { "id": "idx_client_pk", "name": "client_pkey", "unique": true,
                 "fieldIds": ["col_client_id"], "isPrimaryKey": true } ]
}
```

**Réponse 201**

```json
{
  "table": { "id": "tbl_client_001", "name": "client", "x": 10.0, "y": 20.0, "isView": false,
             "fields": [ "…" ], "indexes": [ "…" ] },
  "numero_sequence": 1,
  "avertissement": null,
  "avertissements": [],
  "restauree": false
}
```

- `table` : la table **telle qu'enregistrée** (valeurs par défaut comprises, clés nulles omises).
- `numero_sequence` : le numéro de l'opération d'ajout.
- `avertissement` : **toujours présent**, `null` quand tout va bien. Une table **sans colonne clé primaire** est acceptée
  (201), avec :

```json
{ "code": "TABLE_SANS_CLE_PRIMAIRE", "message": "La table 'journal' n'a aucune colonne clé primaire (RG-12)." }
```

Une table sans aucune colonne est acceptée aussi, avec le même avertissement. L'avertissement n'est jamais bloquant.

- `avertissements` : **toujours présent**, liste vide quand tout va bien. Il reprend `TABLE_SANS_CLE_PRIMAIRE` puis les
  avertissements de nommage (`NOM_RESERVE`, `NOM_A_PROTEGER`), chacun avec l'`id_element` concerné. `avertissement` est
  conservé tel quel pour le front existant.
- `restauree` : `true` si la table reprend l'identifiant d'une **table supprimée du même projet** (voir ci-dessous).

**Restauration d'une table supprimée (RG-09 précisée)**

Pour qu'« annuler » une suppression fonctionne, une table dont l'`id` est celui d'une table **supprimée du même projet**
est restaurée au lieu d'être refusée :

- la table et les colonnes reprises redeviennent actives et prennent les valeurs reçues ; les colonnes nouvelles sont
  ajoutées ; les anciennes colonnes absentes du corps restent supprimées ;
- les index reçus remplacent ceux de l'ancienne table ; les anciens index absents du corps sont retirés (leur état passé
  reste dans l'opération de suppression de la table) ;
- les relations ne sont pas dans le corps : celles dont les deux colonnes sont de nouveau actives réapparaissent ;
- l'opération inscrite est un `ajout` ; le nom doit être libre (RG-10).

Tout autre identifiant déjà présent en base reste refusé (P3) : élément actif, élément d'un autre projet, colonne ou index
d'une autre table.

**Erreurs** (dans cet ordre : 401, 404, 403, 422)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | Projet introuvable |
| 403 | N'est pas concepteur du projet (`"Seul un concepteur du projet peut modifier le schéma."`) |
| 422 | Corps invalide : type de colonne absent, nom contraire aux règles de nommage, clé primaire nullable (RG-12), deux colonnes de même nom à la casse près, index sur une colonne absente ou en double (RG-14), identifiant en double dans la table |
| 422 | **Nom de table déjà pris** dans le projet, schéma SQL compris, sans tenir compte de la casse (RG-10) : `"Une table du projet porte déjà le nom 'client' (sans tenir compte de la casse, RG-10)."` |
| 422 | **Type de colonne non admis** pour le dialecte du projet (RG-11) : `"Type de colonne non reconnu pour un projet « generic » (f : 'tinyint') (RG-11)."` |
| 422 | **Identifiant ChartDB déjà utilisé** hors restauration (P3) : `"Identifiant ChartDB déjà utilisé : ['tbl_client_001'] (P3). Seule une table supprimée de ce projet peut être restaurée, avec ses propres colonnes et index (RG-09)."` |
| 422 | Valeur refusée par la base (caractère NUL) |

Le 403 passe **avant** la validation du corps : un non-concepteur reçoit 403 même si sa table est invalide.

---

### 3.6 `DELETE /api/projets/{id_projet}/tables/{id_table}` (CU 2.3)

Supprime **logiquement** une table et ses colonnes (rien n'est effacé). La suppression se fait en **deux appels** sur la
même route.

**Droits** : **concepteur** du projet.

**Entrée**

| Paramètre | Où | Obligatoire | Règle |
|---|---|---|---|
| `id_projet` | chemin | oui | UUID |
| `id_table` | chemin | oui | identifiant ChartDB de la table, 1 à 25 caractères |
| `confirme_suppression` | requête | non (`false`) | `true` pour confirmer (accepte `true`, `1`, `True`…) |
| `Authorization` | en-tête | oui | `Bearer <JWT d'accès>` |

**1er appel, sans confirmation : 409**, rien n'est modifié. `detail` liste les liens de la table :

```json
{
  "detail": {
    "code": "CONFIRMATION_REQUISE",
    "cles_etrangeres": [
      { "id": "r_fk", "name": "fk_commande_client",
        "sourceTableId": "t_cmd", "targetTableId": "t_client",
        "sourceFieldId": "c_cmd_client", "targetFieldId": "c_id" }
    ],
    "index": [ { "id": "idx_client_pk", "name": "client_pkey" } ]
  }
}
```

- `cles_etrangeres` : les relations qui touchent la table, **dans les deux sens** (la table est la source ou la cible),
  avec les noms de ChartDB. Une relation dont l'autre extrémité est déjà supprimée n'est pas listée.
- `index` : les index de la table.
- Les deux listes peuvent être vides : la confirmation est **exigée à chaque suppression**.

Le front affiche ces liens, demande la confirmation, puis renvoie la requête avec `?confirme_suppression=true`.

**2e appel, avec confirmation : 200**

```json
{ "id_table": "tbl_client_001", "numero_sequence": 3 }
```

**Comportement**

- La table et ses colonnes reçoivent une date de suppression ; les colonnes déjà supprimées gardent leur date d'origine.
- Une opération `suppression` est inscrite avec le numéro de séquence suivant et l'**état avant** de la table
  (au format ChartDB), pour pouvoir la restituer dans l'historique.
- Les relations et index liés **ne sont pas modifiés** : ils disparaissent du schéma renvoyé par
  `GET /api/projets/{id_projet}` avec leur table. Le **nom** de la table redevient libre (RG-10) ; son **identifiant**
  ne peut resservir que pour **restaurer** cette table, par `POST …/tables` (voir l'ajout d'une table).

**Erreurs** (dans cet ordre : 401, 404 projet, 403, 422, 404 table, 409)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | Projet introuvable |
| 403 | N'est pas concepteur du projet |
| 422 | `id_table` de plus de 25 caractères, ou `confirme_suppression` qui n'est pas un booléen |
| 404 | Table introuvable dans ce projet : inconnue, **déjà supprimée**, d'un autre projet, ou identifiant d'une colonne (`"Table introuvable dans ce projet."`) |
| 409 | Confirmation requise (liens listés ci-dessus) |

Le 403 passe avant le 404 de la table : un non-concepteur ne peut pas sonder les identifiants.

### 3.7 `PATCH /api/projets/{id_projet}/tables/{id_table}` (CU 2.2)

Modifie une table déjà présente dans le schéma : la renommer, ajouter, renommer, modifier ou supprimer une colonne,
changer sa clé primaire. **Un seul changement par requête** : le serveur l'applique comme **une opération** numérotée
(RG-16). Renommer une colonne puis changer son type sont donc deux requêtes, appliquées l'une après l'autre dans l'ordre
d'arrivée (le projet est verrouillé pendant le calcul).

**Droits** : **concepteur** du projet.

**Entrée** : `id_projet` et `id_table` (chemin, 1 à 25 caractères), `Authorization` (en-tête), et le corps : un objet dont
le champ **`nature`** choisit le changement. Le paramètre de requête `confirme_suppression` (booléen, `false` par
défaut) confirme la suppression d'une colonne liée.

| `nature` | Champs | Effet |
|---|---|---|
| `renommer_table` | `name` | Renomme la table ; son identifiant ne change pas (RG-09) |
| `ajouter_colonne` | `field` : une colonne `DBField` complète (§ 2) | Ajoute la colonne, en dernier rang |
| `renommer_colonne` | `id_colonne`, `name` | Renomme la colonne ; son identifiant ne change pas (RG-09) |
| `modifier_colonne` | `id_colonne` et `champs` : un objet avec **au moins une** propriété parmi `type`, `characterMaximumLength`, `precision`, `scale`, `nullable`, `unique`, `increment`, `default`, `collation`, `comments` | Seules les propriétés envoyées changent. `type`, `nullable`, `unique`, `increment` ne peuvent pas être `null` ; les autres peuvent l'être pour être vidées |
| `supprimer_colonne` | `id_colonne` ; la confirmation se donne par `?confirme_suppression=true` (le champ `confirme_suppression` du corps reste accepté) | Suppression logique (RG-15, P4) ; confirmation requise si la colonne est liée |
| `changer_cle_primaire` | `ids_colonnes` : liste complète d'identifiants de colonnes, sans doublon | Ces colonnes deviennent la clé primaire, les autres ne le sont plus ; liste vide : plus de clé primaire |

Un champ inconnu est refusé (422). Exemples :

```json
{ "nature": "renommer_table", "name": "clients" }
{ "nature": "ajouter_colonne", "field": { "id": "col_tel_001", "name": "telephone", "type": { "id": "varchar" }, "characterMaximumLength": "20" } }
{ "nature": "renommer_colonne", "id_colonne": "col_client_nom", "name": "nom_complet" }
{ "nature": "modifier_colonne", "id_colonne": "col_client_nom", "champs": { "characterMaximumLength": "255", "default": null } }
{ "nature": "supprimer_colonne", "id_colonne": "col_client_nom" }   // PATCH …?confirme_suppression=true pour confirmer
{ "nature": "changer_cle_primaire", "ids_colonnes": ["col_client_id", "col_client_pays"] }
```

**Réponse 200** (vraie réponse à `renommer_table`)

```json
{
  "table": { "id": "man_t1", "name": "demo2", "x": 0.0, "y": 0.0, "isView": false,
             "fields": [ "…" ], "indexes": [ "…" ], "createdAt": 1796744100462 },
  "numero_sequence": 2,
  "avertissements": [],
  "avertissement": null
}
```

- `table` : la table **après** le changement, au format ChartDB, **calculée par le serveur** à partir de la base (pas de la
  copie du navigateur). C'est la même que celle de `GET /api/projets/{id_projet}`.
- `numero_sequence` : le numéro de l'opération inscrite (cible `table` ou `colonne`, action `modification`, état avant et
  après).
- `avertissements` : **liste**, vide ou non ; elle prévient, elle ne bloque pas (EX-05). `avertissement` : le **premier**
  avertissement, ou `null` (même double forme que l'ajout, § 3.5, que lit le front). Deux alertes existent :

| `code` | Quand | `id_element` |
|---|---|---|
| `TABLE_SANS_CLE_PRIMAIRE` | la table n'a plus de colonne clé primaire après le changement (RG-12) | la table |
| `RELATION_INCOMPATIBLE` | le **type** d'une colonne a changé et ne correspond plus à celui de l'autre extrémité d'une clé étrangère (RG-13) | la relation |

Le contrôle est **incrémental** : il ne porte que sur l'élément modifié et ses voisins directs. Les mots réservés relèvent
de la vérification complète du schéma (CU 2.5, [§ 3.23](#323-get-apiprojetsid_projetcoherence-cu-25)).

**Suppression d'une colonne liée : 409**, rien n'est modifié. Si la colonne est reliée à une clé étrangère (dans un sens ou
dans l'autre) ou fait partie d'un index, et que `confirme_suppression` (paramètre de requête) n'est pas `true` :

```json
{ "detail": { "code": "CONFIRMATION_REQUISE", "cles_etrangeres": [], "index": [ { "id": "man_i1", "name": "ix" } ] } }
```

Même format que le 409 de la suppression d'une table (§ 3.6). Le front demande confirmation, puis renvoie le **même
changement** avec `?confirme_suppression=true` dans la requête. Une colonne sans lien se supprime sans confirmation.

**Comportement**

- La colonne supprimée reçoit une date de suppression ; **rien n'est effacé**. Ses relations et ses index ne sont pas
  modifiés : ils disparaissent du schéma avec elle. Un index qui porte une colonne supprimée n'est donc plus dans la
  `table` renvoyée ni dans l'état après de l'opération (limite : `GET /api/projets/{id_projet}` le renvoie encore, § 5).
- Le nom d'une colonne ou d'une table supprimée redevient libre ; l'identifiant d'une colonne supprimée **ne peut pas**
  resservir (P3).
- Renommer une table ou une colonne vers son propre nom, à la casse près, est permis.
- Une colonne ajoutée prend le rang suivant le dernier de la table.
- Tout est « tout ou rien » : une erreur annule le changement, le numéro de séquence et l'opération.

**Erreurs** (dans cet ordre : 401, 404 projet, 403, 422 forme, 404 table ou colonne, 422 règles, 409)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | Projet introuvable |
| 403 | N'est pas concepteur du projet (même avec un corps invalide) |
| 422 | Forme du changement : `nature` absente ou inconnue (un ancien corps avec `action` est donc refusé), champ obligatoire absent ou inconnu, nom invalide (RG-10), `modifier_colonne` sans `champs`, avec `champs` vide ou avec `type`, `nullable`, `unique` ou `increment` à `null`, doublon dans `ids_colonnes`, `confirme_suppression` qui n'est pas un booléen, `id_table` de plus de 25 caractères. `detail` est une **liste** |
| 404 | Table introuvable dans ce projet (inconnue, **supprimée**, d'un autre projet, ou identifiant d'une colonne) : `"Table introuvable dans ce projet."` |
| 404 | Colonne introuvable dans cette table (inconnue, **supprimée**, d'une autre table) : `"Colonne introuvable dans cette table."` |
| 422 | **Nom déjà pris** par une autre table active du projet (schéma SQL compris) ou une autre colonne active de la table, sans tenir compte de la casse (RG-10) |
| 422 | **Type non admis** pour le dialecte du projet, à l'ajout ou à la modification d'une colonne (RG-11) |
| 422 | **Clé primaire nullable** (RG-12) : colonne ajoutée `primaryKey` et `nullable`, colonne de la clé primaire rendue nullable, ou colonne nullable placée dans `ids_colonnes` |
| 422 | **Identifiant de colonne déjà utilisé** à l'ajout (P3) |
| 422 | Valeur refusée par la base (caractère NUL) : tout est annulé |
| 409 | Suppression d'une colonne liée, sans confirmation |

Le 403 passe avant la validation du corps et avant le 404 : un non-concepteur ne peut pas sonder les identifiants.

---

### 3.7 `POST /api/projets/{id_projet}/relations` (CU 2.4)

Relie deux colonnes par une **clé étrangère** (une relation, au format ChartDB `DBRelationship`). Le serveur relit les
deux tables et les deux colonnes dans la base, sous le verrou du projet (type, clé primaire, unicité : il ne se fie pas à ce
que dit le navigateur, P2), applique RG-13, attribue le numéro de séquence suivant et inscrit l'opération d'ajout.

**Droits** : **concepteur** du projet.

**Entrée** : `id_projet` (chemin), `Authorization` (en-tête), et le corps : un objet `DBRelationship` (voir § 2), **tous les champs obligatoires**.

| Champ | Règle |
|---|---|
| `id` | identifiant ChartDB de la relation, 25 caractères au plus, jamais régénéré (P3) |
| `name` | **obligatoire** ; règles de nommage (RG-10) ; unique dans le projet, sans tenir compte de la casse. ChartDB propose `<table>_<colonne>_fk` : l'éditeur le transmet |
| `sourceTableId`, `sourceFieldId` | table et colonne qui **portent la clé étrangère** |
| `targetTableId`, `targetFieldId` | table et colonne **référencées** (clé primaire ou unique) |
| `sourceCardinality`, `targetCardinality` | `"one"` ou `"many"` |

**Sens de la relation.** Pour le serveur, la **source** est la colonne qui porte la clé étrangère (côté `many`) et la **cible**
la colonne référencée, clé primaire ou unique (RG-13). ChartDB décide du côté de la clé étrangère par les cardinalités ;
**c'est l'éditeur qui retourne la relation avant l'envoi** (tables, colonnes et cardinalités changent de côté ensemble) quand la
clé étrangère est sur la cible. Le serveur n'inverse **rien** : RG-13 s'applique à la cible reçue. `many → many` n'a pas de côté
(pas de clé étrangère) : elle part telle quelle.

```json
{
  "id": "rel_cmd_client_01", "name": "commande_client_id_fk",
  "sourceTableId": "tbl_cmd_001", "sourceFieldId": "col_cmd_client",
  "targetTableId": "tbl_client_001", "targetFieldId": "col_client_id",
  "sourceCardinality": "many", "targetCardinality": "one"
}
```

**Réponse 201**

```json
{
  "relation": { "id": "rel_cmd_client_01", "name": "commande_client_id_fk",
                "sourceTableId": "tbl_cmd_001", "targetTableId": "tbl_client_001",
                "sourceFieldId": "col_cmd_client", "targetFieldId": "col_client_id",
                "sourceCardinality": "many", "targetCardinality": "one" },
  "numero_sequence": 3,
  "avertissements": []
}
```

- `relation` : la relation **telle qu'enregistrée** (P1).
- `numero_sequence` : le numéro de l'opération d'ajout (RG-16).
- `avertissements` : **toujours présent**, liste vide si rien à signaler. La relation est créée **dans tous les cas** ci-dessous.

| Code | Cas |
|---|---|
| `TYPE_INCOMPATIBLE` | types des deux colonnes incompatibles (RG-13) : le message dit que la clé étrangère **ne fonctionnera pas** dans le script SQL |
| `TYPE_DIFFERENT` | types différents mais compatibles (`integer` et `bigint`) |
| `RELATION_EN_DOUBLE` | une relation relie déjà les deux mêmes colonnes, dans le même sens |
| `RELATION_REFLEXIVE` | table source = table cible, avec deux colonnes différentes (hiérarchie) |

```json
{ "code": "TYPE_INCOMPATIBLE", "id_element": "rel_cmd_ref_02",
  "message": "Les types de commande.reference ('varchar') et de client.id ('integer') sont incompatibles : la clé étrangère ne fonctionnera pas dans le script SQL (RG-13)." }
```

**Compatibilité de types (proposition, à valider).** Le dossier ne la définit pas. Deux types sont **compatibles** s'ils sont de
la même famille : entiers (`int`, `integer`, `smallint`, `bigint`, `tinyint`, `mediumint`, `serial`…), décimaux (`decimal`,
`numeric`, `money`), flottants (`float`, `double`, `real`…), textes (`char`, `varchar`, `text`…), binaires, dates et heures
(`timestamp`, `timestamptz`, `datetime`), booléens. Tout autre type (`uuid`, `date`, `json`, type personnalisé…) n'est compatible
qu'avec lui-même. Les tailles ne sont pas comparées. La table est dans `app/schemas/regles.py` (`FAMILLES_TYPES`).

**Écrit en base** (une seule transaction) : une ligne `relation`, `projet.numero_sequence` incrémenté, une opération `ajout`
(cible `relation`, `donnees_apres` = la relation au format ChartDB). Aucun événement du journal d'activité.

**Erreurs** (dans cet ordre : 401, 404, 403, 422)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | Projet introuvable |
| 403 | Ne participe pas au projet, ou n'est pas concepteur (`"Seul un concepteur du projet peut modifier le schéma."`) |
| 422 | **Corps invalide** (`detail` en liste) : champ obligatoire absent, dont `name` ; cardinalité autre que `one` ou `many` ; identifiant de plus de 25 caractères ; nom contraire aux règles de nommage |
| 422 | **Table ou colonne introuvable** : inconnue, d'un autre projet ou supprimée (RG-15) : `"Table source introuvable dans ce projet, ou supprimée : 'x' (RG-15)."` |
| 422 | **Colonne hors de sa table** : `"La colonne source 'c' n'appartient pas à la table indiquée 't'."` |
| 422 | **Identifiant déjà utilisé** (P3) : `"Identifiant ChartDB déjà utilisé : 'r' (P3)."` L'identifiant est une clé primaire **globale** (tous projets) ; il n'y a pas de restauration pour une relation |
| 422 | **Source = cible** (RG-13) : `"La relation 'r' relie une colonne à elle-même (RG-13)."` |
| 422 | **Cible ni clé primaire ni unique** (RG-13) : `"La colonne cible 'nom' n'est ni clé primaire ni unique (RG-13)."` |
| 422 | **Cible d'une clé primaire composite** (RG-13) : `"La colonne cible 'a' fait partie d'une clé primaire composite : elle n'est pas unique à elle seule (RG-13, cible non unique)."` |
| 422 | **Nom déjà utilisé** dans le projet, sans tenir compte de la casse (RG-10) |
| 422 | Valeur refusée par la base (caractère NUL) : la transaction est annulée |

Exemple de 422 : `{ "detail": "La colonne cible 'nom' n'est ni clé primaire ni unique (RG-13)." }`

**Comportement**

- La cible est acceptée si sa colonne est **unique** (`unique: true`) ou **clé primaire simple**. Une colonne d'une clé primaire
  **composite** est refusée : elle n'est pas unique à elle seule. Un index unique sur une seule colonne n'est **pas** pris en
  compte (seul l'indicateur `unique` de la colonne compte).
- Le **nom** d'une relation masquée par la suppression logique de sa table ou de sa colonne reste **réservé** : elle réapparaît
  si la table est restaurée (RG-09).
- Le 403 passe **avant** la validation du corps : un non-concepteur reçoit 403 même si sa relation est mal formée.
- Au rechargement (`GET /api/projets/{id}`), la relation revient **dans le sens du serveur** (clé étrangère en source).
- Pendant une prise de main, seul le détenteur modifie le schéma : 409 `MAIN_DETENUE` (RG-29, § 3.21).

---

### 3.8 `DELETE /api/projets/{id_projet}/relations/{id_relation}` (suite du CU 2.4)

Retire une relation (clé étrangère) du schéma du projet. **Un seul appel, sans confirmation** : rien ne dépend d'une
relation. Dossier V1.6 : § 4.15 et § 5.1.14.

**Droits** : **concepteur** du projet.

**Entrée** : aucun corps.

| Paramètre | Où | Obligatoire | Règle |
|---|---|---|---|
| `id_projet` | chemin | oui | UUID |
| `id_relation` | chemin | oui | identifiant ChartDB de la relation, 1 à 25 caractères |
| `Authorization` | en-tête | oui | `Bearer <JWT d'accès>` |

**Réponse 200**

```json
{ "id_relation": "rel_cmd_client_01", "numero_sequence": 4 }
```

- `numero_sequence` : le numéro de l'opération de suppression (RG-16).

**Écrit en base** (une seule transaction) : la ligne `relation` est **retirée**, `projet.numero_sequence` est incrémenté,
une opération `suppression` est inscrite (cible `relation`, `id_entite` = l'identifiant, `donnees_avant` = la relation au
format ChartDB, mêmes champs que le `donnees_apres` de l'ajout). Aucun événement du journal d'activité.

**Erreurs** (dans cet ordre : 401, 404 projet, 403, 422, 404 relation)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | Projet introuvable |
| 403 | Ne participe pas au projet, ou n'est pas concepteur (`"Seul un concepteur du projet peut modifier le schéma."`) |
| 422 | `id_relation` de plus de 25 caractères (`detail` en liste) |
| 404 | **Relation introuvable dans ce projet** : inconnue, **déjà supprimée**, d'un autre projet, ou masquée par la suppression logique de sa table ou de l'une de ses colonnes (RG-15) : `{"detail": "Relation introuvable dans ce projet."}` |

Le 404 de la relation porte un **motif métier** : le front le distingue du 404 par défaut de FastAPI
(`{"detail": "Not Found"}`, route absente). Le 403 passe avant le 404 : un non-concepteur ne peut pas sonder les identifiants.

**Comportement**

- La relation disparaît de `GET /api/projets/{id_projet}`.
- Son **nom** redevient libre (RG-10) : une nouvelle relation peut le prendre, quelle que soit la casse.
- Son **identifiant** redevient libre aussi : **annuler la suppression** dans l'éditeur, c'est renvoyer la même relation
  par `POST …/relations` (201, nouvelle opération d'ajout).
- Une relation **masquée** par la suppression de sa table n'est pas supprimable (404) : elle réapparaît si la table est
  restaurée (RG-09), et son nom reste réservé.
- Pendant une prise de main, seul le détenteur modifie le schéma : 409 `MAIN_DETENUE` (RG-29, § 3.21).

---

### 3.9 `POST /api/projets/{id_projet}/versions` (CU 3.1)

Fige l'état courant du schéma sous un nom : la version est créée au statut **brouillon** (RG-19). Le serveur construit
lui-même l'instantané à partir du dernier état du projet (P2) : le front n'envoie que le nom et la description.

**Droits** : **responsable** du projet.

**Entrée**

| Paramètre | Où | Obligatoire | Règle |
|---|---|---|---|
| `id_projet` | chemin | oui | UUID |
| `Authorization` | en-tête | oui | `Bearer <JWT d'accès>` |
| `nom` | corps | oui | 1 à 100 caractères, espaces de bord retirés ; unique dans le projet (RG-18) |
| `description` | corps | oui | 1 à 500 caractères, espaces de bord retirés |

```json
{ "nom": "V1 avant revue", "description": "Schéma initial avec la table client" }
```

**Réponse 201** (l'instantané n'est pas renvoyé)

```json
{
  "id_version": "c6397fcd-248b-4724-89d4-cf7260cc1576",
  "id_projet": "ca7e2c79-54a2-4253-a2ec-3e8703b54889",
  "nature": "NOMMEE",
  "numero": 1,
  "nom": "V1 avant revue",
  "description": "Schéma initial avec la table client",
  "statut": "BROUILLON",
  "numero_sequence": 1,
  "date_creation": "2026-12-15T16:28:12.477826Z",
  "id_auteur": "00000000-0000-0000-0000-000000000001"
}
```

- `numero` : 1, 2, 3… attribué par le serveur, propre au projet, jamais réutilisé (RG-18).
- `numero_sequence` : le numéro de séquence **courant** du projet, celui de la dernière opération incluse (RG-16, RG-17).

**Écrit en base** (une seule transaction, projet verrouillé) : une ligne `version` (nature `NOMMEE`, instantané au
format ChartDB) et un événement `VERSION` dans `evenement_journal`. **Ni `projet`, ni `operation`, ni le schéma ne sont
modifiés** : une version est une étiquette, pas une opération.

**Erreurs** (dans cet ordre : 401, 404, 403, 422)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié : `{"detail": "Utilisateur non identifié : jeton d'accès absent, invalide ou expiré."}` |
| 404 | Projet introuvable : `{"detail": "Projet introuvable."}` |
| 403 | Ne participe pas au projet (`"Vous ne participez pas à ce projet."`), ou n'en est pas le responsable (`"Seul le responsable du projet peut effectuer cette action."`) |
| 422 | Nom ou description absent, vide ou trop long (`detail` en liste) |
| 422 | Nom déjà pris dans le projet : `{"detail": "Une version du projet porte déjà le nom 'V1 avant revue' (RG-18)."}` |
| 422 | Valeur refusée par la base (caractère NUL) : rien n'est écrit |

---

### 3.10 `GET /api/projets/{id_projet}/versions` (CU 3.2)

Liste les versions du projet, **nommées et automatiques**, de la plus récente à la plus ancienne (numéro de séquence,
puis date). Liste légère : **jamais l'instantané**. Lecture seule : rien n'est écrit, pas même dans le journal.

**Droits** : participant du projet, quel que soit son rôle.

**Entrée** : `id_projet` (chemin, UUID), `Authorization` (en-tête).

**Réponse 200** (liste vide `[]` si le projet n'a aucune version)

```json
[
  {
    "id_version": "c6397fcd-248b-4724-89d4-cf7260cc1576",
    "id_projet": "ca7e2c79-54a2-4253-a2ec-3e8703b54889",
    "nature": "NOMMEE",
    "numero": 1,
    "nom": "V1 avant revue",
    "description": "Schéma initial avec la table client",
    "statut": "BROUILLON",
    "numero_sequence": 1,
    "date_creation": "2026-12-15T16:28:12.477826Z",
    "id_auteur": "00000000-0000-0000-0000-000000000001",
    "date_soumission": null,
    "id_soumetteur": null,
    "soumetteur": null,
    "decision": null
  }
]
```

- Une version **automatique** a `numero`, `nom`, `description` et `statut` à `null`, et peut ne pas avoir d'auteur.
- `statut` : `BROUILLON`, `EN_ATTENTE`, `APPROUVEE` ou `REFUSEE` (RG-19) ; `BROUILLON` à la création, `EN_ATTENTE` après la soumission (§ 3.25), puis le verdict
  du relecteur (§ 3.26).
- `date_soumission`, `id_soumetteur` et `soumetteur` (son login, même s'il a quitté le projet) : `null` tant que la
  version n'a pas été soumise.
- `decision` : `null` tant qu'aucun relecteur n'a décidé, sinon `verdict`, `motif`, `date_decision`, `id_relecteur` et
  `relecteur` (son login, même s'il a quitté le projet), voir § 3.26.

**Erreurs** : 401 (non identifié), 404 (`"Projet introuvable."`), 403 (`"Vous ne participez pas à ce projet."`),
422 (`id_projet` n'est pas un UUID).

---

### 3.11 `GET /api/projets/{id_projet}/versions/{id_version}` (CU 3.2)

Renvoie une version et son **diagramme figé**, au format ChartDB (P1), lu tel quel (RG-17). Le schéma courant, les
versions et le journal des opérations ne sont pas modifiés.

**Droits** : participant du projet, quel que soit son rôle.

**Entrée** : `id_projet` et `id_version` (chemin, UUID), `Authorization` (en-tête).

**Réponse 200** : les champs de la liste, plus `diagramme`.

```json
{
  "id_version": "c6397fcd-248b-4724-89d4-cf7260cc1576",
  "id_projet": "ca7e2c79-54a2-4253-a2ec-3e8703b54889",
  "nature": "NOMMEE",
  "numero": 1,
  "nom": "V1 avant revue",
  "description": "Schéma initial avec la table client",
  "statut": "BROUILLON",
  "numero_sequence": 1,
  "date_creation": "2026-12-15T16:28:12.477826Z",
  "id_auteur": "00000000-0000-0000-0000-000000000001",
  "date_soumission": null,
  "id_soumetteur": null,
  "soumetteur": null,
  "decision": null,
  "diagramme": {
    "id": "ca7e2c79-54a2-4253-a2ec-3e8703b54889",
    "name": "Gestion des commandes",
    "databaseType": "generic",
    "tables": [
      {
        "id": "tbl_client_01", "name": "client", "schema": "public", "x": 0.0, "y": 0.0,
        "color": "#8eb7ff", "isView": false, "indexes": [], "createdAt": 1797352092461,
        "fields": [
          {
            "id": "fld_client_id_01", "name": "id", "type": { "id": "integer", "name": "integer" },
            "primaryKey": true, "unique": true, "nullable": false, "increment": false, "createdAt": 1797352092461
          }
        ]
      }
    ],
    "relationships": [], "dependencies": [], "areas": [], "notes": [], "customTypes": [],
    "createdAt": 1797352092443, "updatedAt": 1797352092443
  }
}
```

**Écrit en base** : un seul événement `CONSULTATION` dans `evenement_journal` (même transaction que la lecture : si
l'inscription échoue, rien ne reste).

**Erreurs** (dans cet ordre : 401, 404 projet, 403, 404 version)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | Projet introuvable : `{"detail": "Projet introuvable."}` |
| 403 | Ne participe pas au projet |
| 404 | Version inexistante **ou d'un autre projet** : `{"detail": "Version introuvable."}` (son existence n'est pas révélée) |
| 422 | `id_projet` ou `id_version` n'est pas un UUID (`detail` en liste) |

Les discussions de l'époque (EX-13) ne sont pas jointes : elles se lisent par `GET …/discussions?id_version=…` (§ 3.30).

---

### 3.12 Comptes et connexion (CU 0.1 à 0.3)

| Route | Corps | Succès | Refus |
|---|---|---|---|
| `POST /api/auth/inscription` | `login` (1 à 50), `mot_de_passe` (12 à 128) | **201** connexion et cookie | 422 |
| `POST /api/auth/connexion` | `login` (1 à 50), `mot_de_passe` (1 à 128) | **200** connexion et cookie | 422, 429, 401 |
| `POST /api/auth/rafraichir` | aucun (cookie) | **200** connexion et nouveau cookie | 401 |
| `POST /api/auth/deconnexion` | aucun (cookie) | **204**, cookie effacé | aucun |
| `PUT /api/auth/mot-de-passe` | `mot_de_passe_actuel`, `nouveau_mot_de_passe` (12 à 128, différent) | **204** | 401, 422, 429 |

**Connexion** (201 ou 200)

```json
{
  "utilisateur": { "id_utilisateur": "6f0c…", "login": "camille" },
  "jeton_acces": "eyJ…",
  "jeton_acces_expire_le": "2026-12-29T14:05:00Z"
}
```

**Cookie** `draftdb_refresh` : `HttpOnly`, `SameSite=Strict`, `Path=/api/auth`, `Secure` (sauf `COOKIE_SECURE=false`), valable
120 minutes après la dernière activité. Chaque rafraîchissement le remplace ; l'ancien est alors refusé.

**Refus**

| Code | `detail` | Cas |
|---|---|---|
| 401 | `"Login ou mot de passe incorrect."` | Même réponse pour un login inconnu et un mot de passe faux. L'échec est enregistré |
| 401 | `"Connexion absente ou expirée : reconnectez-vous."` | Rafraîchissement sans connexion ouverte |
| 429 | `{"code": "COMPTE_BLOQUE", "message", "bloque_jusqu_au"}` et `Retry-After` | Après 5 échecs successifs, pendant 5 minutes (RG-03) ; compteur commun à la connexion et au changement de mot de passe |
| 422 | `{"code": "MOT_DE_PASSE_ACTUEL_FAUX", "message"}` | Changement de mot de passe |
| 422 | texte | Login déjà pris, valeur refusée par la base |
| 422 | liste | Corps invalide |

Changer de mot de passe ferme toutes les autres connexions du compte ; celle qui fait la demande reste ouverte.

---

### 3.13 `GET /api/projets` (CU 0.2)

Projets dont l'utilisateur est responsable ou participant (RG-05), du plus récent au plus ancien ; `[]` s'il n'y en a pas.

```json
[{
  "id_projet": "00000000-0000-0000-0000-0000000000a1", "nom": "Projet de test", "description": "Projet créé par le seed",
  "type_base": "generic", "date_creation": "2026-12-29T14:00:00Z",
  "est_responsable": true, "est_concepteur": true, "est_relecteur": false
}]
```

---

### 3.14 `POST /api/projets/{id_projet}/participants` (CU 1.2)

Ajoute un compte **existant** au projet, avec au moins un rôle (RG-06).

**Droits** : responsable du projet.

**Entrée** : `id_projet` (chemin, UUID), `Authorization` (en-tête) et le corps :

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `login` | texte | oui | 1 à 50 caractères, comparé **exactement** (casse et espaces compris) |
| `est_concepteur` | booléen | oui | booléen strict : `"true"` et `1` sont refusés |
| `est_relecteur` | booléen | oui | booléen strict ; au moins un des deux rôles à `true` |

```json
{"login": "etranger", "est_concepteur": true, "est_relecteur": false}
```

**Réponse 201**

```json
{"id_utilisateur": "00000000-0000-0000-0000-000000000003", "login": "etranger", "est_concepteur": true,
 "est_relecteur": false, "est_responsable": false, "date_invitation": "2026-12-28T14:58:09.787423Z"}
```

**Écrit en base** : la ligne `participation` et un événement `INVITATION` (`id_utilisateur` = le responsable ; `details` =
`id_utilisateur_invite`, `login`, `est_concepteur`, `est_relecteur`), dans la même transaction. `numero_sequence` ne
change pas : le schéma n'est pas modifié. Le projet est verrouillé, deux invitations simultanées sont donc sérialisées.

**Erreurs**, dans l'ordre des contrôles

| Code | Cas | `detail` |
|---|---|---|
| 401 | Utilisateur non identifié | texte |
| 404 | Projet introuvable | texte `"Projet introuvable."` |
| 403 | N'est pas le responsable | texte |
| 422 | `login` absent, vide ou de plus de 50 caractères ; rôle absent ou non booléen | **liste** |
| 422 | Les deux rôles à `false` | `{"code": "AUCUN_ROLE", "message": "…"}` |
| 422 | Valeur refusée par la base (caractère NUL dans le login) | texte |
| 422 | Aucun compte pour ce login | `{"code": "UTILISATEUR_INCONNU", "message": "…"}` |
| 409 | La personne participe déjà au projet (responsable compris) | `{"code": "DEJA_PARTICIPANT", "message": "…"}` |

Le login est dans le corps : un compte introuvable donne un 422, le 404 ne portant que sur le projet de l'URL. Ici, le 409 n'est
pas une demande de confirmation.

---

### 3.15 `GET /api/projets/{id_projet}/participants` (CU 1.2)

Liste les participants : **le responsable en premier**, puis les autres par `login`.

**Droits** : participant du projet, quel que soit son rôle.

**Réponse 200**

```json
{"id_responsable": "00000000-0000-0000-0000-000000000001",
 "participants": [
  {"id_utilisateur": "00000000-0000-0000-0000-000000000001", "login": "responsable", "est_concepteur": true,
   "est_relecteur": false, "est_responsable": true, "date_invitation": "2026-12-28T14:52:07.099686Z"},
  {"id_utilisateur": "00000000-0000-0000-0000-000000000003", "login": "etranger", "est_concepteur": true,
   "est_relecteur": false, "est_responsable": false, "date_invitation": "2026-12-28T14:58:09.787423Z"}]}
```

**Erreurs** : 401, 404 (projet), 403, 422 (`id_projet` n'est pas un UUID).

---

### 3.16 WebSocket `/api/projets/{id_projet}/temps-reel` (CU 1.2)

Principe : **REST écrit, WebSocket diffuse.** Le canal ne modifie rien : le serveur y pousse les nouvelles de la séance.
Trames texte JSON seulement ; `ws://` en développement, `wss://` derrière HTTPS. Une connexion par **onglet**.

**Ouverture**

1. Le client ouvre le canal, puis envoie **en premier**, sous 5 s :
   `{"type": "auth", "jeton_acces": "eyJ…"}`, le JWT d'accès renvoyé par la connexion (§ 3.12). Il passe dans un message,
   jamais dans l'URL, qui finirait dans les journaux.
2. Le serveur répond `auth_ok`, toujours son premier message :

```json
{"type": "auth_ok", "id_connexion": "c1a5298f-9396-4e2b-8c58-2f1b0c7f9d11", "numero_sequence": 0,
 "roles": {"est_concepteur": true, "est_relecteur": false, "est_responsable": true},
 "connectes": [{"est_concepteur": true, "est_relecteur": false, "est_responsable": true,
                "id_connexion": "c1a5298f-9396-4e2b-8c58-2f1b0c7f9d11",
                "id_utilisateur": "00000000-0000-0000-0000-000000000001", "login": "responsable",
                "id_element": null}],
 "main": {"detenteur": null, "demandes": []}}
```

`main` dit qui a la main et qui la demande (§ 3.21).

`connectes` a une entrée par onglet, **celui du client compris** : regrouper par `id_utilisateur` pour l'affichage.

**Messages du serveur**

| `type` | Contenu | Envoyé à | Quand |
|---|---|---|---|
| `auth_ok` | voir ci-dessus | la nouvelle connexion | après un `auth` accepté |
| `presence`, `deplacement`, `curseur` | voir « Messages éphémères » | les autres | un client les envoie |
| `erreur` | `code`, `message` | l'auteur seul | message refusé |
| `connexion_ouverte` | `connexion` : une entrée de `connectes` | les autres | un onglet arrive |
| `connexion_fermee` | `id_connexion` | les autres | un onglet part |
| `participant_ajoute` | `participant` : les champs du 201 de la route d'invitation (§ 3.14) | toute la séance | après une invitation validée |
| `operation_appliquee` | voir ci-dessous | toute la séance, **auteur compris** | après une modification du schéma validée |
| `roles_modifies` | `participant` : les champs du participant (§ 3.18) | toute la séance | après un changement de rôles |
| `responsable_transmis` | `nouveau_responsable`, `ancien_responsable` : deux participants | toute la séance | après une transmission |
| `main_liberee` | `id_utilisateur`, `motif` (`RENDUE` ; `RETIREE` : par le responsable, ou rôle perdu ; `DECONNEXION` : 30 s d'absence ; `RETRAIT` : personne retirée) | toute la séance, sauf une personne retirée | une prise de main en cours a pris fin |
| `main_modifiee` | `main` : l'état complet, comme dans `auth_ok` | toute la séance | le détenteur ou la liste des demandes a changé (§ 3.21) |
| `main_refusee` | `id_utilisateur` : le demandeur | toute la séance | le responsable a refusé sa demande |
| `version` | `version` : l'état complet, comme dans la liste (§ 3.10) | toute la séance, auteur compris | une version a été soumise (§ 3.25), approuvée ou refusée (§ 3.26) |
| `acces_retire` | `id_projet`, `id_utilisateur` | la personne retirée, sur **tous** ses onglets ; dernier message avant la fermeture 4403 | après son retrait (§ 3.20) |
| `participant_retire` | `id_utilisateur` | les autres | après un retrait (§ 3.20) |
| `discussion` | `discussion` : le fil entier (§ 3.28) | toute la séance, **auteur compris** | un fil vient d'être ouvert ou de changer |

Le client traite `connexion_ouverte` et `connexion_fermee` par `id_connexion`, sans erreur si l'entrée est déjà connue
ou absente (une arrivée simultanée à la sienne peut figurer dans `auth_ok` **et** être annoncée).

À la réception de `roles_modifies` ou `responsable_transmis`, le client met à jour les rôles de **toutes** les entrées
de `connectes` qui portent ce `id_utilisateur`, et ses propres droits si c'est le sien. Le message donne l'état complet.

```json
{"type": "roles_modifies", "participant": {"id_utilisateur": "90acf2a3-56d4-4ee9-9b61-b30aff49c2b4", "login": "sasha_78f9",
 "est_concepteur": false, "est_relecteur": true, "est_responsable": false, "date_invitation": "2026-12-29T17:03:13.570778Z"}}
{"type": "main_liberee", "id_utilisateur": "90acf2a3-56d4-4ee9-9b61-b30aff49c2b4", "motif": "RETIREE"}
```

**Retrait d'un participant (CU 1.4).** Les connexions de la personne sur ce projet reçoivent `acces_retire`, puis sont
fermées en 4403 ; ses connexions sur d'autres projets ne sont pas touchées. Les autres reçoivent un `connexion_fermee`
par onglet fermé, puis `participant_retire`, puis `main_liberee` et `main_modifiee` s'il y a lieu. Une connexion qui n'a pas encore reçu
`auth_ok` est fermée en 4403 **sans** `acces_retire` : le front traite donc 4403 même sans ce message.

```json
{"type": "acces_retire", "id_projet": "11ccb456-6aa0-457e-b00f-136ea20dd5eb", "id_utilisateur": "58526d09-cd81-4631-a3d2-6be4d4efcabe"}
{"type": "participant_retire", "id_utilisateur": "58526d09-cd81-4631-a3d2-6be4d4efcabe"}
```

**Messages éphémères** (du client, après `auth_ok`)

Relayés aux **autres** connexions du projet, jamais enregistrés ni garantis (un message peut être abandonné si un client
est lent).

| `type` | Exemple | Droits |
|---|---|---|
| `presence` (élément sélectionné) | `{"type": "presence", "id_element": "tbl_client"}`, ou `null` | tout participant |
| `deplacement` (pendant le glisser, 1 à 50 tables) | `{"type": "deplacement", "numero_sequence": 42, "tables": [{"id": "tbl_client", "x": 130, "y": 42}]}` | concepteur |
| `curseur` | `{"type": "curseur", "x": 512.5, "y": 88}` | tout participant |

`numero_sequence` est le dernier numéro appliqué par l'auteur au moment de l'envoi. Le serveur ajoute l'auteur :

```json
{"type": "presence", "id_connexion": "e07b6c1a-52b4-4d0e-9a59-6b0d3f6f8a02",
 "id_utilisateur": "00000000-0000-0000-0000-000000000001", "id_element": "tbl_client"}
```

La sélection est retenue : un nouvel arrivant la lit dans `connectes[].id_element`.

**Limites** : 8 Kio par message, 30 messages par seconde et par connexion (au-delà, ils sont **ignorés** sans erreur).
Envoyer au plus un message toutes les 50 ms.

Un message refusé reçoit une erreur, à l'auteur seul ; le canal reste ouvert :

```json
{"type": "erreur", "code": "DROIT_INSUFFISANT", "message": "Seul un concepteur peut déplacer une table."}
```

| `code` | Cas |
|---|---|
| `MESSAGE_INVALIDE` | pas du JSON, trame binaire, champ absent, inconnu ou hors limites |
| `TYPE_INCONNU` | `type` inconnu (un second `auth` compris) |
| `MESSAGE_TROP_GROS` | plus de 8 Kio |
| `DROIT_INSUFFISANT` | `deplacement` sans le rôle de concepteur |
| `MAIN_DETENUE` | `deplacement` alors qu'une autre personne a la main (RG-29) |

**Fin d'un déplacement (à appliquer par le front)**

Le client garde deux positions par table : l'**enregistrée** (`GET`, `apres`, `disposition`) et une **temporaire**,
tirée des messages `deplacement`. Il affiche la temporaire si elle existe. Une opération reçue pendant un glisser, un
renommage par exemple, met à jour l'enregistrée sans faire sauter la table ; l'auteur du glisser fait de même.

1. **Au relâchement**, l'auteur annule l'envoi en attente, n'envoie plus de `deplacement` pour ce geste, puis appelle
   `PATCH …/disposition`.
2. À la réception de l'opération `disposition`, chacun enregistre la position, retire la temporaire et retient le
   numéro de l'opération pour chaque table.
3. Un `deplacement` arrivé en retard est **ignoré**, table par table, si son `numero_sequence` est inférieur au numéro
   de la dernière `disposition` de la table (après un `GET`, au numéro du `GET`).
4. À `connexion_fermee`, retirer les positions temporaires venues de cet `id_connexion`.
5. Geste abandonné ou `PATCH` refusé (proposé, à confirmer) : retirer une position temporaire sans nouveau message
   depuis 5 s ; l'auteur qui garde la souris immobile renvoie sa position toutes les 2 s ; chez lui, un refus ramène la
   table à la position enregistrée.

Le serveur ne garde aucune position temporaire.

**`operation_appliquee`**

```json
{"type": "operation_appliquee", "numero_sequence": 43, "cible": "colonne", "action": "modification",
 "id_entite": "col_nom", "id_auteur": "00000000-0000-0000-0000-000000000001", "recharger": false,
 "apres": {"id": "tbl_client", "name": "client", "...": "la table entière"}}
```

| Route | `cible` / `action` | `id_entite` | `apres` | Ce que fait le client |
|---|---|---|---|---|
| `POST …/tables` | `table` / `ajout` | table | la table | ajouter ou remplacer ; recharger si `recharger` (restauration : les relations réapparaissent) |
| `PATCH`, table ou clé primaire | `table` / `modification` | table | table entière | remplacer |
| `PATCH`, colonne | `colonne` / `modification` (aussi pour un ajout ou une suppression de colonne) | colonne | table entière | remplacer la table `apres.id`, retirer les relations d'une colonne disparue |
| `DELETE …/tables` | `table` / `suppression` | table | `null` | retirer la table **et ses relations** |
| `POST …/relations` | `relation` / `ajout` | relation | la relation | ajouter |
| `PUT …/relations` | `relation` / `modification` | relation | la relation | remplacer la relation `apres.id` (ses deux côtés ont pu être échangés, § 3.22) |
| `DELETE …/relations` | `relation` / `suppression` | relation | `null` | retirer |
| `POST …/import` | `projet` / `import` | `null` | `{"tables", "colonnes", "index", "relations"}` (nombres) | `recharger: true` : refaire le `GET` |
| `PATCH …/disposition` | `projet` / `modification` | `null` | `{"disposition": [...]}`, comme `tables` au § 3.17 | déplacer, redimensionner, recolorer |

Une requête refusée (401 à 422) n'envoie rien. Les zones, les notes, le commentaire d'une table et les
index d'une table existante n'ont pas encore de route : ils ne sont pas diffusés.

**Règles à suivre par le client**

1. **Ouverture** : connecter le canal, attendre `auth_ok`, garder les événements en attente, faire le
   `GET /api/projets/{id}`, puis appliquer les événements dont le numéro dépasse celui du `GET`. Il n'y a pas de trou :
   le `GET` lit le numéro **avant** le contenu, et réappliquer une opération est sans effet (`apres` est un état complet).
2. **Chaque opération**, reçue par le canal **ou** par sa propre réponse HTTP, suit la même règle, `local` étant le
   dernier numéro appliqué : `numero <= local`, ignorer ; `numero == local + 1`, appliquer ; `numero > local + 1`,
   garder, et refaire le `GET` si le trou dure plus de 2 s (deux messages peuvent arriver dans le désordre).
3. **Reconnexion** : si `auth_ok.numero_sequence == local`, rien à recharger, sinon reprendre la règle 1.
4. **Modification sans réponse au moment d'une coupure** : recharger **d'abord**, puis renvoyer seulement ce qui manque.
5. **Refus (4xx)** : annuler l'affichage anticipé.

**Fermetures**

| Code | Sens | Réaction du front |
|---|---|---|
| 4401 | `auth` absent, tardif ou mal formé, JWT invalide ou expiré | rafraîchir le JWT (`POST /api/auth/rafraichir`) puis se reconnecter une fois ; si le rafraîchissement échoue, retour à la connexion |
| 4404 | projet inexistant | retour aux projets |
| 4403 | ne participe pas au projet, à l'ouverture ou parce qu'elle vient d'en être retirée | retour aux projets |
| 1013 | client trop lent (256 messages en attente, ou envoi bloqué plus de 10 s) | se reconnecter |
| autre (1006, 1011, 1012…) | coupure, erreur ou redémarrage | se reconnecter après 1 s, 2 s, 4 s… (30 s au plus) |

Contrôles dans l'ordre : 4401, 4404, 4403. Un `id_projet` qui n'est pas un UUID est refusé **avant** l'ouverture.
Après une reconnexion, recharger la liste des participants.

Le JWT est vérifié **à l'ouverture seulement** : son expiration ne ferme pas un canal ouvert, chaque reconnexion exige un
JWT valable. À la déconnexion du compte, **le front ferme ses canaux** : le serveur ne le fait pas.

---

### 3.17 `PATCH /api/projets/{id_projet}/disposition` (CU 1.2)

Enregistre la position, la largeur et la couleur d'une ou plusieurs tables.

**Quand l'appeler** : **au relâchement** de la souris, jamais pendant le glisser (chaque appel ajoute une opération à
l'historique). Un geste sur plusieurs tables = une requête = **une** opération numérotée.

**Droits** : concepteur.

**Entrée**

```json
{"tables": [{"id": "tbl_client", "x": 120.5, "y": 40}, {"id": "tbl_commande", "color": "#8eb7ff"}]}
```

| Champ | Règle |
|---|---|
| `tables` | 1 à 500 entrées, sans doublon |
| `id` | identifiant ChartDB d'une table du schéma courant |
| `x`, `y`, `width` | -999999,99 à 999999,99, arrondis à 2 décimales ; `width` à `null` retire la largeur |
| `color` | `#rrggbb` |

Au moins une propriété par table. Une propriété absente ne change pas ; `x`, `y` et `color` ne peuvent pas être `null` ;
un champ inconnu est refusé.

**Réponse 200** : l'état complet de la disposition des tables touchées.

```json
{"numero_sequence": 3,
 "tables": [{"id": "tbl_client", "x": 120.5, "y": 40.0, "width": null, "color": "#ffb3ba"},
            {"id": "tbl_commande", "x": 0.0, "y": 0.0, "width": null, "color": "#8eb7ff"}]}
```

**Écrit en base** : `table_schema` et une opération `projet` / `modification` (`avant` et `apres` :
`{"disposition": [...]}`). La séance reçoit cette opération (§ 3.16).

**Erreurs** : 401, 404 (projet, texte), 403, 422 (liste), puis 404
`{"code": "TABLE_INTROUVABLE", "message": "…", "ids": ["tbl_x"]}` (inconnue, supprimée ou d'un autre projet) : **rien
n'est écrit**.

---

### 3.18 `PATCH /api/projets/{id_projet}/participants/{id_utilisateur}` (CU 1.3)

Remplace les rôles d'un participant par la combinaison reçue. Le changement vaut **dès la requête suivante** : les rôles
sont relus en base à chaque requête, ils ne sont pas dans le JWT.

**Droits** : responsable du projet. Il peut modifier ses propres rôles, et reste responsable.

**Entrée** : `id_projet` et `id_utilisateur` (la personne visée) dans le chemin, et le corps, **complet** :

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `est_concepteur` | booléen | oui | booléen strict : `"true"` et `1` sont refusés |
| `est_relecteur` | booléen | oui | booléen strict ; au moins un des deux rôles à `true` (RG-06) |

**Réponse 200**

```json
{"participant": {"id_utilisateur": "90acf2a3-56d4-4ee9-9b61-b30aff49c2b4", "login": "sasha_78f9",
                 "est_concepteur": false, "est_relecteur": true, "est_responsable": false,
                 "date_invitation": "2026-12-29T17:03:13.570778Z"},
 "main_liberee": true}
```

`main_liberee` est vrai si une **prise de main en cours** a pris fin.

**Écrit en base** : la ligne `participation` ; si la personne perd le rôle de concepteur, sa prise de main en cours
passe à `TERMINEE` (`date_fin`, `motif_fin` = `RETIREE`) et sa demande en attente à `ANNULEE` ; un événement
`CHANGEMENT_ROLES` (`id_utilisateur` = le responsable ; `details` = `id_utilisateur_concerne`, `avant`, `apres`). Tout
est dans la même transaction. `numero_sequence` ne change pas.

**Diffusé à la séance** : `roles_modifies`, puis `main_liberee` et `main_modifiee` s'il y a lieu (§ 3.16).

**Erreurs**, dans l'ordre des contrôles (rien n'est écrit)

| Code | Cas | `detail` |
|---|---|---|
| 401 | Utilisateur non identifié | texte |
| 404 | Projet introuvable | texte `"Projet introuvable."` |
| 403 | N'est pas le responsable | texte |
| 422 | Rôle absent ou non booléen ; `id_utilisateur` qui n'est pas un UUID | **liste** |
| 422 | Les deux rôles à `false` (pour retirer quelqu'un : CU 1.4) | `{"code": "AUCUN_ROLE", "message": "…"}` |
| 404 | La personne ne participe pas au projet | `{"code": "PARTICIPANT_INTROUVABLE", "message": "…"}` |
| 422 | Valeur refusée par la base | texte |

---

### 3.19 `PUT /api/projets/{id_projet}/responsable` (CU 1.3)

Transmet le rôle de responsable, unique (RG-04), à un autre participant, **en deux appels**.

**Droits** : responsable du projet.

**Entrée**

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `id_utilisateur` | UUID | oui | futur responsable : déjà participant, autre que soi |
| `confirme_transmission` | booléen | non (`false`) | booléen strict ; `true` pour confirmer, après un 409 |

**Premier appel, sans confirmation : 409**, rien n'est modifié ni diffusé.

```json
{"detail": {"code": "CONFIRMATION_REQUISE",
            "message": "Vous ne serez plus responsable du projet. Confirmez la transmission.",
            "nouveau_responsable": {"id_utilisateur": "90acf2a3-56d4-4ee9-9b61-b30aff49c2b4", "login": "sasha_78f9"},
            "roles_ancien_apres": {"est_concepteur": true, "est_relecteur": false}}}
```

**Second appel**, avec `"confirme_transmission": true` **dans le corps** : **200**

```json
{"id_responsable": "90acf2a3-56d4-4ee9-9b61-b30aff49c2b4",
 "ancien_responsable": {"id_utilisateur": "5e08f260-e952-4bce-b83c-808df34342c8", "login": "camille_78f9",
                        "est_concepteur": true, "est_relecteur": false, "est_responsable": false,
                        "date_invitation": "2026-12-29T17:03:13.520803Z"}}
```

Le nouveau responsable **garde ses rôles**. L'ancien reste participant, reçoit le rôle de concepteur et garde celui de
relecteur s'il l'avait.

**Écrit en base** : `projet.id_responsable`, la `participation` de l'ancien et un événement `CHANGEMENT_ROLES`
(`id_utilisateur` = l'ancien responsable ; `details` = `ancien_responsable`, `nouveau_responsable`, `avant` et `apres`,
qui sont les rôles de l'ancien). `numero_sequence` ne change pas.

**Diffusé à la séance** : `responsable_transmis` (§ 3.16).

**Erreurs**, dans l'ordre des contrôles (rien n'est écrit)

| Code | Cas | `detail` |
|---|---|---|
| 401 | Utilisateur non identifié | texte |
| 404 | Projet introuvable | texte `"Projet introuvable."` |
| 403 | N'est pas le responsable | texte |
| 422 | Corps invalide | **liste** |
| 422 | Se désigne soi-même | `{"code": "DEJA_RESPONSABLE", "message": "…"}` |
| 422 | La personne désignée ne participe pas au projet (l'inviter d'abord, CU 1.2) | `{"code": "NON_PARTICIPANT", "message": "…"}` |
| 409 | Sans confirmation | objet ci-dessus |
| 422 | Valeur refusée par la base | texte |

---

### 3.20 `DELETE /api/projets/{id_projet}/participants/{id_utilisateur}` (CU 1.4)

Retire une personne du projet. Son accès cesse **dès la requête suivante**, et ses connexions temps réel sont fermées.
Ses contributions (opérations, versions, messages, décisions) restent (RG-07). Elle peut être invitée de nouveau (§ 3.14).

**Droits** : responsable du projet.

**Entrée** : `id_projet` et `id_utilisateur` (la personne à retirer) dans le chemin. Ni corps, ni confirmation côté
serveur : **le front demande confirmation avant d'appeler**.

**Réponse 200**

```json
{"id_utilisateur": "58526d09-cd81-4631-a3d2-6be4d4efcabe", "main_liberee": false}
```

`main_liberee` est vrai si une **prise de main en cours** a pris fin.

**Écrit en base** : la ligne `participation` est **supprimée** ; la prise de main en cours de la personne passe à
`TERMINEE` (`date_fin`, `motif_fin` = `RETRAIT`) et sa demande en attente à `ANNULEE` (RG-28) ; un événement `RETRAIT`
(`id_utilisateur` = le responsable ; `details` = `id_utilisateur_concerne`, `login`, `avant`). Tout est dans la même
transaction. `numero_sequence` ne change pas.

**Diffusé à la séance** : `acces_retire`, puis `participant_retire`, puis `main_liberee` et `main_modifiee` s'il y a lieu (§ 3.16).

**Erreurs**, dans l'ordre des contrôles (rien n'est écrit)

| Code | Cas | `detail` |
|---|---|---|
| 401 | Utilisateur non identifié | texte |
| 404 | Projet introuvable | texte `"Projet introuvable."` |
| 403 | N'est pas le responsable | texte |
| 422 | `id_utilisateur` qui n'est pas un UUID | **liste** |
| 404 | La personne ne participe pas au projet (déjà retirée, par exemple) | `{"code": "PARTICIPANT_INTROUVABLE", "message": "…"}` |
| 409 | La personne est le responsable, y compris soi-même : transmettre d'abord le rôle (§ 3.19) | `{"code": "RESPONSABLE_NON_RETIRABLE", "message": "…"}` |
| 422 | Valeur refusée par la base | texte |

Ici, le 409 n'est pas une demande de confirmation.

---

### 3.21 Prise de main (CU 2.6 et 2.7)

Un concepteur demande la main, le responsable répond. Tant que quelqu'un a la main, **lui seul modifie le schéma**,
responsable compris (RG-29). Une seule personne l'a à la fois dans un projet (RG-28). Une simple demande ne bloque rien.

| Route | Effet | Droits | Succès |
|---|---|---|---|
| `POST /api/projets/{id_projet}/main/demandes` | demander la main ; le responsable l'obtient aussitôt | concepteur | 201 |
| `DELETE /api/projets/{id_projet}/main/demandes/moi` | annuler sa propre demande | participant | 200 |
| `POST /api/projets/{id_projet}/main/demandes/{id_prise}/acceptation` | donner la main ; elle est retirée à celui qui l'avait | responsable | 200 |
| `POST /api/projets/{id_projet}/main/demandes/{id_prise}/refus` | refuser | responsable | 200 |
| `DELETE /api/projets/{id_projet}/main` | rendre la main, ou la retirer | détenteur, ou responsable | 200 |

Aucune n'a de corps. Toutes répondent **le nouvel état complet**, celui de `auth_ok` et de `main_modifiee` :

```json
{"detenteur": {"id_utilisateur": "c3df4e86-bfdf-4c7a-8f35-01dba3a8d64a", "login": "sasha_0612"},
 "demandes": [{"id_utilisateur": "0b552f99-6972-4b22-a0da-f462dab18308", "login": "camille_0b92",
               "id_prise": "6c52af65-384c-45e7-bb7e-ce8c7887ab4d", "date_demande": "2026-12-30T13:22:11.506105Z"}]}
```

`detenteur` est `null` quand la main est libre ; `demandes` va de la plus ancienne à la plus récente.

**Erreurs** (rien n'est écrit), en plus de 401, 403 et 404 `"Projet introuvable."`

| Code | `detail.code` | Cas |
|---|---|---|
| 409 | `MAIN_DEJA_OBTENUE` | demander alors qu'on a déjà la main |
| 409 | `DEMANDE_DEJA_FAITE` | demander alors qu'on attend déjà une réponse |
| 404 | `DEMANDE_INTROUVABLE` | demande inconnue dans ce projet, ou aucune demande à annuler |
| 409 | `DEMANDE_TRAITEE` | demande déjà acceptée, refusée ou annulée |
| 409 | `MAIN_LIBRE` | rendre ou retirer la main alors que personne ne l'a (double clic, main déjà libérée) |

**Écritures refusées aux autres.** Ajout, modification et suppression de table, ajout, modification et suppression de relation,
disposition et import répondent, avant la validation du corps (sauf l'import, validé d'abord) :

```json
{"detail": {"code": "MAIN_DETENUE", "message": "sasha_0612 a la main : le schéma est en lecture seule pour les autres.",
            "detenteur": {"id_utilisateur": "c3df4e86-bfdf-4c7a-8f35-01dba3a8d64a", "login": "sasha_0612"}}}
```

**Libération automatique (EX-17).** Après 30 s sans **aucun** onglet connecté au projet, la main est libérée (motif
`DECONNEXION`) et une demande en attente est annulée. Recharger la page ne fait donc rien perdre. La main survit à un
redémarrage du serveur : son détenteur a de nouveau 30 s pour se reconnecter. Un client qui n'utilise que les routes,
sans ouvrir le canal, compte comme absent.

**Écrit en base** : une ligne `prise_de_main` par demande, jamais effacée (P4), et les événements `MAIN_ATTRIBUEE` et
`MAIN_LIBEREE` (`details` = `id_utilisateur_concerne`, `motif`). `numero_sequence` ne change pas.

**Diffusé à la séance** : `main_liberee` ou `main_refusee` s'il y a lieu, puis `main_modifiee` (§ 3.16).

---

### 3.22 `PUT /api/projets/{id_projet}/relations/{id_relation}` (suite du CU 2.4)

Change le **nom** ou les **cardinalités** d'une relation (DRAFTDB-84). Dossier V1.6 : § 4.14 et § 5.1.13.

**Droits** : **concepteur** du projet.

**Entrée** : `id_projet` et `id_relation` (chemin), `Authorization` (en-tête), et le corps : la relation **entière** après le
changement, au même format que l'ajout ([§ 3.7](#37-post-apiprojetsid_projetrelations-cu-24)), tous les champs obligatoires.

```json
{
  "id": "rel_cmd_client_01", "name": "fk_commande_client",
  "sourceTableId": "tbl_cmd_001", "sourceFieldId": "col_cmd_client",
  "targetTableId": "tbl_client_001", "targetFieldId": "col_client_id",
  "sourceCardinality": "many", "targetCardinality": "many"
}
```

**Réponse 200** : `{relation, numero_sequence, avertissements}`, comme l'ajout. Les avertissements ne bloquent pas :

| Code | Cas |
|---|---|
| `CLE_ETRANGERE_RETIREE` | la relation devient `many → many` : elle ne crée plus de clé étrangère |
| `CLE_ETRANGERE_AJOUTEE` | la relation quitte `many → many` : elle crée de nouveau une clé étrangère |
| ceux de l'ajout | `TYPE_INCOMPATIBLE`, `TYPE_DIFFERENT`, `RELATION_EN_DOUBLE`, `RELATION_REFLEXIVE` |

**Écrit en base** (une seule transaction) : la ligne `relation`, `projet.numero_sequence` incrémenté, une opération
`modification` (cible `relation`, `donnees_avant` et `donnees_apres` au format ChartDB).

**Erreurs** (dans cet ordre : 401, 404 projet, 403, 409, 422 de forme, 404 relation, 422)

| Code | Cas |
|---|---|
| 401, 404, 403 | comme l'ajout |
| 409 | `MAIN_DETENUE` : un autre a la main (RG-29, § 3.21) |
| 422 | **Corps invalide** (`detail` en liste) |
| 404 | `"Relation introuvable dans ce projet."` : mêmes cas que la suppression (§ 3.8) |
| 422 | **Identifiant** du corps différent de celui du chemin (P3) |
| 422 | **Table ou colonne différente**, ou clé étrangère passée de l'autre côté : supprimer la relation, puis en créer une autre |
| 422 | **Cible ni clé primaire ni unique** (RG-13), seulement si les cardinalités changent et donnent une clé étrangère |
| 422 | **Nom déjà utilisé** par une autre relation du projet, sans tenir compte de la casse (RG-10) |
| 422 | Valeur refusée par la base (caractère NUL) |

**Comportement**

- **Relation importée.** L'import de l'éditeur enregistre une relation depuis la colonne référencée (`one → many`), sans
  contrôle de la cible. Pour la comparer, le serveur la lit dans son propre sens (clé étrangère en source) : la renommer
  n'est donc pas un changement de tables. Elle est ensuite enregistrée dans ce sens. Un corps `one → many` est lu de la même façon.
- **Mêmes valeurs qu'avant** : 200, `avertissements` vide, `numero_sequence` inchangé. Rien n'est écrit ni diffusé.
- Une relation importée dont la cible n'est pas unique peut toujours être renommée, ou passer en `many → many`.

---

### 3.23 `GET /api/projets/{id_projet}/coherence` (CU 2.5)

Parcourt **tout** le schéma actuel et liste ses problèmes (dossier V1.6, § 4.16). Le schéma n'est **jamais modifié** :
aucune opération n'est numérotée, rien n'est diffusé, et une prise de main n'empêche pas de vérifier.

**Droits** : tout **participant** du projet, relecteur compris.

**Entrée** : `id_projet` (chemin), `Authorization` (en-tête). Ni corps ni paramètre.

**Réponse 200** : deux listes, vides s'il n'y a aucun problème, et `numero_sequence`, l'état vérifié (RG-16).

```json
{
  "numero_sequence": 12,
  "erreurs": [
    { "code": "CIBLE_NON_UNIQUE", "id_element": "rel_cmd_client_01",
      "message": "La relation 'fk_cmd' référence client.nom, qui n'est ni unique ni clé primaire à elle seule : la clé étrangère sera refusée dans le script SQL (RG-13)." }
  ],
  "avertissements": [
    { "code": "TABLE_SANS_CLE_PRIMAIRE", "id_element": "tbl_journal",
      "message": "La table 'journal' n'a aucune colonne clé primaire (RG-12)." }
  ]
}
```

**Erreurs** : le script SQL échouerait.

| `code` | Cas | `id_element` |
|---|---|---|
| `NOM_EN_DOUBLE` | même nom, sans tenir compte de la casse, pour deux tables d'un schéma SQL, deux colonnes d'une table ou deux relations (RG-10) | l'élément en trop |
| `TYPE_INCOMPATIBLE` | types incompatibles aux deux bouts d'une clé étrangère (RG-13) | la relation |
| `CIBLE_NON_UNIQUE` | la colonne référencée n'est ni unique ni clé primaire simple (RG-13) ; possible après un import | la relation |

**Avertissements** : à regarder, sans être bloquants.

| `code` | Cas | `id_element` |
|---|---|---|
| `TABLE_SANS_CLE_PRIMAIRE` | table ou vue sans clé primaire (RG-12) | la table |
| `NOM_RESERVE`, `NOM_A_PROTEGER` | mot réservé de MySQL ou de PostgreSQL, nom à mettre entre guillemets (§ 2) | la table ou la colonne |
| `TYPE_DIFFERENT` | types différents mais compatibles (RG-13) | la relation |
| `RELATION_EN_DOUBLE` | deux relations entre les mêmes colonnes | la seconde relation |
| `TYPE_INCONNU` | type absent de la liste admise pour le dialecte du projet (RG-11) ; possible après un import | la colonne |
| `COLONNE_ORPHELINE` | colonne isolée : ni clé primaire, ni unique, ni reliée par une relation, ni couverte par un index | la colonne |

**Écrit en base** : une ligne `VERIFICATION` dans `evenement_journal` (`numero_sequence`, `nb_erreurs`, `nb_avertissements`).

**Refus** : 401 (non identifié), 404 (projet introuvable), 403 (non-participant).

**Comportement**

- Les éléments supprimés ne sont pas vérifiés (RG-15).
- Une relation importée (`one → many`) est lue dans le sens du serveur, comme au § 3.22.
- Une relation `many → many` n'a pas de clé étrangère : ni sa cible ni ses types ne sont contrôlés.
- Une relation réflexive (hiérarchie) n'est pas signalée ici : c'est un choix normal, déjà annoncé à sa création.

---

### 3.24 `POST /api/projets/{id_projet}/scripts/creation` (CU 3.7)

Exporte le schéma en SQL (DRAFTDB-31) : un script qui recrée tout le schéma sur une base **vide**. Il est conservé,
inscrit au journal, et **jamais exécuté** par l'application.

**Droits** : **responsable** du projet (RG-21).

**Entrée** : `id_projet` (chemin), `Authorization` (en-tête), et le corps :

| Champ | Type | |
|---|---|---|
| `dialecte` | `"mysql"` ou `"postgresql"` | obligatoire |
| `id_version` | UUID ou `null` | la version à exporter ; absent ou `null` : l'état courant |

**Réponse 201**

```json
{
  "id_script": "…", "nature": "CREATION", "dialecte": "postgresql",
  "nom_fichier": "boutique_v3_postgresql_20261231-101500.sql",
  "contenu": "-- Boutique, version 3 (Livraison)\n…",
  "date_generation": "2026-12-31T10:15:00Z",
  "id_version_depart": null, "id_version_arrivee": "…",
  "pertes": [],
  "avertissements": [
    { "code": "TYPE_REMPLACE", "id_element": "col_ip",
      "message": "Le type 'inet' de poste.ip est remplacé par varchar(43)." }
  ]
}
```

**Avertissements** : ce qui diffère du schéma dessiné. Le script reste exécutable.

| `code` | Cas |
|---|---|
| `TYPE_REMPLACE` | type sans équivalent dans le SGBD choisi |
| `TYPE_ADAPTE` | type accordé à la colonne référencée, ou raccourci pour tenir dans une clé (MySQL) |
| `DEFAUT_IGNORE` | valeur par défaut que le SGBD refuserait, ou expression non reconnue |
| `AUTO_INCREMENT_IGNORE` | colonne non entière ; en MySQL, seconde colonne ou colonne hors d'une clé |
| `INDEX_IGNORE`, `INDEX_ADAPTE` | type non indexable ; méthode d'index qui ne convient pas |
| `CLE_ETRANGERE_IGNOREE` | la cible n'a plus de clé dans le SGBD choisi |
| `RELATION_SANS_CLE_ETRANGERE` | relation plusieurs à plusieurs : il faut une table d'association |
| `VUE_IGNOREE` | vue : ChartDB n'en connaît pas la requête |
| `TABLE_RENOMMEE`, `TABLE_SANS_COLONNE` | MySQL : homonymes de deux schémas ; table vide |

**Erreurs** (dans cet ordre)

| Code | Cas |
|---|---|
| 401, 404, 403 | non identifié ; projet introuvable ; non-participant ou non-responsable |
| 422 | corps invalide (`detail` en liste) |
| 404 | version introuvable, ou d'un autre projet |
| 422 | `SCHEMA_VIDE` : aucune table |
| 422 | `SCHEMA_INCOHERENT` : le script échouerait. `detail.erreurs` liste les erreurs de la vérification (§ 3.23) |

**Écrit en base** : une ligne `script_sql`, un événement `EXPORT`, et pour l'état courant une version `AUTOMATIQUE`
(RG-22), reprise si elle fige déjà ce numéro de séquence. Aucune opération, rien n'est diffusé.

**Comportement**

- **Déterministe** : même schéma et même SGBD, même `contenu`. Seul `nom_fichier` porte la date.
- Noms toujours protégés. Clés étrangères en fin de script : l'ordre des tables est libre, les cycles passent.
- Une valeur par défaut n'est jamais recopiée : elle est analysée, contrôlée, puis réécrite (RG-23).

---

### 3.25 `POST /api/projets/{id_projet}/versions/{id_version}/soumission` (CU 3.4)

Soumet une version nommée à l'approbation d'un relecteur : elle passe de `BROUILLON` à `EN_ATTENTE` (RG-19). Le schéma
n'est pas modifié : aucune opération n'est numérotée, et une prise de main n'empêche pas de soumettre.

**Droits** : **concepteur** du projet.

**Entrée** : `id_projet` et `id_version` (chemin, UUID), `Authorization` (en-tête). Pas de corps.

**Réponse 200** : la version, avec les champs de la liste (§ 3.10).

```json
{
  "id_version": "9c4f7a21-28f8-479f-bc55-d7e5cf1053b3",
  "id_projet": "732d4d02-1f98-4b94-9e6c-1e2da86db8f8",
  "nature": "NOMMEE",
  "numero": 1,
  "nom": "V1 avant revue",
  "description": "Schéma initial avec la table client",
  "statut": "EN_ATTENTE",
  "numero_sequence": 0,
  "date_creation": "2026-12-31T11:20:35.871868Z",
  "id_auteur": "d853d375-3b20-4538-baef-b7b55badfd21",
  "date_soumission": "2026-12-31T11:20:35.885723Z",
  "id_soumetteur": "d853d375-3b20-4538-baef-b7b55badfd21",
  "soumetteur": "camille_fa13",
  "decision": null
}
```

**Erreurs** (rien n'est écrit ; dans cet ordre)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | `"Projet introuvable."` |
| 403 | N'est pas concepteur du projet |
| 422 | `id_projet` ou `id_version` n'est pas un UUID (`detail` en liste) |
| 404 | Version inexistante ou d'un autre projet : `"Version introuvable."` |
| 409 | `STATUT_INVALIDE` : version automatique, ou déjà soumise, approuvée ou refusée |
| 409 | `AUCUN_RELECTEUR` : aucun participant n'a le rôle de relecteur |

```json
{"detail": {"code": "STATUT_INVALIDE", "message": "Seule une version nommée au statut brouillon peut être soumise."}}
```

**Écrit en base** (une seule transaction, projet verrouillé) : `statut`, `date_soumission` et `id_soumetteur` de la
version, et un événement `SOUMISSION` au journal (`details` = `id_version`, `numero`, `nom`). De deux soumissions
simultanées, une seule passe.

**Diffusé à la séance** : `{"type": "version", "version": …}`, avec la même version que la réponse (§ 3.16). C'est ainsi
que les relecteurs connectés sont prévenus ; les autres la trouvent `EN_ATTENTE` dans la liste.

---

### 3.26 `POST /api/projets/{id_projet}/versions/{id_version}/decision` (CU 3.5)

Un relecteur approuve ou refuse une version `EN_ATTENTE`. La décision est **définitive** : une seule par version, jamais
modifiée (RG-20). Seule une version approuvée pourra servir d'arrivée à une migration (EX-15). Le schéma n'est pas
modifié : aucune opération n'est numérotée, et une prise de main n'empêche pas de décider.

**Droits** : **relecteur** du projet. Le responsable ne décide que s'il a ce rôle.

**Entrée** : `id_projet` et `id_version` (chemin, UUID), `Authorization` (en-tête), et le corps :

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `verdict` | `"APPROUVEE"` ou `"REFUSEE"` | oui | |
| `motif` | texte ou `null` | pour un refus (RG-20) | bords épurés, 1000 caractères au plus ; vide = absent |

```json
{"verdict": "REFUSEE", "motif": "La table client n'a pas de clé primaire."}
```

**Réponse 201** : la version, avec les champs de la liste (§ 3.10). `statut` prend la valeur du verdict.

```json
{
  "id_version": "5110e05d-0059-44f1-aef2-8acb0dc4e9f5",
  "id_projet": "5a7b744a-55cd-431b-9bdf-b5881866e8f3",
  "nature": "NOMMEE",
  "numero": 1,
  "nom": "V1 avant revue",
  "description": "Schéma initial avec la table client",
  "statut": "REFUSEE",
  "numero_sequence": 0,
  "date_creation": "2026-12-31T11:26:25.808700Z",
  "id_auteur": "89722f66-7635-4ec6-b49c-f7ac0a61cd3c",
  "date_soumission": "2026-12-31T11:26:25.824234Z",
  "id_soumetteur": "89722f66-7635-4ec6-b49c-f7ac0a61cd3c",
  "soumetteur": "camille_6039",
  "decision": {
    "verdict": "REFUSEE",
    "motif": "La table client n'a pas de clé primaire.",
    "date_decision": "2026-12-31T11:26:25.862766Z",
    "id_relecteur": "d5f3878e-2f68-4600-bac8-6530e94c8453",
    "relecteur": "sasha_6039"
  }
}
```

**Erreurs** (rien n'est écrit ; dans cet ordre)

| Code | Cas |
|---|---|
| 401 | Utilisateur non identifié |
| 404 | `"Projet introuvable."` |
| 403 | N'est pas relecteur du projet |
| 422 | Identifiant qui n'est pas un UUID, `verdict` absent ou inconnu, refus sans motif, motif trop long (`detail` en liste) |
| 404 | Version inexistante ou d'un autre projet : `"Version introuvable."` |
| 409 | `STATUT_INVALIDE` : version pas en attente (brouillon, automatique, ou **déjà décidée**, par un autre relecteur par exemple) |
| 422 | Motif refusé par la base (caractère NUL ; `detail` en texte) |

```json
{"detail": {"code": "STATUT_INVALIDE", "message": "Cette version n'attend pas de décision : non soumise, ou déjà décidée."}}
```

**Écrit en base** (une seule transaction, projet verrouillé) : une ligne `decision`, le `statut` de la version, et un
événement `DECISION` au journal (`details` = `id_version`, `numero`, `nom`, `verdict`). De deux décisions simultanées,
la première passe, la seconde reçoit 409 ; la contrainte `uq_decision_version` le garantit aussi en base.

**Diffusé à la séance** : `{"type": "version", "version": …}`, avec la même version que la réponse (§ 3.16).

---

### 3.27 `POST /api/projets/{id_projet}/scripts/migration` (CU 3.6)

Produit le script qui fait passer une base d'une version à une autre (DRAFTDB-30) : il renomme, crée, modifie et
supprime ce qu'il faut. Il est conservé, inscrit au journal, et **jamais exécuté** par l'application.

**Droits** : **responsable** du projet (RG-21).

**Entrée** : `id_projet` (chemin), `Authorization` (en-tête), et le corps :

| Champ | Type | |
|---|---|---|
| `dialecte` | `"mysql"` ou `"postgresql"` | obligatoire |
| `id_version_depart` | UUID | l'état de la base à migrer, quel que soit le statut de la version |
| `id_version_arrivee` | UUID | une version **approuvée** (EX-15) |
| `pertes_confirmees` | booléen | `false` par défaut |

**Réponse 201** : le même objet qu'à l'export (§ 3.24), avec `nature` = `"MIGRATION"`, les deux versions et les `pertes`
confirmées.

**Deux temps** (EX-04, RG-23). Si le script détruit ou réduit des données, le premier appel répond 409 et n'écrit rien.
L'éditeur affiche la liste, puis renvoie la même demande avec `pertes_confirmees: true`.

```json
{"detail": {
  "code": "PERTES_A_CONFIRMER",
  "message": "Ce script supprime ou réduit des données : confirmer pour le produire.",
  "pertes": [{"code": "COLONNE_SUPPRIMEE", "id_element": "col_tel",
              "message": "La colonne client.tel et ses données sont supprimées."}]
}}
```

| `code` d'une perte | Cas |
|---|---|
| `TABLE_SUPPRIMEE`, `COLONNE_SUPPRIMEE` | l'élément n'est plus dans la version d'arrivée |
| `TAILLE_REDUITE` | type plus petit (`varchar(50)` vers `varchar(20)`, `bigint` vers `int`) |
| `TYPE_MODIFIE` | changement de famille de type : des valeurs peuvent ne pas être converties |
| `VALEUR_RETIREE` | valeur retirée d'une énumération |

**Avertissements** propres à la migration, en plus de ceux de l'export : `VALEUR_OBLIGATOIRE` (colonne devenue
obligatoire), `UNICITE_AJOUTEE` et `SEQUENCE_A_RECALER`. Le script peut échouer selon les données ; il ne les lit pas.

**Erreurs** (dans cet ordre)

| Code | Cas |
|---|---|
| 401, 404, 403 | non identifié ; projet introuvable ; non-participant ou non-responsable |
| 422 | corps invalide (`detail` en liste) ; `VERSIONS_IDENTIQUES` |
| 404 | une des versions est introuvable, ou d'un autre projet |
| 409 | `VERSION_NON_APPROUVEE` : la version d'arrivée |
| 422 | `SCHEMA_INCOHERENT` : une des versions ; `detail.erreurs` les liste (§ 3.23) |
| 409 | `PERTES_A_CONFIRMER` |

**Écrit en base** : une ligne `script_sql` (avec `pertes_signalees`) et un événement `EXPORT`. Rien n'est diffusé.

**Comportement**

- Un élément est reconnu par son **identifiant** : renommé, il est renommé dans la base et garde ses données. Un
  réimport du dump donne de nouveaux identifiants : tout serait alors supprimé puis recréé, et annoncé comme tel.
- En **PostgreSQL**, le script est une transaction : s'il échoue, rien ne change. **MySQL** valide chaque instruction :
  faire une sauvegarde avant.
- Une valeur trop grande est **refusée**, jamais coupée (MySQL : en mode strict, celui par défaut).
- Sans différence de structure, le script ne contient que des commentaires.

---

### 3.28 Ouvrir et lister les discussions (CU 2.8)

Une discussion est un fil de messages rattaché à **une table ou une colonne**, par son identifiant (RG-25) : elle suit
l'élément renommé et reste quand il est supprimé (EX-12). Un élément peut porter plusieurs fils. Tout participant peut
lire et écrire, quel que soit son rôle, **même pendant une prise de main** (RG-29).

| Route | Corps | Succès |
|---|---|---|
| `POST /api/projets/{id_projet}/discussions` | `id_element` (1 à 25), `contenu` (1 à 2000 caractères, bords épurés) | 201, le fil |
| `GET /api/projets/{id_projet}/discussions` | aucun | 200, la liste de **tous** les fils du projet, du plus ancien au plus récent ; `[]` s'il n'y en a pas |

```json
{"id_discussion": "f6942442-cde8-4f92-a3d1-fd326d82bb3e", "id_projet": "82ee196f-0d0b-4082-b0e7-3cfc6a8e6c61",
 "id_element": "c_cli_nom_5956de7d51d64b3",
 "element": {"nature": "COLONNE", "nom": "nom", "nom_table": "client", "supprime": false},
 "statut": "OUVERTE", "date_ouverture": "2026-12-31T11:20:11.306072Z",
 "messages": [{"id_message": "a4aeb949-133b-4a87-bc83-f27de921125d", "nature": "MESSAGE",
               "contenu": "Nom complet ou nom de famille ?", "date_envoi": "2026-12-31T11:20:11.306072Z",
               "id_auteur": "27a09b21-7c9e-41fb-9775-2a6bb60c4a24", "auteur": "e2e-relecteur-deaef900a2ce"}]}
```

- `element` : `nature` (`TABLE` ou `COLONNE`), nom **actuel** (le dernier connu si `supprime` est vrai) et `nom_table`,
  la table d'une colonne (`null` pour une table).
- `statut` : `OUVERTE` ou `REGLEE`. `messages` : dans l'ordre d'envoi, `nature` valant `MESSAGE`, `CLOTURE` ou
  `REOUVERTURE` ; `auteur` est le login, donné même si la personne a quitté le projet. L'auteur du fil est celui du
  premier message.

**Erreurs** (rien n'est écrit), en plus de 401, 404 `"Projet introuvable."` et 403

| Code | `detail` | Cas |
|---|---|---|
| 422 | liste | `id_element` ou `contenu` absent, vide ou trop long |
| 404 | `ELEMENT_INTROUVABLE` (`detail.code`) | élément inconnu, supprimé, ou d'un autre projet (son existence n'est pas révélée) |
| 422 | texte | valeur refusée par la base (caractère NUL) |

**Écrit en base** : une ligne `discussion` et une ligne `message`. Ni opération, ni `numero_sequence`, ni événement au
journal : le fil garde lui-même qui a écrit et quand.

**Diffusé à la séance**, auteur compris : `{"type": "discussion", "discussion": {…}}`, le fil entier, comme la réponse. Le
client remplace le fil qui porte cet `id_discussion`, ou l'ajoute. Deux annonces proches peuvent arriver **dans le
désordre** : un fil ne fait que s'allonger, garder donc la version qui a le plus de `messages`.

---

### 3.29 Répondre dans une discussion (CU 2.9)

`POST /api/projets/{id_projet}/discussions/{id_discussion}/messages`, corps `{"contenu": "…"}` (1 à 2000 caractères, bords
épurés). Ouvert à tout participant, même pendant une prise de main, et même si l'élément a été supprimé (RG-25).

**Succès : 201**, le fil entier (§ 3.28), la réponse en dernier dans `messages`. Il est diffusé à la séance (`discussion`).

**Erreurs** (rien n'est écrit), en plus de 401, 404 `"Projet introuvable."` et 403

| Code | `detail` | Cas |
|---|---|---|
| 422 | liste | `contenu` absent, vide ou trop long ; `id_discussion` n'est pas un UUID |
| 404 | `DISCUSSION_INTROUVABLE` (`detail.code`) | discussion inconnue, ou d'un autre projet |
| 409 | `DISCUSSION_REGLEE` (`detail.code`) | discussion réglée : il faut d'abord la rouvrir (RG-27) |
| 422 | texte | valeur refusée par la base (caractère NUL) |

**Écrit en base** : une ligne `message` (`MESSAGE`), datée de son écriture.

---

### 3.30 Clôturer une discussion (CU 2.10)

`POST /api/projets/{id_projet}/discussions/{id_discussion}/cloture`, corps `{"decision": "…"}`. `decision` est facultative
(2000 caractères au plus, bords épurés ; absente, vide ou `null` : pas de décision), mais le corps est requis : envoyer
`{}`. Ouvert à tout participant, même pendant une prise de main, et même si l'élément a été supprimé.

**Succès : 200**, le fil entier (§ 3.28) au statut `REGLEE`, avec un dernier message de nature `CLOTURE` : son `contenu` est
la décision ou `null`, son auteur et sa date disent qui a clôturé et quand. Il est diffusé à la séance (`discussion`). Rien
n'est effacé : le fil reste dans la liste.

**Erreurs** (rien n'est écrit), en plus de 401, 404 `"Projet introuvable."` et 403

| Code | `detail` | Cas |
|---|---|---|
| 422 | liste | `decision` trop longue ou qui n'est pas un texte ; `id_discussion` n'est pas un UUID |
| 404 | `DISCUSSION_INTROUVABLE` (`detail.code`) | discussion inconnue, ou d'un autre projet |
| 409 | `DISCUSSION_REGLEE` (`detail.code`) | discussion déjà réglée (double clic, ou quelqu'un vient de la clôturer) |
| 422 | texte | valeur refusée par la base (caractère NUL) |

**Écrit en base** : une ligne `message` (`CLOTURE`), et `discussion.statut`. Répondre et clôturer en même temps passent l'un
après l'autre : aucune réponse ne peut suivre la clôture.

**Discussions d'une version (EX-13).** `GET /api/projets/{id_projet}/discussions?id_version=<uuid>` renvoie les fils **tels
qu'ils étaient à la date de la version**, nommée ou automatique : ceux ouverts avant elle, avec leurs seuls messages
d'alors et le statut d'alors. Même forme que la liste du § 3.28. `element` donne le nom et `supprime` **d'aujourd'hui** :
ceux de l'époque sont dans le diagramme de la version, à retrouver par `id_element`. 404 `VERSION_INTROUVABLE`
(`detail.code`) pour une version inconnue ou d'un autre projet ; 422 si `id_version` n'est pas un UUID. Rien n'est écrit,
pas même au journal : la consultation y est déjà inscrite par le § 3.11.

---

### 3.31 Rouvrir une discussion (CU 2.11)

`POST /api/projets/{id_projet}/discussions/{id_discussion}/reouverture`, corps `{"raison": "…"}`. `raison` est facultative,
avec les mêmes règles que `decision` (§ 3.30) ; envoyer `{}` sans raison. Ouvert à tout participant, même pendant une prise
de main, et même si l'élément a été supprimé.

**Succès : 200**, le fil entier (§ 3.28) au statut `OUVERTE`, avec un dernier message de nature `REOUVERTURE` (`contenu` : la
raison ou `null`). La clôture et sa décision restent dans le fil. Il est diffusé à la séance (`discussion`).

**Erreurs** (rien n'est écrit) : celles du § 3.30, sauf le 409 : `DISCUSSION_OUVERTE`, seule une discussion réglée peut être
rouverte.

**Écrit en base** : une ligne `message` (`REOUVERTURE`), et `discussion.statut`.

---

## 4. Ordre des contrôles, route par route

| Route | Ordre |
|---|---|
| `POST /api/auth/inscription` | 422 (corps) → 422 (login pris) → écriture |
| `POST /api/auth/connexion` | 422 → 429 (rien n'est écrit) → 401 (échec enregistré) → écriture |
| `PUT /api/auth/mot-de-passe` | 401 → 422 (corps) → 429 → 422 (actuel faux, échec enregistré) → écriture |
| `POST /api/projets` | 401 → 422 |
| `GET /api/projets/{id}` | 401 → 404 → 403 |
| `POST …/import` | 401 → 422 (corps) → 404 → 403 → 409 (`MAIN_DETENUE`) → 413 → 409 (confirmation) → écriture (422 si la base refuse) |
| `POST …/tables` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (corps) → 422 (nom, types, identifiants) → écriture (ajout ou restauration) |
| `PATCH …/tables/{id_table}` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (forme du changement) → 404 (table) → 404 (colonne) → 422 (RG-10, RG-11, RG-12, P3) → 409 → écriture |
| `DELETE …/tables/{id_table}` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (paramètres) → 404 (table) → 409 → écriture |
| `POST …/relations` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (corps) → 422 (éléments trouvés et actifs, identifiant libre, source ≠ cible, cible unique, nom libre) → avertissements → écriture |
| `DELETE …/relations/{id_relation}` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (paramètre) → 404 (relation) → écriture |
| `PUT …/relations/{id_relation}` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (corps) → 404 (relation) → 422 (identifiant, tables et colonnes inchangés, cible unique, nom libre) → avertissements → écriture |
| `GET …/coherence` | 401 → 404 → 403 → lecture |
| `POST …/scripts/creation` | 401 → 404 → 403 → 422 (corps) → 404 (version) → 422 (`SCHEMA_VIDE`, `SCHEMA_INCOHERENT`) → écriture |
| `POST …/scripts/migration` | 401 → 404 → 403 → 422 (corps, `VERSIONS_IDENTIQUES`) → 404 (versions) → 409 (`VERSION_NON_APPROUVEE`) → 422 (`SCHEMA_INCOHERENT`) → 409 (`PERTES_A_CONFIRMER`) → écriture |
| `POST …/versions` | 401 → 404 → 403 (participant) → 403 (responsable) → 422 (corps) → 422 (nom pris) → écriture |
| `GET …/versions` | 401 → 404 → 403 → lecture |
| `GET …/versions/{id_version}` | 401 → 404 (projet) → 403 → 404 (version) → lecture et événement `CONSULTATION` |
| `POST …/versions/{id_version}/soumission` | 401 → 404 (projet) → 403 → 422 (identifiant) → 404 (version) → 409 (`STATUT_INVALIDE`) → 409 (`AUCUN_RELECTEUR`) → écriture |
| `POST …/versions/{id_version}/decision` | 401 → 404 (projet) → 403 → 422 (identifiant, corps) → 404 (version) → 409 (`STATUT_INVALIDE`) → écriture (422 si la base refuse) |
| `POST …/participants` | 401 → 404 → 403 → 422 (corps) → 422 (`AUCUN_ROLE`) → 422 (caractère NUL) → 422 (compte inconnu) → 409 → écriture |
| `PATCH …/participants/{id_utilisateur}` | 401 → 404 (projet) → 403 → 422 (corps, identifiant) → 422 (`AUCUN_ROLE`) → 404 (participant) → écriture |
| `PUT …/responsable` | 401 → 404 → 403 → 422 (corps) → 422 (`DEJA_RESPONSABLE`) → 422 (`NON_PARTICIPANT`) → 409 → écriture |
| `DELETE …/participants/{id_utilisateur}` | 401 → 404 (projet) → 403 → 422 (identifiant) → 404 (participant) → 409 (responsable) → écriture |
| `PATCH …/disposition` | 401 → 404 → 403 → 409 (`MAIN_DETENUE`) → 422 (corps) → 404 (tables) → écriture |
| `GET …/participants` | 401 → 404 → 403 → lecture |
| `POST …/main/demandes` | 401 → 404 → 403 → 409 → écriture |
| `DELETE …/main/demandes/moi` | 401 → 404 (projet) → 403 → 404 (demande) → écriture |
| `POST …/main/demandes/{id_prise}/acceptation` et `…/refus` | 401 → 404 (projet) → 403 → 422 (identifiant) → 404 (demande) → 409 → écriture |
| `DELETE …/main` | 401 → 404 → 403 (participant) → 409 → 403 (détenteur ou responsable) → écriture |
| `GET …/discussions` | 401 → 404 (projet) → 403 → 422 (`id_version`) → 404 (version) → lecture |
| `POST …/discussions` | 401 → 404 (projet) → 403 → 422 (corps) → 404 (élément) → écriture |
| `POST …/discussions/{id_discussion}/messages`, `…/cloture` et `…/reouverture` | 401 → 404 (projet) → 403 → 422 (corps, identifiant) → 404 (discussion) → 409 → écriture |
| WebSocket `…/temps-reel` | 4401 → 4404 → 4403 → `auth_ok` |

---

## 5. Écarts et choix par rapport au dossier

Le dossier V1.2 fait foi. Ces points précisent ou complètent ce qu'il dit.

| Sujet | Choix réalisé |
|---|---|
| Refresh token (CU 0.1, 0.2) | Dans un cookie `HttpOnly`, `SameSite=Strict`, `Path=/api/auth`, et non dans le corps JSON : un script ne peut pas le lire |
| Déconnexion et `GET /api/projets` | Deux routes ajoutées, absentes du dossier V1.6 |
| Fermeture des autres connexions (CU 0.3) | Leur refresh token est refusé tout de suite ; leur JWT, vérifié sans lire la base, vaut encore 5 minutes au plus |
| Natures d'événement | `CHANGEMENT_MDP` et `DECONNEXION` ajoutées |
| Erreurs 422 des routes `/api/auth` | Sans le champ `input`, qui recopierait le mot de passe |
| Ordre des contrôles de l'ajout et de la suppression | 401 → 404 (projet) → 403 → 422, obtenu avec une dépendance FastAPI : la validation du corps passe **après** les droits |
| Projet inexistant | 404 sur toutes les routes de projet (le dossier ne prévoit pas ce cas pour l'ajout et la suppression) |
| Table inconnue à la suppression | 404 (le dossier ne prévoit pas ce cas), après les droits |
| Format des liens du 409 de suppression | Le § 5.1.7 laisse `[...]` : `cles_etrangeres` reprend les champs de `DBRelationship`, `index` donne `{id, name}` |
| Confirmation sans lien | Exigée à chaque suppression, comme le diagramme du dossier (fig. 34). Le § 4.5.11 demande de le confirmer avec l'équipe |
| Nom et description d'un projet | Espaces retirés ; description vide enregistrée à `null` (le dossier dit « vide si non donnée ») |
| Nature d'événement `CREATION_PROJET` | Absente de la liste du chapitre 3 : à y ajouter |
| RG-10 | Au sein d'un même schéma SQL (dossier, § 4.2.7), **sans tenir compte de la casse** ; règles de nommage (refus et avertissements) d'après le cahier des charges, § 3.3.1.4 : à faire valider par le client |
| RG-11 | Types de colonnes limités aux listes de ChartDB v1.20.1 selon le dialecte du projet (CU 2.1 étape 3) : 422 à l'ajout, avertissement à l'import |
| RG-09 et P3 | Un identifiant supprimé peut resservir pour **restaurer** sa table dans le même projet (annuler une suppression) ; les autres cas restent refusés |
| Version à l'import | Aucune (dossier, § 4.2.5) : `import_dump.id_version_produite` reste vide |
| Main tenue par un autre (RG-29) | Le dossier laisse le code « à définir » : 409 `MAIN_DETENUE`, avec le détenteur. S'applique à toute écriture du schéma, import compris, et au responsable. La création d'une version, qui ne modifie pas le schéma, reste possible |
| Le responsable demande la main (CU 2.6) | Il l'obtient aussitôt, sans se répondre à lui-même : non prévu par le dossier |
| Demande d'un absent (CU 2.6) | Annulée après 30 s sans connexion, comme la main : le dossier ne parle que du détenteur |
| Délai de 30 s (RG-28) | Compté depuis la fermeture du dernier onglet sur le projet, vérifié chaque seconde ; il repart en entier au redémarrage du serveur. Valeur « à valider avec le client » (cahier des charges) |
| Natures d'événement (CU 2.6, 2.7) | `MAIN_ATTRIBUEE` et `MAIN_LIBEREE` ajoutées ; demandes, refus et annulations sont dans `prise_de_main` |
| Sens d'une relation (CU 2.4) | Source = colonne qui porte la clé étrangère (côté many), cible = colonne référencée. L'éditeur retourne la relation si besoin, le serveur n'inverse rien |
| Compatibilité de types (RG-13) | Non définie par le dossier : familles de types (`FAMILLES_TYPES`), avertissement `TYPE_INCOMPATIBLE` ou `TYPE_DIFFERENT`, jamais de refus. Nom `TYPE_DIFFERENT` proposé |
| Identifiant de relation (P3) | La fiche dit « déjà utilisé dans le projet » ; la clé primaire de `relation` est globale, le refus l'est donc aussi. Pas de restauration |
| Nom d'une relation (RG-10) | Unique par projet sans tenir compte de la casse ; une relation masquée par la suppression de sa table réserve son nom |
| Cible d'une relation | `unique` de la colonne ou clé primaire simple ; une clé primaire composite et un index unique mono-colonne ne comptent pas |
| Modification d'une relation | Le dossier V1.6 (§ 4.14) fait foi. Ajout : une relation importée en `one → many` est lue, puis enregistrée, dans le sens du serveur |
| Suppression d'une relation | Décrite par le dossier V1.6 (§ 4.15) : un seul appel sans confirmation ; la ligne `relation` est **retirée** (la table `relation` n'a pas de date de suppression et P4 ne vise que les tables et les colonnes), l'état avant reste dans l'opération ; nom et identifiant redeviennent libres (annuler = renvoyer la relation par `POST`) ; 404 pour une relation masquée par la suppression de sa table |
| Colonnes orphelines (CU 2.5) | Définition du dossier V1.6 (§ 4.16.4). Une colonne unique n'est pas isolée : MySQL et PostgreSQL l'indexent. Toute colonne ordinaire (un libellé, un prix) est donc signalée : règle à revoir si le bruit gêne |
| Droit de vérifier (CU 2.5) | Tout participant (dossier V1.6, § 4.16) |
| Alertes de la vérification (CU 2.5) | Codes du dossier V1.6 (§ 4.16.4), plus `TYPE_DIFFERENT`, `RELATION_EN_DOUBLE` et `NOM_EN_DOUBLE` pour les relations, déjà signalés à l'ajout d'une relation |
| Export SQL (CU 3.7) | Le dossier V1.6 ne le détaille pas (cahier des charges, § 3.4.7). Choix à valider : noms de route et de codes ; schéma incohérent refusé ; toute version exportable, quel que soit son statut ; type sans équivalent remplacé et signalé ; table d'association non créée pour une relation plusieurs à plusieurs ; sqlglot sert à analyser les valeurs par défaut, les types suivent une table écrite à la main |
| Migration (CU 3.6) | Le dossier V1.6 ne détaille pas la route (cahier des charges, § 3.4.6). Choix à valider : confirmation des pertes en deux appels ; la version de départ peut avoir n'importe quel statut ; événement `EXPORT` au journal, comme l'export ; ce qui peut échouer selon les données est un avertissement, pas une perte |
| Relations et index à la suppression d'une table | Non traités, ils disparaissent du schéma avec leur table (dossier, § 4.5.11) |
| Forme du PATCH (CU 2.2) | Un changement par requête, nature dans `nature`, propriétés d'une colonne dans `champs`, clé primaire dans `ids_colonnes` : **format du front** (`table-changes.ts`), aligné sur lui ; l'alternative (envoyer la table entière et calculer la différence) n'est pas retenue |
| 404 pour la colonne (CU 2.2) | Comme le 404 de la table en CU 2.3 : une autre personne a pu la supprimer entre-temps. À confirmer |
| `avertissement(s)` de `PATCH` | `avertissements` (liste) **et** `avertissement` (premier ou `null`), comme l'ajout, pour le front. Le calcul est produit dès ce cas (le dossier § 4.2.11 et § 5.6.3 le place plus tard) : à confirmer |
| Confirmation d'une suppression de colonne | En **paramètre de requête** (`?confirme_suppression=true`), comme la suppression d'une table et comme l'envoie le front ; le champ du corps reste accepté par compatibilité |
| Index d'une colonne supprimée | Aucune ligne modifiée (document CU 2.2). La table renvoyée par `PATCH` et l'opération l'omettent, mais `GET /api/projets/{id}` et le 409 de CU 2.3 le montrent encore avec un `fieldIds` amputé : leurs fonctions n'ont pas été modifiées |
| Clé primaire (CU 2.2) | Seul l'indicateur des colonnes change ; l'ordre de `ids_colonnes` n'est pas conservé et les index `isPrimaryKey` ne sont pas touchés |
| Colonne supprimée | Son identifiant ne peut pas resservir (P3) : pas de restauration d'une colonne seule |
| Longueurs d'une version | Nom 100 caractères, description 500 : longueurs de `db/01_schema.sql`, le dossier ne les précise pas (§ 4.9.12, à valider) |
| Unicité du nom d'une version (RG-18) | Comparaison **exacte**, casse comprise (contrainte `uq_version_nom`), à la différence des noms de tables (RG-10) |
| Droit de créer une version | Responsable du projet seulement (CU 3.1) ; tout participant peut lister et consulter (CU 3.2) |
| Soumission d'une version (CU 3.4) | Le dossier ne donne que la matrice des droits et RG-19 : route, codes d'erreur, événement `SOUMISSION` et message `version` sont à valider et à ajouter aux chapitres 4 et 5. Aucun retour au brouillon n'est prévu |
| Décision sur une version (CU 3.5) | Mêmes silences du dossier : route, codes et événement `DECISION` sont à valider. **Celui qui a soumis peut décider** s'il est aussi relecteur, puisque les rôles se cumulent (RG-06) : à valider. Le serveur ne contrôle pas que le relecteur a comparé la version avant de décider (CU 3.3) |
| Invitation (CU 1.2) | Le dossier ne donne ni cas détaillé ni contrat (seulement la matrice des droits, RG-06 et l'événement `INVITATION`) : routes, réponses et codes d'erreur sont à valider et à ajouter aux chapitres 4 et 5 |
| Liste des participants | Non prévue par le dossier : ouverte à tout participant |
| Personne non participante à la transmission (CU 1.3) | 422 `NON_PARTICIPANT` (document V2.1). Le dossier V1.6, § 4.6.7, donne 404 `PARTICIPANT_INTROUVABLE` : à corriger dans le dossier |
| `main_liberee` (CU 1.3) | Diffusé seulement si une prise de main **en cours** a pris fin (§ 5.1.10) ; le § 4.3.7 le prévoit aussi pour une simple demande, annulée ici sans `main_liberee` ; `main_modifiee` donne la nouvelle liste |
| `responsable_transmis` (CU 1.3) | Porte les deux participants complets ; le § 5.1.13 ne prévoit que les rôles de l'ancien |
| Détails non fixés (CU 1.3) | Contenu de `nouveau_responsable` et `roles_ancien_apres` dans le 409, clés de `details` au journal ; un `PATCH` sans changement répond 200 et est journalisé : à valider |
| `main_liberee` (CU 1.4) | Comme au CU 1.3, seulement si une prise **en cours** a pris fin (§ 5.1.12 ; le § 4.4.7 le prévoit aussi pour une simple demande). La personne retirée, déjà sortie de la séance, ne le reçoit pas |
| `acces_retire` (CU 1.4) | Porte `id_projet` et `id_utilisateur`. Une connexion qui n'a pas encore reçu `auth_ok` est fermée en 4403 sans ce message (le § 4.4.7 le prévoit toujours avant la fermeture) |
| Détails au journal (CU 1.4) | Clés non fixées par le dossier (§ 4.4.9) : `id_utilisateur_concerne`, `login`, `avant` |
| Nom d'un auteur retiré (CU 1.4, RG-07) | Les contributions sont gardées, mais les routes ne renvoient que `id_auteur` : le nom d'une personne retirée n'est donné par aucune route, sauf dans les messages des discussions (§ 3.28) |
| Retrait puis nouvelle invitation (CU 1.4) | La fermeture part après la réponse : une personne réinvitée et reconnectée entre les deux pourrait recevoir un 4403 ; la reconnexion suivante est acceptée |
| Longueur d'un message (CU 2.8 à 2.11) | 2000 caractères : le dossier ne la fixe pas, à valider |
| Nombre de fils par élément (CU 2.8) | Aucune limite : le cahier des charges en annonce une sans la fixer, à valider |
| Canal temps réel | Messages JSON propres à DraftDB, **sans Yjs**, contrairement au dossier. `connexion_ouverte` et `connexion_fermee` sont proposés en plus : à reporter dans le dossier et à confirmer avec le front |
| Messages éphémères | Le dossier n'admet que la présence sur le canal : `deplacement` et `curseur` sont des ajouts, à reporter dans le dossier |
| Disposition des tables | Route non prévue par le dossier. Choix **à confirmer avec le front** : un déplacement est une opération numérotée (la position est dans les instantanés de version, RG-16 et RG-17) ; réservé aux concepteurs ; route à part, pour qu'un geste sur plusieurs tables reste une seule opération |

---

## 6. Ce que le front doit savoir

- **Le JWT d'accès reste en mémoire**, jamais dans `localStorage`. Sur un 401, appeler une fois `/api/auth/rafraichir`, puis relancer la requête.
- **Un refresh token ne sert qu'une fois** : ne jamais lancer deux rafraîchissements en même temps, onglets compris.
- **Afficher la fin du blocage** : un 429 porte `detail.bloque_jusqu_au`.
- **Afficher les avertissements** : `avertissements` (liste) est présent dans chaque réponse d'ajout de table et d'import, même vide ; `avertissement` (un seul, clé primaire) reste présent pour compatibilité.
- **Annuler une suppression** : renvoyer la table supprimée telle quelle par `POST …/tables` ; la réponse a `restauree: true`.
- **Proposer les types** de la liste admise pour le dialecte du projet (l'éditeur ChartDB le fait déjà) : un autre type donne un 422.
- **Gérer le 409** des deux routes de confirmation : afficher, demander, renvoyer avec le paramètre de confirmation.
- **Modifier une relation** : `PUT …/relations/{id_relation}` avec la relation entière, dans le sens du serveur. Afficher `relation` telle que reçue. Pour relier d'autres colonnes, supprimer puis créer.
- **Supprimer une relation** : `DELETE …/relations/{id_relation}`, sans corps ni confirmation. Un 404 avec `detail` = `"Relation introuvable dans ce projet."` veut dire qu'elle n'existe déjà plus côté serveur : la retirer de l'éditeur sans message. Pour annuler, renvoyer la même relation par `POST …/relations`.
- **Vérifier la cohérence** : `GET …/coherence`, à la demande. Afficher `erreurs` puis `avertissements` ; `id_element` désigne une table, une colonne ou une relation. Le résultat est périmé dès que le schéma change.
- **Exporter en SQL** : `POST …/scripts/creation`. Afficher `contenu` et `avertissements`, télécharger sous `nom_fichier`.
- **Générer une migration** : `POST …/scripts/migration`. Sur 409 `PERTES_A_CONFIRMER`, afficher `detail.pertes`, demander l'accord, puis renvoyer avec `pertes_confirmees: true`.
- **Relier deux tables** : envoyer la relation **dans le sens du serveur** (source = colonne qui porte la clé étrangère, cible = colonne référencée) ; retourner côté éditeur si besoin. Transmettre `name` (obligatoire, défaut ChartDB `<table>_<colonne>_fk`). Afficher `avertissements` et le motif d'un 422 (`detail`). La relation n'apparaît qu'après le 201.
- **Un 422 de validation** a un `detail` en **liste** (champ par champ) ; un 422 métier a un `detail` en **texte**.
- **Le front génère les identifiants ChartDB** : un identifiant déjà utilisé donne un 422, sauf pour restaurer une table supprimée du même projet.
- **L'ordre des colonnes** dans `fields` devient leur rang ; il est conservé à l'ouverture du projet.
- **Un changement par `PATCH`** : plusieurs propriétés à modifier, plusieurs requêtes ; la réponse donne la table à jour, à afficher telle quelle.
- **Supprimer une colonne** : envoyer `supprimer_colonne` ; sur un 409, afficher les liens, demander, puis renvoyer avec `?confirme_suppression=true` (dans la requête).
- **`avertissements` de `PATCH` est une liste** (vide ou non), `avertissement` son premier élément ou `null` : table sans clé primaire, relation incompatible.
- **Temps réel** : le canal (§ 3.16) pousse les modifications du schéma, les arrivées, les départs et les invitations.
- **Déplacer, redimensionner, recolorer** : `PATCH …/disposition` au relâchement (§ 3.17). Sans cet appel, la table reprend
  son ancienne place dès que quelqu'un la modifie.
- **Proxy** : le proxy de développement du front et le reverse proxy doivent laisser passer les WebSockets (`Upgrade`).
- **Un dump n'est jamais envoyé** : seul le diagramme, le nom, le dialecte et la taille du fichier, et le rapport.
- **Créer une version** : `POST …/versions` avec `nom` et `description` seulement ; le serveur fige lui-même le dernier
  état. Réservé au responsable (403 sinon) ; un nom déjà pris donne un 422 avec un `detail` en texte.
- **Historique** : `GET …/versions` pour la liste (sans diagramme), puis `GET …/versions/{id_version}` pour afficher un
  diagramme figé, en lecture seule. Un 404 `"Version introuvable."` veut dire inexistante ou d'un autre projet.
- **Soumettre une version** : `POST …/versions/{id_version}/soumission`, sans corps, proposé aux concepteurs pour une version
  au `BROUILLON`. À la réception du message `version`, remplacer la version de même `id_version` dans la liste.
- **Approuver ou refuser** : `POST …/versions/{id_version}/decision`, proposé aux relecteurs pour une version `EN_ATTENTE`,
  avec un motif obligatoire pour un refus. Un 409 `STATUT_INVALIDE` veut dire qu'un autre relecteur a déjà décidé : recharger la liste.
- **Changer les rôles** : `PATCH …/participants/{id_utilisateur}` avec **les deux** rôles. Ne pas envoyer deux rôles à
  `false` : pour cela, il faut retirer le participant (CU 1.4).
- **Retirer un participant** : demander confirmation, puis `DELETE …/participants/{id_utilisateur}`, sans corps. À la
  réception de `acces_retire` ou d'un 4403, quitter le projet ; à celle de `participant_retire`, l'ôter de la liste.
- **Prise de main** : afficher l'état de `auth_ok.main`, puis le **remplacer** à chaque `main_modifiee` ; `main_liberee` et
  `main_refusee` ne servent qu'à dire pourquoi. Si `detenteur` est une autre personne, passer en lecture seule. Un 409
  `MAIN_DETENUE` peut quand même arriver (la main vient de changer) : annuler la modification locale.
- **Discussions** : `GET …/discussions` à l'ouverture du projet, une fois le canal connecté, puis appliquer chaque message
  `discussion` (§ 3.28). Regrouper les fils par `id_element` pour les icônes. Les afficher aussi quand `element.supprime`
  est vrai. Refaire le `GET` après une reconnexion : `numero_sequence` ne compte pas les messages.
- **Répondre** : un 409 `DISCUSSION_REGLEE` peut arriver si quelqu'un vient de clôturer : garder le texte saisi et proposer de
  rouvrir.
- **Discussions d'une version** : après `GET …/versions/{id_version}`, `GET …/discussions?id_version=…`, à afficher en lecture
  seule. Ne pas y appliquer les messages `discussion` du canal, qui donnent l'état d'aujourd'hui.
- **Transmettre le rôle de responsable** : `PUT …/responsable`, sur 409 afficher les conséquences, puis renvoyer avec
  `confirme_transmission: true` **dans le corps** (et non dans la requête).
- **Inviter** : `POST …/participants` avec le login exact et les deux rôles (booléens). Un login inconnu donne un 422 avec `detail.code` =
  `UTILISATEUR_INCONNU` ; un 404 porte toujours sur le projet. L'invité retrouve le
  projet dans sa liste, par `GET /api/projets` (§ 3.13).
