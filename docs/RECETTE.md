# Matrice de recette : cahiers du sprint 1 et tests automatisés

Ce document relie, pour chaque cas d'utilisation (CU) du sprint 1, **chaque test du cahier de recette** au test qui
l'automatise. Il sert de référence pour la recette : on y voit ce qui est rejoué automatiquement, ce qui reste à jouer
à la main, et les cas ajoutés en plus du cahier.

- **Sources des attendus** : les cahiers de recette du sprint 1 (CU 1.1, 1.5, 1.6, 2.1, 2.3) et le dossier de
  conception V1.5 (chapitre 4 et § 5.1). Les attendus ne viennent **pas** de `docs/CONTRAT_API.md`, qui décrit le code.
- **Périmètre** : les CU livrés au sprint 1. Les CU 2.2 et 2.4 (branches non fusionnées) et 2.5, 3.1, 3.2, 3.3 (rien côté
  serveur) ne sont pas traités ici ; leur catalogue est dans `CATALOGUE_TESTS_REVISE.md`.

## Lire ce document

| Colonne | Sens |
|---|---|
| **Cahier** | Numéro et intitulé du test dans le cahier de recette, et son statut au 25/11/2026 (OK, Reporté) |
| **Test API** | Test de bout en bout du back (`e2e/`, pytest) : vrai serveur, vraie base, requêtes HTTP |
| **Test navigateur** | Test Playwright du dépôt front (`e2e/` du front, avec `E2E_BACK=1`), s'il existe déjà |
| **Règles** | Règles de gestion (RG), exigences (EX) et principes (P) vérifiés |

Statuts d'un test : **auto** (rejoué par un test), **manuel** (à jouer dans l'éditeur, non automatisable côté API),
**partiel** (une partie seulement est automatisée, voir la remarque).

Les tests « Reporté » du sprint 1 l'étaient parce que **l'application** (l'éditeur) ne demandait pas d'identification ni
de rôle. Côté API, l'identification provisoire (en-tête `X-User-Id`) existe : ces cas sont donc **automatisés** et peuvent
être rejoués dès maintenant. Dans l'éditeur, ils restent à rejouer quand le login sera en place (CU 0.1 à 0.3).

## Lancer les tests et lire le rapport

```powershell
uv run task e2e:up      # base neuve (port 5434)
uv run task e2e:api     # lance les tests, écrit e2e/resultats_recette.md et e2e/junit.xml
uv run task e2e:down    # supprime la base e2e
```

Sans `uv` ni `task`, voir la section « Tests de bout en bout » du `README.md`. Le rapport `e2e/resultats_recette.md`
contient un tableau par CU et le **Bilan général** au format des cahiers (Total, OK, KO, Reporté, plus une colonne
Manuel). En CI, le job `e2e-api` publie le rapport et le JUnit en artefacts (`recette-e2e-api`).

Les fichiers de test sont `e2e/test_cu_<x>_<y>_<sujet>.py` ; le nom d'un test est `test_tNN_…` (NN = numéro dans le
cahier) ou `test_extra_…` (cas ajouté, absent du cahier). Pour jouer un test : `pytest e2e/<fichier> -k t01`.

---

## CU 1.1 · Créer un projet

Fichier : `e2e/test_cu_1_1_creer_projet.py` · Route : `POST /api/projets` · Dossier : § 4.1 et § 5.1.3.

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Création avec nom et description (OK) | `test_t01_creation_avec_nom_et_description` | `full-stack.spec.ts` « un responsable crée un projet sur le vrai back » | RG-04, RG-08 | auto |
| T2 Utilisateur non identifié ou inconnu (Reporté) | `test_t02_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto (API) |
| T3 Formulaire invalide contrôlé par le serveur (OK) | `test_t03_formulaire_invalide_refuse_par_le_serveur` (sans nom, nom vide, nom de 101, description de 501) et `test_t03_formulaire_aux_limites_accepte` (100 et 500) | | P2 | auto |
| T4 Champ obligatoire manquant dans l'éditeur (OK) | `test_t04_champ_obligatoire_manquant_dans_l_editeur` (sauté : « Manuel ») | `creer-projet.spec.ts` « le nom du projet est obligatoire » (API simulée) | scénario 2 | manuel (couvert côté front) |

Cas ajoutés (réserves du cahier) :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_donnees_ecrites_a_la_creation` | Projet generic à la séquence 0, créateur concepteur non relecteur, un événement `CREATION_PROJET`, aucune opération, aucun élément de schéma | RG-04, RG-05, RG-06, P4 |
| `test_extra_deux_projets_de_meme_nom` | Deux projets de même nom sont acceptés (201) ; **xfail** : le code refuse le second (422), écart connu, voir ci-dessous | § 4.1.7, § 4.1.10 |
| `test_extra_valeur_refusee_par_la_base` | Caractère NUL dans le nom : 422, rien n'est créé | § 4.1.7 |

---

## CU 1.5 · Importer le dump d'une base existante

