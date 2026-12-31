# API DraftDB : vue d'ensemble

Ce document répond à trois questions : **comment on utilise l'API**, **quelles routes existent** et **à quelles exigences
du client elles répondent**. Le détail de chaque route (entrées, sorties, erreurs, exemples) est dans
[`CONTRAT_API.md`](CONTRAT_API.md) ; la construction du code est dans [`ARCHITECTURE.md`](ARCHITECTURE.md).

État au 31/12/2026 (sprint 3) : **26 cas d'utilisation sur 27** sont réalisés côté serveur ; le 27e, comparer deux
versions (CU 3.3), se fait dans l'éditeur.

---

## 1. Utiliser l'API

### Documentation interactive

Quand le serveur tourne (`uv run fastapi dev`) :

| Adresse | Rôle |
|---|---|
| http://127.0.0.1:8000/api/docs | **Swagger** : lire le contrat et **essayer** chaque route (bouton *Try it out*) |
| http://127.0.0.1:8000/api/redoc | ReDoc : la même documentation, en lecture |
| http://127.0.0.1:8000/api/openapi.json | Le contrat OpenAPI brut (pour générer un client, par exemple) |

### Identification

Les routes qui ne sont pas publiques demandent un **JWT d'accès** dans l'en-tête `Authorization: Bearer <jeton_acces>`. Il
est renvoyé par l'inscription, la connexion et le rafraîchissement, et vaut 5 minutes. Le refresh token, lui, est dans un
cookie `HttpOnly` que le navigateur renvoie seul à `/api/auth/rafraichir`.

Dans Swagger : `POST /api/auth/connexion`, copier `jeton_acces`, puis bouton **Authorize**. Comptes de la base de
développement (`db/02_seed.sql`), publics, à ne jamais utiliser ailleurs :

| Login | Mot de passe | Rôle dans le projet de test `00000000-0000-0000-0000-0000000000a1` |
|---|---|---|
| `responsable` | `responsable-dev` | Responsable et concepteur |
| `relecteur` | `relecteur-dev-1` | Relecteur seulement (ne peut pas modifier le schéma) |
| `etranger` | `etranger-dev-12` | Ne participe pas |

### Exemples avec `curl` (bash)

