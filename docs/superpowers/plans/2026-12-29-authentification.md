# Authentification : plan d'implémentation

**But :** CU 0.1 à 0.3, déconnexion et « Mes projets », de la base à l'écran.
**Spec :** `docs/superpowers/specs/2026-12-29-authentification-design.md` (contrat d'API compris).
**Dossiers :** `draftdb-back-auth` et `draftdb-front-auth` (branche `feature/authentification`).

## Contraintes globales

- Aucun commit ni push sans l'accord de Fabio. Textes, commentaires et docstrings en français.
- Test d'abord : il échoue, puis le code le fait passer.
- Back : routes -> services -> dépôts ; pas de SQL hors des dépôts, pas de `commit()`. `ruff`, `pylint`, `mypy`, `ty`, `bandit` verts.
- Front : textes par i18next (`en.ts`, `fr.ts`), `npm run lint` et `npm run test:ci` verts.

## Lot A : back (`app/`, `tests/`, `e2e/`, `db/02_seed.sql`, docs)

1. Réglages : `jwt_secret` obligatoire (32 car.), `cookie_secure`, `blocage_seuil=5`, `blocage_minutes=5`.
2. `app/jetons.py` : `lire_jwt(reglages, jeton) -> Identite | None` (`Identite(id_utilisateur, id_session)`).
3. `app/mots_de_passe.py` : `verifier_mot_de_passe(empreinte, mot_de_passe) -> bool`, faux sans exception sur une empreinte factice.
4. Dépôts : compte verrouillé, échec, succès, nouvelle empreinte ; connexions : lecture verrouillée, rotation, fermeture.
5. `app/security.py` : `get_current_user` et `IdentiteCourante` par `Authorization: Bearer`.
6. Services et routes `auth`, cookie, puis `GET /api/projets`.
7. Tests existants et e2e passés de `X-User-Id` au JWT ; e2e `test_cu_0_1`, `0_2`, `0_3`.
8. Seed avec de vraies empreintes de développement ; documentation.

## Lot B : front (`src/`, `e2e/`, README, `.env.example`)

1. Session en mémoire, `auth-api`, rafraîchissement unique partagé, relance sur 401 (`http-client`, `version-http`).
2. Garde des routes, `retour` sûr, pages `/connexion`, `/compte`, `/projets`, menu du compte.
3. Nettoyage des copies locales au changement de compte.
4. Retrait de l'identité provisoire ; Vitest ; Playwright (`auth.spec.ts`, helpers).

## Lot C : DevOps (Dockerfiles, nginx, compose, workflows)

1. Image du back (Python 3.14, uv verrouillé, sans root, healthcheck), `.dockerignore`.
2. nginx du front : `/api/` transmis au back (WebSocket compris).
3. Composition complète de démonstration et preuve qu'elle fonctionne.
4. CI des deux dépôts : `JWT_SECRET`, retrait de `VITE_USER_ID`, construction de l'image du back.

## Intégration

Relecture croisée, suites complètes, Playwright contre le vrai back, parcours manuel dans le navigateur.