Fichier : `e2e/test_cu_1_5_import.py` · Route : `POST /api/projets/{id_projet}/import` · Dossier : § 4.2 et § 5.1.4.
Le serveur ne reçoit jamais le dump : les tests envoient directement le diagramme D1 (2 tables, une relation, des index).

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Import sur un schéma vide (OK) | `test_t01_import_sur_un_schema_vide` | `import-dump.spec.ts` « importer un dump PostgreSQL crée les tables du projet » | RG-11, RG-16, RG-17 | auto + navigateur |
| T2 Utilisateur non identifié ou inconnu (Reporté) | `test_t02_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto (API) |
| T3 Schéma non vide sans confirmation (OK) | `test_t03_schema_non_vide_sans_confirmation` | | P2 | auto |
| T4 Remplacement confirmé (OK) | `test_t04_remplacement_confirme` | | RG-15, P4, RG-16 | auto |

Cas ajoutés (réserves du cahier et tableau des erreurs du § 4.2.6) :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_diagramme_sans_table` | Diagramme vide : 422 | § 5.8 |
| `test_extra_cle_primaire_nullable` | Colonne clé primaire nullable : 422 | RG-12 |
| `test_extra_non_participant_ou_non_responsable` | Étranger, concepteur non responsable et relecteur : 403 | RG-05, EX-08 |
| `test_extra_projet_inexistant` | Projet inexistant : 404 | § 4.2.6 |
| `test_extra_ordre_422_avant_403` | Diagramme invalide envoyé par un relecteur : 422 | § 4.2.2 (ordre des contrôles) |
| `test_extra_taille_maximale` | Fichier déclaré au-delà de 50 Mo : 413 | § 4.2.10 |
| `test_extra_identifiant_deja_present` | Identifiant ChartDB déjà utilisé dans un autre projet : 422, import annulé | RG-09, P3 |
| `test_extra_valeur_refusee_par_la_base` | Caractère NUL : 422, rien n'est enregistré | § 4.2.6 |
| `test_extra_table_sans_cle_primaire_acceptee` | Table sans clé primaire : acceptée, sans avertissement | RG-12, § 4.2.10 |
| `test_extra_avertissements_non_bloquants` | Nom réservé et type inconnu : 201 avec `NOM_RESERVE` et `TYPE_INCONNU` | RG-10, RG-11, EX-14 |

Non couvert : l'exhaustivité du rapport d'import, qui repose sur l'analyse faite dans le navigateur (le serveur contrôle
sa forme, pas son contenu).

---

## CU 1.6 · Ouvrir un projet

Fichier : `e2e/test_cu_1_6_ouvrir_projet.py` · Route : `GET /api/projets/{id_projet}` · Dossier : § 4.3 et § 5.1.5.
Le jeu de données P1 (T1 « client », T2 « commande » reliées, T3 « archive » supprimée) est préparé par les routes
d'import (CU 1.5) et de suppression (CU 2.3).

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Ouverture par le responsable (OK) | `test_t01_ouverture_par_le_responsable` | | EX-07, RG-09, P1, P2 | auto (l'affichage de l'éditeur reste à voir) |
| T2 Ouverture par un participant (Reporté) | `test_t02_ouverture_par_un_participant` | | RG-05, EX-08 | auto (API) |
| T3 Utilisateur non identifié ou inconnu (Reporté) | `test_t03_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto (API) |
| T4 Non-participant (Reporté) | `test_t04_non_participant` | `full-stack.spec.ts` « un non-participant ne peut pas ouvrir le projet du seed » | RG-05, EX-08, P2 | auto + navigateur |
| T5 Éléments supprimés non renvoyés (OK) | `test_t05_elements_supprimes_non_renvoyes` | | RG-15, P4 | auto |

Cas ajoutés :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_projet_sans_table` | Un projet sans table renvoie un diagramme vide | critère d'acceptation du cahier |
| `test_extra_projet_introuvable` | Projet inconnu : 404 | § 4.3.2 |

Non couvert : le choix d'une version (CU 3.2), l'affichage des participants connectés (temps réel), la base arrêtée
(réponse 500), les approximations du diagramme renvoyé (`updatedAt`, `type.name`).

---

## CU 2.1 · Ajouter une table

