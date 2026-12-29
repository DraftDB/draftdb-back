# Authentification (CU 0.1 à 0.3) : conception

Validée par Fabio le 29/12/2026. Référence : dossier de conception V1.6, § 4.1 à 4.3. Ce document ne décrit que les
points laissés ouverts par le dossier et le contrat exact partagé par le back et le front.

## But

Remplacer `X-User-Id`, qui ne protège rien, par de vrais comptes : créer un compte, se connecter, rester connecté après
un rechargement, changer son mot de passe, se déconnecter, voir ses projets.

Hors périmètre : mot de passe oublié (pas d'e-mail, RG-01), invitations et rôles (CU 1.2 à 1.4), canal temps réel
(ticket 102 : il passera au JWT après le merge de sa PR), purge des connexions expirées, limite du nombre d'inscriptions.

## Approches étudiées pour le refresh token

| Option | Pour | Contre |
|---|---|---|
| **Cookie `HttpOnly` (retenu)** | illisible par un script, survit à F5 | change la réponse de `POST /inscription` |
| Mémoire du navigateur | déjà codé | reconnexion à chaque F5 |
| `localStorage` | simple | volable par une faille XSS |

## Décisions

- JWT d'accès : HS256, 5 minutes, claims `sub`, `sid`, `iat`, `exp`. Vérifié sans lire la base. En mémoire côté front.
- Refresh token : 256 bits, empreinte SHA-256 en base, expire après 120 minutes d'inactivité, remplacé à chaque
  rafraîchissement (rotation).
- `JWT_SECRET` : obligatoire, 32 caractères au moins ; sans lui, le serveur ne démarre pas.
- Blocage : au 5e échec successif, 5 minutes ; le compteur revient alors à 0. Compteur commun à CU 0.2 et CU 0.3.
- Changer de mot de passe ferme les autres connexions : leur refresh token est refusé tout de suite, leur JWT vaut
  encore 5 minutes au plus.
- Un échec d'identifiants est **écrit** malgré la réponse d'erreur : le service renvoie un refus (il ne lève pas
  d'exception), la route répond par une `JSONResponse`, et la transaction de la requête est donc validée.
- `X-User-Id`, `VITE_USER_ID` et `localStorage['draftdb_user_id']` disparaissent partout.
- Le mode local du front (sans `VITE_API_URL`) reste sans compte et ne change pas.

## Contrat d'API

Cookie : `draftdb_refresh`, `HttpOnly`, `SameSite=Strict`, `Path=/api/auth`, `Max-Age` = 7200, `Secure` sauf si
`COOKIE_SECURE=false` (développement en HTTP). Le refresh token n'apparaît **jamais** dans un corps JSON.

`Connexion` (JSON) = `{ "utilisateur": { "id_utilisateur": uuid, "login": texte }, "jeton_acces": texte, "jeton_acces_expire_le": date ISO }`

| Route | Corps | Succès | Refus |
|---|---|---|---|
| `POST /api/auth/inscription` | `{login (1-50), mot_de_passe (12-128)}` | 201 `Connexion` + cookie | 422 |
| `POST /api/auth/connexion` | `{login (1-50), mot_de_passe (1-128)}` | 200 `Connexion` + cookie | 422, 429, 401 |
| `POST /api/auth/rafraichir` | aucun (cookie) | 200 `Connexion` + nouveau cookie | 401 |
| `POST /api/auth/deconnexion` | aucun (cookie) | 204, connexion fermée, cookie effacé ; aussi 204 sans cookie | - |
| `PUT /api/auth/mot-de-passe` | Bearer, `{mot_de_passe_actuel, nouveau_mot_de_passe (12-128)}` | 204 | 401, 422, 429 |
| `GET /api/projets` | Bearer | 200 liste, `[]` si vide | 401 |

Élément de `GET /api/projets` : `{ id_projet, nom, description, type_base, date_creation, est_responsable, est_concepteur, est_relecteur }`,
du plus récent au plus ancien ; seulement les projets où l'utilisateur est responsable ou participant (RG-05).

Toutes les autres routes (sauf `/api/health`) exigent `Authorization: Bearer <JWT>` : 401 s'il est absent, mal signé ou
expiré, avec l'en-tête `WWW-Authenticate: Bearer`.

Corps des refus :

- 401 de connexion : `{"detail": "Login ou mot de passe incorrect."}`, identique pour un login inconnu.
- 429 : `{"detail": {"code": "COMPTE_BLOQUE", "message": texte, "bloque_jusqu_au": date ISO}}` et `Retry-After` en secondes.
- 422 mot de passe actuel faux : `{"detail": {"code": "MOT_DE_PASSE_ACTUEL_FAUX", "message": texte}}`.
- 422 de validation : liste Pydantic habituelle (nouveau mot de passe identique à l'actuel compris).

Journal : `CREATION_COMPTE`, `CONNEXION_REUSSIE`, `CONNEXION_ECHOUEE` (`{"login": …}`, plus
`{"contexte": "changement_mot_de_passe"}` pour CU 0.3), `CHANGEMENT_MDP`, `DECONNEXION`. Jamais de mot de passe ni de jeton.

## Écrans (mode API)

- `/connexion`, `/inscription` : publics, liés l'un à l'autre ; un utilisateur connecté est renvoyé sur `/projets`.
- Toutes les autres pages exigent une connexion : sinon `/connexion?retour=<chemin>`. `retour` n'accepte qu'un chemin interne.
- `/projets` : « Mes projets » (nom, description, rôles), nouveau projet, état vide.
- `/compte` : « Mon compte », changement de mot de passe, déconnexion.
- Barre de l'éditeur : menu du compte (Mes projets, Mon compte, Se déconnecter).
- Au chargement : un seul `rafraichir`. Serveur injoignable : message et bouton « Réessayer », pas de déconnexion.
- Sur un 401 : un seul rafraîchissement partagé par toutes les requêtes et tous les onglets (`navigator.locks`), puis une
  seule relance. Second 401 : retour à `/connexion`.
- Copies locales (IndexedDB) : quand un **autre** compte se connecte sur ce navigateur, les copies des projets du serveur
  (identifiant UUID) du compte précédent sont supprimées ; les diagrammes purement locaux restent.

## Points de vigilance (chacun a son test)

1. Deux connexions fausses simultanées comptent pour deux échecs (verrou `FOR UPDATE`).
2. Refresh token rejoué après rotation, expiré ou fermé : 401.
3. Seed ou empreinte factice : 401, jamais 500.
4. Plusieurs requêtes en 401 en même temps : un seul rafraîchissement.
5. `retour=//site-pirate` ou `retour=https://…` : ignoré.