```bash
# Se connecter : le JWT vaut 5 minutes, relancer cette commande ensuite
JETON=$(curl -s -X POST http://127.0.0.1:8000/api/auth/connexion -H "Content-Type: application/json" \
  -d '{"login": "responsable", "mot_de_passe": "responsable-dev"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["jeton_acces"])')

# Lister mes projets
curl -s http://127.0.0.1:8000/api/projets -H "Authorization: Bearer $JETON"

# Créer un projet
curl -s -X POST http://127.0.0.1:8000/api/projets \
  -H "Authorization: Bearer $JETON" -H "Content-Type: application/json" \
  -d '{"nom": "Boutique en ligne", "description": "Schéma de la boutique"}'

# Ajouter une table (remplacer <id_projet> par l'identifiant renvoyé)
curl -s -X POST http://127.0.0.1:8000/api/projets/<id_projet>/tables \
  -H "Authorization: Bearer $JETON" -H "Content-Type: application/json" \
  -d '{"id": "tbl_exemple_01", "name": "exemple", "fields": [{"id": "col_exemple_id", "name": "id", "type": {"id": "integer"}, "primaryKey": true, "nullable": false}]}'

# Relier deux tables (source = colonne qui porte la clé étrangère, cible = colonne référencée)
curl -s -X POST http://127.0.0.1:8000/api/projets/<id_projet>/relations \
  -H "Authorization: Bearer $JETON" -H "Content-Type: application/json" \
  -d '{"id": "rel_exemple_01", "name": "commande_client_id_fk", "sourceTableId": "<table_fille>", "sourceFieldId": "<colonne_fk>", "targetTableId": "<table_mere>", "targetFieldId": "<colonne_pk>", "sourceCardinality": "many", "targetCardinality": "one"}'

# Renommer la relation (la relation entière ; seuls le nom et les cardinalités peuvent changer)
curl -s -X PUT http://127.0.0.1:8000/api/projets/<id_projet>/relations/rel_exemple_01 \
  -H "Authorization: Bearer $JETON" -H "Content-Type: application/json" \
  -d '{"id": "rel_exemple_01", "name": "fk_commande_client", "sourceTableId": "<table_fille>", "sourceFieldId": "<colonne_fk>", "targetTableId": "<table_mere>", "targetFieldId": "<colonne_pk>", "sourceCardinality": "many", "targetCardinality": "one"}'

# Supprimer la relation (un seul appel, sans confirmation)
curl -s -X DELETE http://127.0.0.1:8000/api/projets/<id_projet>/relations/rel_exemple_01 -H "Authorization: Bearer $JETON"

# Créer une version nommée (responsable du projet), puis lister et consulter les versions
curl -s -X POST http://127.0.0.1:8000/api/projets/<id_projet>/versions \
  -H "Authorization: Bearer $JETON" -H "Content-Type: application/json" \
  -d '{"nom": "V1 avant revue", "description": "Schéma initial"}'
curl -s http://127.0.0.1:8000/api/projets/<id_projet>/versions -H "Authorization: Bearer $JETON"
curl -s http://127.0.0.1:8000/api/projets/<id_projet>/versions/<id_version> -H "Authorization: Bearer $JETON"

# Ouvrir le projet
curl -s http://127.0.0.1:8000/api/projets/<id_projet> -H "Authorization: Bearer $JETON"

# Modifier la table : un seul changement par requête (ici, renommer)
curl -s -X PATCH http://127.0.0.1:8000/api/projets/<id_projet>/tables/tbl_exemple_01 -H "Authorization: Bearer $JETON" \
  -H "Content-Type: application/json" -d '{"nature": "renommer_table", "name": "exemple_renomme"}'

# Supprimer la table : 1er appel sans confirmation (409), 2e appel avec confirmation (200)
curl -s -X DELETE http://127.0.0.1:8000/api/projets/<id_projet>/tables/tbl_exemple_01 -H "Authorization: Bearer $JETON"
curl -s -X DELETE "http://127.0.0.1:8000/api/projets/<id_projet>/tables/tbl_exemple_01?confirme_suppression=true" -H "Authorization: Bearer $JETON"
```

Sous PowerShell, préférer Swagger : l'écriture des guillemets JSON y est pénible.

> Les identifiants ChartDB (`tbl_exemple_01`, `col_exemple_id`) sont uniques dans toute la base (principe P3). Après
> la suppression de la table, renvoyer **la même table** la restaure (`"restauree": true`, RG-09 précisée) ; pour créer
> une autre table, changer les identifiants.

---

## 2. Routes disponibles