Fichier : `e2e/test_cu_2_1_ajouter_table.py` · Route : `POST /api/projets/{id_projet}/tables` · Dossier : § 4.4 et § 5.1.6.

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Ajout d'une table avec clé primaire (OK) | `test_t01_ajout_d_une_table_avec_cle_primaire` | `tables.spec.ts` « ajouter une table l'affiche dans la liste et sur le canevas » | RG-08, RG-09, RG-16, P4 | auto + navigateur |
| T2 Table sans clé primaire (Reporté) | `test_t02_table_sans_cle_primaire` | | EX-05, RG-12 | auto (API) ; l'éditeur ne permet pas encore de la créer |
| T3 Utilisateur non identifié ou inconnu (Reporté) | `test_t03_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto (API) |
| T4 Utilisateur qui n'est pas concepteur (Reporté) | `test_t04_utilisateur_qui_n_est_pas_concepteur` | `tables.spec.ts` « un relecteur ne peut pas modifier le schéma (403) » | RG-05, RG-06, EX-08 | auto + navigateur |
| T5 Table invalide (OK) | `test_t05_table_invalide` (colonne sans type, nom vide) | `tables.spec.ts` « le nom de la table est contrôlé avant l'envoi » (contrôle du front) | P2 | auto |

Cas ajoutés (réserves du cahier) :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_nom_deja_pris_casse_ignoree` | « COMMANDE » après « commande » : 422 | RG-10 |
| `test_extra_identifiant_deja_utilise` | Identifiant ChartDB déjà présent : 422 | P3, RG-09 |
| `test_extra_type_non_admis_pour_le_dialecte` | Type inconnu : 422 | RG-11 |
| `test_extra_valeur_refusee_par_la_base` | Caractère NUL : 422, rien n'est enregistré | § 4.4.7 |
| `test_extra_nom_reserve_avertissement` | « order » : 201 avec `NOM_RESERVE` | RG-10 |
| `test_extra_restauration_d_une_table_supprimee` | Identifiant d'une table supprimée : restaurée, `restauree` vrai | RG-09, RG-15, RG-16 |
| `test_extra_concepteur_non_responsable` | Un concepteur non responsable ajoute une table | RG-06, § 2.5 |
| `test_extra_ordre_403_avant_422` | Table invalide envoyée par un relecteur : 403 | § 4.4.7 (ordre 401, 403, 422) |

Non couvert : la prise de main (RG-29, CU 2.6), la diffusion en temps réel, le comportement de l'éditeur en cas d'erreur
avec écriture optimiste (DRAFTDB-45).

---

## CU 2.3 · Supprimer une table

Fichier : `e2e/test_cu_2_3_supprimer_table.py` · Route : `DELETE /api/projets/{id_projet}/tables/{id_table}` ·
Dossier : § 4.6 et § 5.1.7. Le jeu de données P1 (T1 « client » avec un index et une clé étrangère entrante depuis
T3 « commande ») est préparé par la route d'import.

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Premier appel sans confirmation (OK) | `test_t01_premier_appel_sans_confirmation` | `tables.spec.ts` « supprimer une table demande une confirmation puis la retire » | P2 | auto + navigateur |
| T2 Second appel avec confirmation (OK) | `test_t02_second_appel_avec_confirmation` | même test | RG-16, P4 | auto + navigateur |
| T3 Utilisateur non identifié ou inconnu (Reporté) | `test_t03_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto (API) |
| T4 Non-participant ou non concepteur (Reporté) | `test_t04_non_participant_ou_non_concepteur` | | RG-05, EX-08, RG-06 | auto (API) |
| T5 Affichage après suppression (OK) | `test_t05_affichage_apres_suppression` (sauté : « Manuel ») | `tables.spec.ts` « supprimer une table… » ; `test_extra_etat_apres_suppression` couvre la partie serveur | scénario 8 | manuel (couvert côté front) |

Cas ajoutés (réserves du cahier) :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_etat_apres_suppression` | À l'ouverture, la table et sa relation ont disparu, l'autre table garde sa position | RG-13, RG-15 |
| `test_extra_confirmation_meme_sans_lien` | Table sans lien : 409 quand même, listes vides | § 4.6.4 |
| `test_extra_nom_libere_apres_suppression` | Le nom d'une table supprimée est de nouveau disponible | RG-10 |

Non couvert : la prise de main (RG-29), deux suppressions simultanées (verrou du projet), le comportement de l'éditeur
après une erreur 403.

---

## Points à faire confirmer par l'équipe

1. **Nom de projet unique : écart entre le dossier et le code** (`test_extra_deux_projets_de_meme_nom`). Le dossier V1.5
   accepte deux projets de même nom (§ 4.1.7 « 201 », § 4.1.10 « nom non unique ») ; le code refuse le second (422), pour
   tout le serveur. Le test suit le dossier et porte un `xfail` strict (compté KO dans le bilan). À trancher par l'équipe :
   corriger le code, ou faire corriger le dossier ; dans les deux cas, retirer ensuite le `xfail` (ou inverser l'attendu).
2. **Les cas `test_extra_…`** sont à ajouter aux cahiers de recette (colonne « Cas ajoutés » de chaque CU).
3. **Le bilan** compte une colonne « Manuel » en plus de Total, OK, KO et Reporté, pour que les tests non
   automatisables ne soient pas comptés comme reportés. Un écart connu entre le dossier et le code serait marqué
   `xfail` (compté KO dans le bilan) ; il y en a un aujourd'hui (point 1).
4. **Les tests « Reporté » du sprint 1** peuvent être rejoués côté API ; côté éditeur, ils attendent le login.