| Méthode et route | Cas d'utilisation | Droits | Réponse de succès |
|---|---|---|---|
| `GET /api/health` | — | public | 200 `{status, database}` |
| `POST /api/auth/inscription` | CU 0.1 Créer un compte | public | 201 l'utilisateur et son JWT, refresh token en cookie |
| `POST /api/auth/connexion` | CU 0.2 S'authentifier | public | 200 comme l'inscription |
| `POST /api/auth/rafraichir` | CU 0.2 Renouveler le JWT | cookie du refresh token | 200 comme l'inscription, cookie remplacé |
| `POST /api/auth/deconnexion` | Se déconnecter | public (sans effet si non connecté) | 204 |
| `PUT /api/auth/mot-de-passe` | CU 0.3 Modifier son mot de passe | utilisateur identifié | 204 |
| `GET /api/projets` | CU 0.2 Lister mes projets | utilisateur identifié | 200 la liste, avec mes rôles |
| `POST /api/projets` | CU 1.1 Créer un projet | utilisateur identifié | 201 le projet |
| `GET /api/projets/{id_projet}` | CU 1.6 Ouvrir un projet | participant | 200 le projet et son diagramme |
| `POST /api/projets/{id_projet}/import` | CU 1.5 Importer le dump d'une base existante | responsable | 201 `{id_import, numero_sequence, nb_elements_crees, avertissements}` |
| `POST /api/projets/{id_projet}/tables` | CU 2.1 Ajouter une table (ou restaurer une table supprimée) | concepteur | 201 `{table, numero_sequence, avertissement, avertissements, restauree}` |
| `PATCH /api/projets/{id_projet}/tables/{id_table}` | CU 2.2 Modifier une table et ses colonnes (un changement par requête) | concepteur | 200 `{table, numero_sequence, avertissements, avertissement}` (409 pour une colonne liée sans confirmation, à confirmer par `?confirme_suppression=true`) |
| `DELETE /api/projets/{id_projet}/tables/{id_table}` | CU 2.3 Supprimer une table | concepteur | 200 `{id_table, numero_sequence}` (après un 409 de confirmation) |
| `POST /api/projets/{id_projet}/relations` | CU 2.4 Relier deux tables par une clé étrangère | concepteur | 201 `{relation, numero_sequence, avertissements}` |
| `PUT /api/projets/{id_projet}/relations/{id_relation}` | Suite du CU 2.4 : modifier le nom ou les cardinalités d'une relation | concepteur | 200 `{relation, numero_sequence, avertissements}` |
| `DELETE /api/projets/{id_projet}/relations/{id_relation}` | Suite du CU 2.4 : supprimer une relation (un seul appel) | concepteur | 200 `{id_relation, numero_sequence}` |
| `GET /api/projets/{id_projet}/coherence` | CU 2.5 Vérifier la cohérence du schéma (inscrit au journal) | participant | 200 `{numero_sequence, erreurs, avertissements}` |
| `POST /api/projets/{id_projet}/versions` | CU 3.1 Créer une version nommée | responsable | 201 la version, sans son instantané |
| `POST /api/projets/{id_projet}/scripts/creation` | CU 3.7 Exporter le schéma en SQL | responsable | 201 le script, son nom de fichier et ses avertissements |
| `POST /api/projets/{id_projet}/scripts/migration` | CU 3.6 Générer le script de migration | responsable | 201 le script ; 409 et la liste des pertes tant qu'elles ne sont pas confirmées |
| `GET /api/projets/{id_projet}/versions` | CU 3.2 Lister les versions | participant | 200 la liste, sans instantané |
| `GET /api/projets/{id_projet}/versions/{id_version}` | CU 3.2 Consulter une version antérieure | participant | 200 la version et son diagramme figé |
| `POST /api/projets/{id_projet}/versions/{id_version}/soumission` | CU 3.4 Soumettre une version à approbation | concepteur | 200 la version, en attente |
| `POST /api/projets/{id_projet}/versions/{id_version}/decision` | CU 3.5 Approuver ou refuser une version | relecteur | 201 la version et sa décision |
| `POST /api/projets/{id_projet}/participants` | CU 1.2 Inviter un participant | responsable | 201 le participant |
| `GET /api/projets/{id_projet}/participants` | CU 1.2 Lister les participants | participant | 200 `{id_responsable, participants}` |
| `PATCH /api/projets/{id_projet}/participants/{id_utilisateur}` | CU 1.3 Modifier les rôles d'un participant | responsable | 200 `{participant, main_liberee}` |
| `PUT /api/projets/{id_projet}/responsable` | CU 1.3 Transmettre le rôle de responsable | responsable | 200 `{id_responsable, ancien_responsable}` (après un 409 de confirmation) |
| `DELETE /api/projets/{id_projet}/participants/{id_utilisateur}` | CU 1.4 Retirer un participant | responsable | 200 `{id_utilisateur, main_liberee}` |
| `PATCH /api/projets/{id_projet}/disposition` | CU 1.2 Enregistrer position, largeur et couleur de tables | concepteur | 200 `{numero_sequence, tables}` |
| `POST /api/projets/{id_projet}/main/demandes` | CU 2.6 Demander la main | concepteur | 201 `{detenteur, demandes}` |
| `DELETE /api/projets/{id_projet}/main/demandes/moi` | CU 2.6 Annuler sa demande | participant | 200 `{detenteur, demandes}` |
| `POST /api/projets/{id_projet}/main/demandes/{id_prise}/acceptation` ou `/refus` | CU 2.6 Répondre à une demande | responsable | 200 `{detenteur, demandes}` |
| `DELETE /api/projets/{id_projet}/main` | CU 2.7 Rendre la main, CU 2.6 la retirer | détenteur ou responsable | 200 `{detenteur, demandes}` |
| `POST /api/projets/{id_projet}/discussions` | CU 2.8 Ouvrir une discussion sur une table ou une colonne | participant | 201 le fil et son premier message |
| `GET /api/projets/{id_projet}/discussions` | CU 2.8 Lister les discussions | participant | 200 tous les fils, avec leurs messages |
| `POST /api/projets/{id_projet}/discussions/{id_discussion}/messages` | CU 2.9 Répondre dans une discussion ouverte | participant | 201 le fil entier |
| `POST /api/projets/{id_projet}/discussions/{id_discussion}/cloture` | CU 2.10 Clôturer une discussion, avec sa décision | participant | 200 le fil entier |
| `POST /api/projets/{id_projet}/discussions/{id_discussion}/reouverture` | CU 2.11 Rouvrir une discussion réglée | participant | 200 le fil entier |
| `GET /api/projets/{id_projet}/discussions?id_version=…` | CU 3.2 Discussions telles qu'elles étaient à la date d'une version | participant | 200 les fils d'alors |
| WebSocket `/api/projets/{id_projet}/temps-reel` | CU 1.2 Canal de la séance : modifications du schéma, présents, invitations | participant | `auth_ok` puis les messages |

### Droits d'accès

| Route | Visiteur | Utilisateur identifié | Participant | Concepteur | Responsable |
|---|---|---|---|---|---|
| `GET /api/health` | oui | oui | oui | oui | oui |
| `POST /api/auth/…` (inscription, connexion, rafraîchissement, déconnexion) | oui | oui | oui | oui | oui |
| `PUT /api/auth/mot-de-passe`, `GET /api/projets` | 401 | oui | oui | oui | oui |
| `POST /api/projets` | 401 | oui | oui | oui | oui |
| `GET /api/projets/{id}` | 401 | 403 | oui | oui | oui |
| `POST /api/projets/{id}/import` | 401 | 403 | 403 | 403 | **oui** |
| `POST /api/projets/{id}/tables` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `PATCH /api/projets/{id}/tables/{id_table}` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `DELETE /api/projets/{id}/tables/{id_table}` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `POST /api/projets/{id}/relations` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `PUT /api/projets/{id}/relations/{id_relation}` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `DELETE /api/projets/{id}/relations/{id_relation}` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `GET /api/projets/{id}/coherence` | 401 | 403 | oui | oui | oui |
| `POST /api/projets/{id}/scripts/creation` | 401 | 403 | 403 | 403 | oui |
| `POST /api/projets/{id}/scripts/migration` | 401 | 403 | 403 | 403 | oui |
| `POST /api/projets/{id}/versions` | 401 | 403 | 403 | 403 | **oui** |
| `GET /api/projets/{id}/versions` et `…/versions/{id_version}` | 401 | 403 | oui | oui | oui |
| `POST /api/projets/{id}/versions/{id_version}/soumission` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `POST /api/projets/{id}/versions/{id_version}/decision` | 401 | 403 | **s'il est relecteur** | s'il est relecteur | s'il est relecteur |
| `POST /api/projets/{id}/participants` | 401 | 403 | 403 | 403 | **oui** |
| `GET /api/projets/{id}/participants` | 401 | 403 | oui | oui | oui |
| `PATCH /api/projets/{id}/participants/{id_utilisateur}` | 401 | 403 | 403 | 403 | **oui** |
| `PUT /api/projets/{id}/responsable` | 401 | 403 | 403 | 403 | **oui** |
| `DELETE /api/projets/{id}/participants/{id_utilisateur}` | 401 | 403 | 403 | 403 | **oui** |
| `PATCH /api/projets/{id}/disposition` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `POST /api/projets/{id}/main/demandes` | 401 | 403 | 403 | **oui** | oui si concepteur |
| `DELETE /api/projets/{id}/main/demandes/moi` | 401 | 403 | oui | oui | oui |
| `POST /api/projets/{id}/main/demandes/{id_prise}/…` | 401 | 403 | 403 | 403 | **oui** |
| `DELETE /api/projets/{id}/main` | 401 | 403 | 403 | s'il a la main | **oui** |
| `GET` et `POST /api/projets/{id}/discussions` | 401 | 403 | oui | oui | oui |
| `POST /api/projets/{id}/discussions/{id_discussion}/…` | 401 | 403 | oui | oui | oui |

Le « visiteur » est une requête sans JWT valide. Un utilisateur qui n'est pas dans le projet reçoit 403. Le
responsable reçoit le rôle de concepteur à la création du projet ; seul ce rôle autorise la modification du schéma. Le responsable peut
changer les rôles et transmettre le sien (CU 1.3), et retirer un participant (CU 1.4) : un changement vaut dès la requête
suivante. Le responsable ne peut pas être retiré.

Pendant une prise de main, seul le détenteur modifie le schéma : les autres, responsable compris, reçoivent 409
`MAIN_DETENUE` (RG-29).

---

## 3. Correspondance avec les exigences du client

Les 17 exigences (EX-01 à EX-17) sont vérifiées par le client à la recette. Priorités MoSCoW (Must, Should, Could) du
cahier des charges. Légende : ✅ réalisé, 🟡 partiel, ⬜ à faire.

| Exigence | Résumé | Prio. | Cas d'utilisation | État | Ce qui existe |
|---|---|---|---|---|---|
| EX-01 | Travail simultané sans perte, même après coupure | Must | CU 2.1 à 2.4 | 🟡 | Ajout, modification et suppression de table et de relation côté serveur, numérotés sous verrou ; diffusion aux autres participants faite ; reprise après coupure côté front |
| EX-03 | Script de migration exécutable sans retouche | Must | CU 3.6 | ✅ | Script de migration MySQL ou PostgreSQL entre deux versions |
| EX-04 | Voir avant migration ce qui sera supprimé ou perdu | Must | CU 3.6 | ✅ | Pertes listées et à confirmer avant de produire le script (`POST …/scripts/migration`) |
| EX-06 | Modifications visibles chez les autres sans attente | Must | CU 2.1, 2.2 | 🟡 | Modifications du schéma et des positions diffusées par le canal ; reprise après coupure côté front |
| EX-08 | Seules les personnes invitées accèdent au projet | Must | CU 0.1 à 0.3, 1.1 à 1.4, 1.6 | ✅ | Contrôle d'accès par projet (403) ; comptes, connexion et mot de passe (CU 0.1 à 0.3) ; invitation d'un compte existant (CU 1.2) ; changement de rôles et transmission (CU 1.3) ; retrait d'un participant (CU 1.4) |
| EX-09 | Exporter le schéma pour le réutiliser | Must | CU 3.7 | ✅ | Script de création MySQL ou PostgreSQL d'une version ou de l'état courant (`POST …/scripts/creation`) |
| EX-14 | Démarrer un projet depuis le dump d'une base existante | Must | CU 1.5 | ✅ | `POST …/import` |
| EX-15 | Migration produite uniquement depuis une version approuvée | Must | CU 3.4 à 3.6 | ✅ | Soumission (CU 3.4), décision (CU 3.5), migration refusée vers une version non approuvée (CU 3.6) |
| EX-02 | Voir qui travaille et sur quelle partie | Should | CU 2.1, 2.2 | 🟡 | Connectés, élément sélectionné et curseurs relayés par le canal ; affichage côté front |
| EX-05 | Être prévenu quand une modification pose problème | Should | CU 2.1 à 2.5 | ✅ | Avertissements « table sans clé primaire » (ajout et modification), « relation incompatible » (modification), types incompatibles ou différents, relation en double et relation réflexive (ajout et modification d'une relation), clé étrangère ajoutée ou retirée (modification d'une relation), mots réservés et noms à protéger (ajout et import), types inconnus (import) ; vérification complète du schéma à la demande (`GET …/coherence`) |
| EX-07 | Retrouver l'état du schéma à une date antérieure | Should | CU 1.6, 3.1 à 3.3 | 🟡 | Ouverture du dernier état ; création, liste et consultation des versions nommées (CU 3.1, 3.2) ; comparaison à faire (CU 3.3) |
| EX-10 | Commenter une table ou une colonne | Should | CU 2.8, 2.9 | 🟡 | Côté serveur : ouvrir et lister les discussions, y répondre, diffusées en direct ; affichage à faire côté front |
| EX-16 | Prendre la main | Should | CU 2.6, 2.7 | 🟡 | Côté serveur : demander, accepter, refuser, rendre, retirer ; écritures des autres refusées ; affichage à faire côté front |
| EX-17 | La séance n'est pas bloquée si celui qui a la main part | Should | CU 2.6 | ✅ | Main libérée après 30 s sans connexion |
| EX-11 | Répondre à un commentaire et clôturer une discussion | Could | CU 2.9 à 2.11 | 🟡 | Côté serveur : répondre, clôturer, rouvrir ; affichage à faire côté front |
| EX-12 | Discussion conservée si l'élément est renommé ou supprimé | Could | CU 2.8 | ✅ | Fil rattaché à l'identifiant ; il reste après une suppression ou un import qui remplace le schéma |
| EX-13 | Retrouver les commentaires d'une version antérieure | Could | CU 3.2 | 🟡 | Côté serveur : `GET …/discussions?id_version=…` ; affichage à faire côté front |

---

## 4. Cas d'utilisation : réalisés et à faire

27 cas d'utilisation, répartis en quatre processus.

| Processus | Cas d'utilisation | État |
|---|---|---|
| **P0** Accéder à l'application | **0.1 Créer un compte** ✅ · **0.2 S'authentifier** ✅ · **0.3 Modifier son mot de passe** ✅ | 3 sur 3 |
| **P1** Mettre en place un projet | **1.1 Créer un projet** ✅ · **1.2 Inviter un participant** ✅ · **1.3 Modifier les rôles** ✅ · **1.4 Retirer un participant** ✅ · **1.5 Importer le dump** ✅ · **1.6 Ouvrir un projet** ✅ | 6 sur 6 |
| **P2** Concevoir le schéma en atelier | **2.1 Ajouter une table** ✅ · **2.2 Modifier une table et ses colonnes** ✅ · **2.3 Supprimer une table** ✅ · **2.4 Relier deux tables** ✅ (création, modification et suppression) · **2.5 Vérifier la cohérence** ✅ · **2.6 Demander la main** ✅ · **2.7 Rendre la main** ✅ (côté serveur) · **2.8 Ouvrir une discussion** ✅ · **2.9 Répondre** ✅ · **2.10 Clôturer** ✅ · **2.11 Rouvrir** ✅ (côté serveur) | 11 sur 11 |
| **P3** Valider et livrer une évolution | **3.1 Créer une version nommée** ✅ · **3.2 Consulter une version antérieure** ✅ · 3.3 Comparer (dans l'éditeur) · **3.4 Soumettre** ✅ · **3.5 Approuver ou refuser** ✅ · **3.6 Générer le script de migration** ✅ · **3.7 Exporter en SQL** ✅ | 6 sur 7 |

---

## 5. Temps réel

**Partiel.** Principe : **REST écrit, WebSocket diffuse** (JSON, sans Yjs), avec des séances en mémoire : le serveur doit
tourner en **une seule instance**. Le canal est décrit dans [`CONTRAT_API.md`](CONTRAT_API.md), § 3.16.

- Fait : connexion au canal, liste des connectés, arrivées et départs, annonce d'une invitation, diffusion des
  modifications du schéma (ajout, modification et suppression de table et de relation, import, position et couleur des tables).
  Mesuré sur 100 tables de 10 colonnes avec 10 clients, en local : 123 ms au 95e centile (objectif : 500 ms).
- Fait aussi : sélection, déplacements pendant le glisser et curseurs, relayés sans être enregistrés.
- Fait aussi : changement de rôles et transmission annoncés (`roles_modifies`, `responsable_transmis`, `main_liberee`),
  et droits de la séance mis à jour sans reconnexion.
- Fait aussi : retrait d'un participant (`acces_retire`, `participant_retire`), avec fermeture de ses connexions en 4403.
- Fait aussi : prise de main (`main_modifiee`, `main_liberee`, `main_refusee`) et sa libération après 30 s d'absence.
- Fait aussi : soumission d'une version et décision (`version`), qui préviennent les participants connectés.
- Fait aussi : discussions, le fil entier à chaque changement (`discussion`).

---

## 6. Ce qui reste à faire côté API

Aucun cas d'utilisation. La comparaison des versions (CU 3.3) se fait dans l'éditeur, avec les deux versions que l'API
lui donne (CU 3.2).
