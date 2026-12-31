# Matrice de recette : cahiers des sprints 1 et 2, et tests automatisés

Ce document relie, pour chaque cas d'utilisation (CU) traité, **chaque test du cahier de recette** au test qui
l'automatise. Il sert de référence pour la recette : on y voit ce qui est rejoué automatiquement, ce qui reste à jouer
à la main, et les cas ajoutés en plus du cahier.

- **Sources des attendus** : les cahiers de recette du sprint 1 (CU 1.1, 1.5, 1.6, 2.1, 2.3), le catalogue des
  cahiers du sprint 2 (CU 2.2, 2.4, 3.1) et le dossier de conception V1.5 (chapitre 4 et § 5.1). Les attendus ne
  viennent **pas** de `docs/CONTRAT_API.md`, qui décrit le code. Seule exception, signalée dans chaque fichier : la
  **forme des requêtes** que le dossier laisse « à valider » (corps du PATCH du CU 2.2, route et corps du CU 3.1),
  lue dans le code.
- **Périmètre** : les CU dont la route est dans `develop`, soit les CU 1.1, 1.5, 1.6, 2.1 et 2.3 (sprint 1) et les
  CU 2.2, 2.4 et 3.1 (sprint 2). Les CU **3.2** (route livrée, tests à écrire) et **3.3** (calcul fait
  dans le navigateur) ne sont pas encore traités ici. Le CU **2.5** a des tests, mais pas de cahier. Le CU **1.2** a des tests, mais son
  cahier (DRAFTDB-104) n'est pas encore disponible. Il en est de même des CU **1.3** (cahier DRAFTDB-108) et **1.4**
  (cahier DRAFTDB-112).

## Lire ce document

| Colonne | Sens |
|---|---|
| **Cahier** | Numéro et intitulé du test dans le cahier de recette ; pour le sprint 1, son statut au 25/11/2026 (OK, Reporté). Les cahiers du sprint 2 n'ont pas encore de résultat relevé à la main. |
| **Test API** | Test de bout en bout du back (`e2e/`, pytest) : vrai serveur, vraie base, requêtes HTTP |
| **Test navigateur** | Test Playwright du dépôt front (`e2e/` du front, avec `E2E_BACK=1`), s'il existe déjà |
| **Règles** | Règles de gestion (RG), exigences (EX) et principes (P) vérifiés |

Statuts d'un test : **auto** (rejoué par un test), **manuel** (à jouer dans l'éditeur, non automatisable côté API),
**partiel** (une partie seulement est automatisée, voir la remarque).

Les tests « Reporté » du sprint 1 l'étaient parce que **l'application** (l'éditeur) ne demandait pas d'identification ni
de rôle. La connexion existe maintenant (CU 0.1 à 0.3) : ces cas sont **automatisés** côté API et peuvent être rejoués dans
l'éditeur.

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

## CU 0.1 à 0.3 · Comptes et connexion

Fichiers : `e2e/test_cu_0_1_creer_compte.py`, `test_cu_0_2_s_authentifier.py`, `test_cu_0_3_modifier_mot_de_passe.py` ·
Routes : `/api/auth/…` et `GET /api/projets` · Dossier V1.6 : § 4.1 à 4.3. Le dossier n'a pas de cahier de recette pour ces
CU : tous les cas sont en `test_extra_…`, à y reporter. Côté navigateur : `auth.spec.ts` du dépôt front.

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
| `test_extra_nom_de_projet_deja_pris` | Un second projet de même nom est refusé (422), rien n'est créé ; décision de l'équipe, le dossier V1.5 est à corriger (voir ci-dessous) | décision de l'équipe |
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

## CU 2.2 · Modifier une table

Fichier : `e2e/test_cu_2_2_modifier_table.py` · Route : `PATCH /api/projets/{id_projet}/tables/{id_table}` ·
Dossier : § 4.5 (le contrat n'est pas encore au § 5.1, voir les points à confirmer). Un seul changement par requête.
Le corps est lu dans le code : `nature` vaut `renommer_table`, `ajouter_colonne`, `renommer_colonne`,
`modifier_colonne`, `supprimer_colonne` ou `changer_cle_primaire`. Jeu de données : P1, monté par l'import (CU 1.5).

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Renommer une table | `test_t01_renommer_une_table` | | RG-09, RG-16 | auto (l'affichage reste à voir) |
| T2 Ajouter, renommer et modifier une colonne | `test_t02_ajouter_renommer_et_modifier_une_colonne` | | RG-09, RG-16 | auto |
| T3 Changer la clé primaire | `test_t03_changer_la_cle_primaire` | | RG-12 | auto |
| T4 Utilisateur non identifié ou inconnu | `test_t04_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto |
| T5 Utilisateur non autorisé | `test_t05_utilisateur_non_autorise` | | RG-05, RG-06, EX-08 | auto |
| T6 Changement mal formé | `test_t06_changement_mal_forme` (sans nature, nature inconnue, nom vide, type invalide) | | § 4.5.7 (422) | auto |
| T7 Table ou colonne introuvable | `test_t07_table_ou_colonne_introuvable` (table, colonne, table supprimée) | | RG-15 | auto |
| T8 Nom déjà pris | `test_t08_nom_deja_pris` (table, colonne) | | RG-10 | auto |
| T9 Clé primaire rendue nullable | `test_t09_cle_primaire_rendue_nullable` (colonne de la clé, colonne nullable ajoutée) | | RG-12 | auto |
| T10 Suppression d'une colonne liée : confirmation | `test_t10_suppression_d_une_colonne_liee_confirmation` | | RG-15, P4 | auto |
| T11 Avertissements non bloquants | `test_t11_avertissements_non_bloquants` | | RG-12, RG-13, EX-05 | auto |
| T12 Deux concepteurs sur le même élément | `test_t12_deux_concepteurs_sur_le_meme_element` (deux fils et une barrière : propriétés différentes, puis même colonne renommée de deux façons) | | RG-16, P2 | auto (concurrence réelle) |

Cas ajoutés :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_ordre_403_avant_422` | Changement mal formé envoyé par un relecteur : 403 | § 4.5.7 (ordre des contrôles) |
| `test_extra_ordre_422_avant_404` | Changement mal formé visant une table inexistante : 422 | § 4.5.7 |
| `test_extra_concepteur_non_responsable` | Un concepteur non responsable (U2) modifie une table | RG-06 |
| `test_extra_renommer_en_changeant_la_casse` | « commandes » vers « COMMANDES » : la table n'entre pas en conflit avec elle-même | RG-10 |
| `test_extra_nom_pris_casse_ignoree` | « CLIENTS » alors que « clients » existe : 422 | RG-10 |
| `test_extra_identifiant_de_colonne_deja_utilise` | Ajout d'une colonne dont l'identifiant existe déjà : 422 | P3, RG-09 |
| `test_extra_nom_de_colonne_deja_pris_a_l_ajout` | Ajout d'une colonne nommée comme une colonne de la table : 422 | RG-10 |
| `test_extra_suppression_d_une_colonne_libre_sans_confirmation` | Colonne sans lien : 200 sans confirmation | § 4.5.7, RG-15 |
| `test_extra_confirmation_en_chaine_de_requete` | `?confirme_suppression=true` accepté, comme au CU 2.3 | § 4.5.12 |
| `test_extra_valeur_refusee_par_la_base` | Caractère NUL : 422, rien n'est enregistré | réserve du cahier |
| `test_extra_projet_inexistant` | Projet inexistant : 404 | cohérence CU 1.5, 1.6, 2.4 |
| `test_extra_nom_libere_par_un_renommage` | Le nom qu'une table quitte est de nouveau disponible | RG-10 |

Non couvert : la prise de main (RG-29, CU 2.6), la diffusion en temps réel et la présence (EX-02).
Le test 12 a été **vérifié** en retirant le verrou `FOR UPDATE` sur une copie du serveur : il échoue alors à chaque essai.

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

## CU 2.4 · Relier deux tables par une clé étrangère

Fichier : `e2e/test_cu_2_4_relier_tables.py` · Route : `POST /api/projets/{id_projet}/relations` ·
Dossier : § 4.7 (le contrat est au § 4.7.12 : le § 5.1 ne décrit pas cette route). Ticket : DRAFTDB-17.

Le jeu de données **P1** des cahiers du sprint 2 (`clients`, `commandes`, `produits`, `lignes_commande`,
`categories`, la relation `fk_commandes_clients` et l'index `idx_commandes_date`) est monté par la route d'import
(CU 1.5), seule route capable de créer plusieurs tables et une relation d'un coup. Il est dans `e2e/donnees.py`
(`diagramme_p1`) et servira aussi aux CU 2.2 et 3.1.

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Création nominale d'une relation | `test_t01_creation_nominale_d_une_relation` | | RG-13, RG-16, P1, P4 | auto (l'affichage dans l'éditeur reste à voir) |
| T2 Utilisateur non identifié ou inconnu | `test_t02_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto |
| T3 Utilisateur non autorisé | `test_t03_utilisateur_non_autorise` | | RG-05, RG-06, EX-08 | auto |
| T4 Relation mal formée | `test_t04_relation_mal_formee` (champ absent, cardinalité « plusieurs », identifiant de 26 caractères) | | § 4.7.7 (422 de forme) | auto |
| T5 Table ou colonne introuvable | `test_t05_table_ou_colonne_introuvable` (table, colonne, colonne d'une autre table, table supprimée) | | RG-15 | auto |
| T6 Identifiant de relation déjà utilisé | `test_t06_identifiant_de_relation_deja_utilise` | | P3 | auto |
| T7 Colonne source identique à la colonne cible | `test_t07_colonne_source_identique_a_la_colonne_cible` | | RG-13 | auto |
| T8 Cible ni clé primaire ni unique | `test_t08_cible_ni_cle_primaire_ni_unique` (colonne ordinaire, colonne d'une clé primaire composite) | | RG-13 | auto |
| T9 Nom de relation déjà utilisé | `test_t09_nom_de_relation_deja_utilise` | | RG-10, § 4.7.4 | auto |
| T10 Types incompatibles : relation créée avec avertissement | `test_t10_types_incompatibles_relation_creee_avec_avertissement` | | RG-13, EX-05 | auto |
| T11 Relation en double et relation vers la même table | `test_t11_relation_en_double_et_relation_vers_la_meme_table` | | EX-05 | auto |
| T12 Sens du lien tracé dans l'éditeur **[éditeur]** | `test_t12_sens_du_lien_trace_dans_l_editeur` (sauté : « Manuel ») | | § 4.7.4 (sens de la relation) | manuel ; la partie serveur est couverte par `test_extra_le_serveur_n_inverse_pas_la_relation_recue` |
| T13 Refus affiché et nom par défaut trop long **[éditeur]** | `test_t13_refus_affiche_et_nom_par_defaut_trop_long` (sauté : « Manuel ») | | § 4.7.10 (côté éditeur) | manuel ; le refus 422 est couvert par le test 8 |

Cas ajoutés (réserves du cahier et § 4.7.7) :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_concepteur_non_responsable` | Un concepteur non responsable (U2) crée la relation ; l'opération porte son identifiant | RG-06, § 4.7.8 |
| `test_extra_ordre_403_avant_422` | Relation mal formée envoyée par un relecteur : 403, pas 422 | § 4.7.7 (ordre 401, 403, 422) |
| `test_extra_le_serveur_n_inverse_pas_la_relation_recue` | `clients.id_client` (one) vers `commandes.id_client` (many) envoyée telle quelle : 422, le serveur n'inverse rien | § 4.7.4, § 4.7.10 |
| `test_extra_types_differents_mais_compatibles` | `int` vers `bigint` : 201 avec un avertissement, qui n'est pas `TYPE_INCOMPATIBLE` | § 4.7.7 |
| `test_extra_valeur_refusee_par_la_base` | Caractère NUL dans le nom : 422, rien n'est enregistré | § 4.7.7 (transaction annulée) |
| `test_extra_projet_inexistant` | Projet inexistant : 404 | ordre des contrôles, cohérence avec les CU 1.5 et 1.6 |
| `test_extra_relation_masquee_par_la_suppression_de_sa_table` | La relation disparaît du schéma courant avec sa table, sa ligne reste en base | RG-15, P4 |
| `test_extra_relation_apres_restauration_de_la_table` | La relation réapparaît quand la table est restaurée | RG-15, § 4.4.10 |
| `test_extra_modifier_une_relation` | Renommer puis passer en plusieurs à plusieurs : 200, avertissement `CLE_ETRANGERE_RETIREE`, une opération à chaque fois | RG-10, RG-16, choix à valider |
| `test_extra_modifier_ne_change_pas_les_colonnes` | Relier une autre colonne par `PUT` : 422, rien n'est enregistré | choix à valider |

Non couvert : la suppression d'une relation (contrat non écrit dans le dossier), la prise de main
(RG-29, CU 2.6), la définition exacte de la compatibilité des types (non définie, seul le traitement l'est), la
diffusion en temps réel, et la suppression de la table cible par un autre concepteur **pendant** la création (course
réelle sous verrou, non reproductible de façon fiable depuis l'API).

---

## CU 3.1 · Créer une version nommée

Fichier : `e2e/test_cu_3_1_creer_version.py` · Route : `POST /api/projets/{id_projet}/versions` (corps `nom`,
`description`) · Dossier : § 4.9. **La route et le corps ne sont pas fixés par le dossier** (§ 4.9.1 « à définir », § 4.9.12) :
ils sont lus dans le code. Jeu de données : P1, monté par l'import (CU 1.5). Les tests 2 et 11 s'appuient aussi sur les
CU 2.2 (renommage d'une colonne), 2.3 (suppression d'une table) et 3.2 (consultation d'une version).

| Cahier | Test API | Test navigateur | Règles | Statut |
|---|---|---|---|---|
| T1 Création nominale d'une version nommée | `test_t01_creation_nominale_d_une_version_nommee` | | RG-17, RG-18, RG-19, P3 | auto (l'historique de l'éditeur reste à voir) |
| T2 Numéro de version suivant | `test_t02_numero_de_version_suivant` | | RG-16, RG-18 | auto |
| T3 Utilisateur non identifié ou inconnu | `test_t03_utilisateur_non_identifie_ou_inconnu` | | tableau des erreurs (401) | auto |
| T4 Utilisateur qui ne participe pas au projet | `test_t04_utilisateur_qui_ne_participe_pas_au_projet` | | RG-05, EX-08 | auto |
| T5 Participant qui n'est pas responsable | `test_t05_participant_qui_n_est_pas_responsable` | | RG-18 | auto |
| T6 Nom ou description absent | `test_t06_nom_ou_description_absent` (sans nom, nom vide, sans description, description vide) | | RG-18 | auto |
| T7 Nom déjà pris dans le projet | `test_t07_nom_deja_pris_dans_le_projet` | | RG-18 | auto |
| T8 Version sans changement ou schéma vide | `test_t08_version_sans_changement_ou_schema_vide` | | § 4.9.7 (à valider) | auto |
| T9 Version non modifiable | `test_t09_version_non_modifiable` (PATCH, PUT, DELETE : 404 ou 405) | | RG-18, P4 | auto |
| T10 Deux créations simultanées | `test_t10_deux_creations_simultanees` (deux fils et une barrière) | | P2, RG-18 | auto (concurrence réelle) |
| T11 Instantané sans éléments supprimés | `test_t11_instantane_sans_elements_supprimes` | | RG-15 | auto |

Cas ajoutés :

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_ordre_403_avant_422` | Corps invalide envoyé par un concepteur non responsable : 403 | § 4.9.7 (ordre) |
| `test_extra_meme_nom_dans_un_autre_projet` | Même nom accepté dans un autre projet, numérotation repartie de 1 | RG-18, § 4.9.5 |
| `test_extra_valeur_refusee_par_la_base` | Caractère NUL : 422, rien n'est enregistré | § 4.9.7 |
| `test_extra_la_version_ne_touche_pas_au_schema` | Ni séquence, ni opérations, ni éléments du schéma ne changent | § 4.9.9, P4 |
| `test_extra_instantane_fige_apres_modification_du_schema` | Une modification ultérieure ne change pas l'instantané | RG-17, RG-18 |
| `test_extra_projet_inexistant` | Projet inexistant : 404 | cohérence CU 1.5, 1.6, 2.2, 2.4 |

Non couvert : les longueurs maximales du nom et de la description (le dossier ne les précise pas), la prise de main
(RG-29), la diffusion en temps réel, la performance d'un instantané de 1 Mo.
Le test 10 a été **vérifié** en retirant le verrou `FOR UPDATE` sur une copie du serveur : il échoue alors (2 essais sur 5).

---

## CU 1.2 · Inviter un participant

Fichiers : `e2e/test_cu_1_2_inviter.py` , `e2e/test_cu_1_2_temps_reel.py` (canal WebSocket) et
`e2e/test_cu_1_2_diffusion.py` (diffusion des modifications) et
`e2e/test_cu_1_2_disposition.py` (position et couleur) et
`e2e/test_cu_1_2_ephemeres.py` (présence, déplacements en direct, curseurs)

`e2e/test_cu_1_2_inviter.py` · Routes : `POST /api/projets/{id_projet}/participants` · Cahier DRAFTDB-104
**non disponible** : tous les cas sont `extra`, et les attendus viennent de la matrice des droits, de RG-06 et du
contrat proposé (le dossier ne détaille pas ce CU).

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_invite_concepteur_ouvre_et_modifie` | L'invité concepteur passe de 403 à 200 à l'ouverture et ajoute une table | RG-05, RG-06, EX-08 |
| `test_extra_invite_relecteur_ne_modifie_pas` | L'invité relecteur ouvre le projet ; son ajout de table répond 403 | RG-06 |
| `test_extra_seul_le_responsable_invite` | Un concepteur non responsable reçoit 403 | matrice des droits, § 2.5 |
| `test_extra_invitations_simultanees` | Deux invitations en même temps : un 201, un 409, un seul événement | P2 |
| `test_extra_fermeture_4401` (6 variantes) | `auth` absent, mal formé ou d'un inconnu : fermeture 4401 | EX-08 |
| `test_extra_fermeture_4404` | Projet inexistant : fermeture 4404 | |
| `test_extra_fermeture_4403` | Non-participant : fermeture 4403 | EX-08 |
| `test_extra_identifiant_de_projet_invalide` | Identifiant non UUID : refus avant l'ouverture | |
| `test_extra_deux_clients_se_voient_arriver_et_partir` | `auth_ok`, `connexion_ouverte`, `connexion_fermee` | EX-02 |
| `test_extra_invitation_annoncee_puis_invite_connecte` | `participant_ajoute` reçu en direct, puis l'invité se connecte | EX-06 |
| `test_extra_les_sockets_ne_retiennent_pas_le_pool` | 20 canaux ouverts : l'ouverture du projet répond toujours | |
| `test_extra_chaque_modification_est_recue` | A écrit, B reçoit ajout, modification, suppression et restauration | EX-06, RG-16 |
| `test_extra_import_recu_avec_demande_de_rechargement` | Import : résumé et `recharger` | EX-06 |
| `test_extra_auteur_recoit_aussi_son_operation` | L'auteur reçoit son opération | |
| `test_extra_une_ecriture_refusee_n_est_pas_diffusee` | 403 et 422 : rien n'est envoyé | P2 |
| `test_extra_le_relecteur_recoit_tout` | Le relecteur reçoit, sans pouvoir modifier | RG-06 |
| `test_extra_ecritures_simultanees_sans_trou` | 20 écritures en même temps : numéros 1 à 20 | EX-01, RG-16 |
| `test_extra_deplacement_enregistre_et_recu` | Deux tables déplacées : une opération, reçue et enregistrée | EX-06, RG-16 |
| `test_extra_renommer_ne_ramene_pas_la_table` | A déplace, B renomme : la nouvelle position reste chez les deux | EX-01 |
| `test_extra_relecteur_ne_deplace_pas` | 403 pour un relecteur, position inchangée | RG-06 |
| `test_extra_presence_deplacement_et_curseur_relayes` | Les trois messages arrivent à l'autre, avec l'auteur | EX-02 |
| `test_extra_relecteur_ne_deplace_pas_en_direct` | `erreur` à l'auteur, qui reste connecté | RG-06 |
| `test_extra_auteur_coupe_en_plein_glisser` | `connexion_fermee` reçu ; position et historique inchangés | |

## CU 1.3 · Modifier les rôles d'un participant

Fichiers : `e2e/test_cu_1_3_modifier_roles.py` et `e2e/test_cu_1_3_transmettre_responsable.py` · Routes :
`PATCH …/participants/{id_utilisateur}` et `PUT …/responsable` · Cahier DRAFTDB-108 **non disponible** : tous les cas
sont `extra`, et les attendus viennent du § 4.3 (document « CU 1.3 V2.1 »). La prise de main est insérée en SQL,
pour ne pas dépendre du CU 2.6.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_perte_du_role_effet_immediat` | Ajout de table 201 puis 403 avec le même jeton ; journal | P2, RG-30 |
| `test_extra_perte_du_role_termine_la_main` | Prise `TERMINEE` / `RETIREE`, demande `ANNULEE` | RG-28 |
| `test_extra_refus_sans_effet` (rôles, 6 variantes) | 403, 422, `AUCUN_ROLE`, `PARTICIPANT_INTROUVABLE` : rien ne change | RG-06, EX-08 |
| `test_extra_non_identifie` (rôles) | 401 | EX-08 |
| `test_extra_la_seance_est_prevenue` | `roles_modifies` puis `main_liberee` reçus par un autre client | P2 |
| `test_extra_deux_onglets_perdent_le_role` | `deplacement` refusé sur les deux onglets | RG-06 |
| `test_extra_confirmation_puis_droits_echanges` | 409 sans effet, puis transmission, annonce et droits échangés | RG-04, RG-05 |
| `test_extra_refus_sans_effet` (transmission, 4 variantes) | 403, `DEJA_RESPONSABLE`, `NON_PARTICIPANT` : rien ne change | RG-04, RG-05 |
| `test_extra_corps_invalide` | Identifiant non UUID : 422 en liste | |
| `test_extra_non_identifie` (transmission) | 401 | EX-08 |
| `test_extra_transmissions_simultanees` | Un 200, un 403, un seul événement | P2, RG-04 |

Non couvert : le contrôle « au moins un rôle » fait par l'éditeur.

## CU 1.4 · Retirer un participant

Fichier : `e2e/test_cu_1_4_retirer_participant.py` · Route : `DELETE …/participants/{id_utilisateur}` · Cahier
DRAFTDB-112 **non disponible** : tous les cas sont `extra`, et les attendus viennent du § 4.4. La prise de main est
insérée en SQL, pour ne pas dépendre du CU 2.6.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_deux_onglets_fermes_et_seance_prevenue` | `acces_retire` puis 4403 sur chaque onglet, annonces aux autres, reconnexion et accès refusés, main terminée | EX-08, RG-28, RG-30 |
| `test_extra_onglet_ferme_par_le_client_pendant_le_retrait` | 200, l'autre onglet fermé en 4403, un départ annoncé par onglet | EX-08 |
| `test_extra_autre_projet_intact` | La connexion et l'accès sur un autre projet sont conservés | RG-05 |
| `test_extra_retrait_sans_seance_puis_invitation` | 200 sans séance ; réinvitée, la personne se reconnecte | RG-05 |
| `test_extra_refus_sans_effet` (5 variantes) | 403, `RESPONSABLE_NON_RETIRABLE`, `PARTICIPANT_INTROUVABLE` : rien ne change ni n'est annoncé | RG-04, EX-08 |
| `test_extra_identification_et_identifiant` | 401 ; identifiant non UUID : 422 | EX-08 |
| `test_extra_retrait_et_transmission_simultanes` | Un seul des deux réussit, le responsable garde sa participation | P2, RG-04, RG-05 |
| `test_extra_retraits_simultanes` | Un 200, un 404, un seul événement | P2 |

Non couvert : la demande de confirmation faite par l'éditeur. **Limite** (RG-07) : les contributions d'une personne
retirée restent en base, mais le nom d'un auteur retiré n'est donné par aucune route, sauf dans les discussions.

## CU 2.5 · Vérifier la cohérence du schéma

Fichier : `e2e/test_cu_2_5_verifier_coherence.py` · Route : `GET …/coherence` (contrat, § 3.23) · Pas de cahier : tous les
cas sont `extra`, et les attendus viennent du dossier V1.6 (§ 4.16).

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_problemes_classes_avec_leur_element` | Erreurs et avertissements avec leur élément ; le schéma n'est pas modifié | RG-12, RG-13, RG-16 |
| `test_extra_colonne_orpheline` | Colonne sans clé, relation ni index signalée, puis plus rien une fois reliée | § 4.16.4 |
| `test_extra_table_supprimee_ignoree` | Une table supprimée n'est plus vérifiée | RG-15 |
| `test_extra_droits` | 200 pour un relecteur, 403 pour un étranger, 401 sans identification | EX-08 |

Chaque règle est détaillée dans `tests/test_coherence.py`. Non couvert ici : l'affichage dans l'onglet « Vérifier ».

## CU 3.7 · Exporter le schéma en SQL

Fichier : `e2e/test_cu_3_7_exporter_sql.py` · Route : `POST …/scripts/creation` (contrat, § 3.24) · Pas de cahier : les
attendus viennent du cahier des charges (§ 3.4.7).

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_exporter_l_etat_courant` | Version automatique, script conservé, journal, schéma inchangé (deux SGBD) | RG-22, RG-30 |
| `test_extra_meme_schema_meme_script` | Génération déterministe | cahier des charges |
| `test_extra_reserve_au_responsable` | 403 pour un relecteur et un étranger | RG-21 |
| `test_extra_schema_vide` | 422 `SCHEMA_VIDE`, rien n'est écrit | choix à valider |

`tests/test_generation_creation.py` et `tests/test_export_sql.py` exécutent les scripts dans une base PostgreSQL neuve.
L'exécution dans MySQL se vérifie à la main : la CI n'a pas de serveur MySQL.

## CU 2.6 · Demander la main

Fichier : `e2e/test_cu_2_6_demander_la_main.py` · Routes : `…/main` (contrat, § 3.21) · Pas de cahier : tous les cas sont
`extra`, et les attendus viennent du cahier des charges et des règles RG-28 et RG-29.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_demande_acceptee_en_direct` | Demande puis acceptation vues par la séance et par un nouvel arrivant | EX-16 |
| `test_extra_demande_refusee` | Demandeur prévenu, qui peut redemander | EX-16 |
| `test_extra_seul_le_detenteur_modifie` | 409 `MAIN_DETENUE` pour le responsable, 200 pour le détenteur, glisser refusé | RG-29 |
| `test_extra_acceptations_simultanees` | Jamais deux détenteurs (10 essais) | RG-28, P2 |
| `test_extra_demandes_simultanees_de_la_meme_personne` | Une seule demande inscrite sur quatre envois | P2 |
| `test_extra_absence_de_30_s_et_redemarrage` | Main gardée après un redémarrage, libérée après 30 s réelles d'absence (test de 35 s) | EX-17, RG-28 |

## CU 2.7 · Rendre la main

Fichier : `e2e/test_cu_2_7_rendre_la_main.py` · Route : `DELETE …/main` · Pas de cahier non plus.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_rendre_ou_retirer` (2 variantes) | Motif `RENDUE` ou `RETIREE`, en base et en direct | RG-28 |
| `test_extra_un_autre_concepteur_ne_retire_pas_la_main` | 403 | RG-28 |

## CU 3.4 · Soumettre une version à approbation

Fichier : `e2e/test_cu_3_4_soumettre_version.py` · Route : `POST …/versions/{id_version}/soumission` (contrat, § 3.25) ·
Pas de cahier : tous les cas sont `extra`, et les attendus viennent du cahier des charges (§ 3.4.4) et de RG-19.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_soumission_signalee_en_direct` | Version en attente dans la liste, séance prévenue, événement au journal | RG-19, RG-30 |
| `test_extra_seul_un_brouillon_se_soumet` | 409 `STATUT_INVALIDE` à la seconde soumission | RG-19 |
| `test_extra_il_faut_un_relecteur` | 409 `AUCUN_RELECTEUR`, version toujours au brouillon | RG-19 |
| `test_extra_droits` | 403 pour un relecteur seul et un étranger, 401, 404 | matrice des droits |
| `test_extra_soumissions_simultanees` | Un 200, un 409, un seul événement | P2 |

Non couvert : l'affichage de la demande chez les relecteurs, dans l'éditeur.

## CU 3.5 · Approuver ou refuser une version

Fichier : `e2e/test_cu_3_5_decider_version.py` · Route : `POST …/versions/{id_version}/decision` (contrat, § 3.26) · Pas de
cahier : tous les cas sont `extra`, et les attendus viennent du cahier des charges (§ 3.4.5) et de RG-20.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_decision_tracee_et_annoncee` (2 variantes) | Relecteur, date et motif gardés, séance prévenue, événement au journal | RG-20, RG-30 |
| `test_extra_un_refus_exige_un_motif` | 422 sans motif ou avec des espaces, version toujours en attente | RG-20 |
| `test_extra_une_decision_ne_se_modifie_pas` | 409 pour décider ou soumettre de nouveau, et pour un brouillon | RG-19, RG-20 |
| `test_extra_droits` | 403 pour le responsable, un concepteur et un étranger, 401, 404 | EX-15 |
| `test_extra_decisions_simultanees` | Deux relecteurs en même temps : une seule décision (10 essais) | RG-20, P2 |

Non couvert : la comparaison avec la dernière version approuvée (CU 3.3), faite dans l'éditeur.

## CU 3.6 · Générer le script de migration

Fichier : `e2e/test_cu_3_6_script_migration.py` · Route : `POST …/scripts/migration` (contrat, § 3.27) · Pas de cahier :
les attendus viennent du cahier des charges (§ 3.4.6).

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_seulement_vers_une_version_approuvee` | 409 vers une version en attente, rien n'est écrit | EX-15, RG-21 |
| `test_extra_pertes_signalees_puis_confirmees` (2 SGBD) | 409 avec la liste, puis 201 une fois confirmées | EX-04, RG-22, RG-23 |
| `test_extra_reserve_au_responsable` | 403 pour un relecteur et un étranger | RG-21 |

`tests/test_generation_migration.py` exécute les scripts dans PostgreSQL : créer A puis migrer vers B doit donner la
même base que créer B, y compris pour des changements tirés au hasard. Dans MySQL, cela se vérifie à la main.


## CU 2.8 · Ouvrir une discussion

Fichier : `e2e/test_cu_2_8_ouvrir_discussion.py` · Routes : `GET` et `POST …/discussions` (contrat, § 3.28) · Pas de cahier :
tous les cas sont `extra`, et les attendus viennent du cahier des charges et des règles RG-25, RG-26 et RG-29.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_ouverture_vue_en_direct` | Fil sur une colonne, reçu par toute la séance, sans opération numérotée | EX-10 |
| `test_extra_pendant_une_prise_de_main` | Un autre que le détenteur peut ouvrir un fil | RG-29 |
| `test_extra_plusieurs_fils_sur_un_element` | Trois fils sur la même table, dans l'ordre | CU 2.8 |
| `test_extra_fil_conserve_apres_renommage_et_suppression` | Nom à jour, puis `supprime` à vrai | RG-25, EX-12 |
| `test_extra_fil_conserve_apres_un_import` | Le remplacement du schéma ne perd aucun fil | EX-12, P4 |
| `test_extra_message_vide` (3 variantes) | 422, rien d'écrit | RG-26 |
| `test_extra_droits` | Tous les rôles acceptés ; 403 pour un étranger, 401 sans compte | EX-08 |

## CU 2.9 · Répondre dans une discussion

Fichier : `e2e/test_cu_2_9_repondre_discussion.py` · Route : `POST …/discussions/{id_discussion}/messages` (contrat, § 3.29) ·
Pas de cahier non plus.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_reponse_vue_en_direct` | Réponse à la suite du fil, reçue par toute la séance | EX-11 |
| `test_extra_reponses_simultanees` | Huit réponses en même temps : toutes gardées, dates croissantes | P2 |
| `test_extra_element_supprime` | On répond encore après la suppression de la table | RG-25 |
| `test_extra_message_vide` (3 variantes) | 422, rien d'écrit | RG-26 |
| `test_extra_droits` | Tous les rôles acceptés ; 403 et 401 sinon | EX-08 |
| `test_extra_discussion_d_un_autre_projet` | 404 | EX-08 |

## CU 2.10 · Clôturer une discussion

Fichier : `e2e/test_cu_2_10_cloturer_discussion.py` · Routes : `POST …/discussions/{id_discussion}/cloture` et
`GET …/discussions?id_version=…` (contrat, § 3.30) · Pas de cahier non plus.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_cloture_vue_en_direct` (2 variantes) | Statut, auteur, date et décision facultative, reçus par toute la séance | EX-11, RG-26 |
| `test_extra_plus_de_reponse_apres_la_cloture` | 409 pour une réponse et pour une seconde clôture ; rien d'effacé | RG-27 |
| `test_extra_repondre_et_cloturer_en_meme_temps` | Jamais de réponse après la clôture (10 essais) | RG-27, P2 |
| `test_extra_clotures_simultanees` | Une seule clôture sur quatre envois | P2 |
| `test_extra_discussions_d_une_version` | Fils, messages et statut à la date de chaque version | EX-13 |
| `test_extra_version_introuvable` | 404 | EX-13 |
| `test_extra_droits` | Tous les rôles acceptés ; 403 et 401 sinon | EX-08 |

## CU 2.11 · Rouvrir une discussion

Fichier : `e2e/test_cu_2_11_rouvrir_discussion.py` · Route : `POST …/discussions/{id_discussion}/reouverture` (contrat,
§ 3.31) · Pas de cahier non plus.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_reouverture_vue_en_direct` (2 variantes) | Statut, auteur et raison facultative reçus par toute la séance ; la décision reste | RG-26 |
| `test_extra_repondre_apres_la_reouverture` | On répond de nouveau | RG-27 |
| `test_extra_seule_une_discussion_reglee` | 409 sur une discussion ouverte | CU 2.11 |
| `test_extra_reouvertures_simultanees` | Une seule réouverture sur quatre envois | P2 |
| `test_extra_version_d_avant_la_reouverture` | Le fil reste réglé dans la version prise entre-temps | EX-13 |
| `test_extra_droits` | Tous les rôles acceptés ; 403 et 401 sinon | EX-08 |

## Santé · API démarrée alors que la base est arrêtée (hors cas d'utilisation)

Fichier : `e2e/test_cu_0_0_sante_base_arretee.py` · Routes : `GET /api/health` et `GET /api/projets/{id_projet}` ·
Dossier : § 5.6.3 (limites). Ajouté avec le passage en asynchrone : asyncpg ne lève pas la même erreur que psycopg quand
la base est arrêtée, ce qui avait fait répondre 500 à la route de santé au lieu de 503. Ces tests démarrent un second
serveur dont la base est injoignable ; ils n'ont pas besoin de la pile e2e.

| Test API | Ce qu'il vérifie | Règles |
|---|---|---|
| `test_extra_sante_repond_503` | Base arrêtée : `/api/health` répond 503 `{"detail": "database indisponible"}` | § 5.6.3 |
| `test_extra_autres_routes_repondent_500` | Base arrêtée : les autres routes répondent 500, et le serveur reste en vie | § 5.6.3 |

## Points à faire confirmer par l'équipe

1. **Nom de projet unique : le dossier V1.5 est à corriger** (`test_extra_nom_de_projet_deja_pris`). L'équipe a confirmé
   qu'un second projet de même nom est refusé (422), pour tout le serveur. Le dossier V1.5 dit l'inverse (§ 4.1.7
   « deux projets de même nom : 201 », § 4.1.10 « nom non unique ») : c'est une erreur du dossier. Le test suit la
   décision de l'équipe.
2. **Les cas `test_extra_…`** sont à ajouter aux cahiers de recette (colonne « Cas ajoutés » de chaque CU).
3. **Le bilan** compte une colonne « Manuel » en plus de Total, OK, KO et Reporté, pour que les tests non
   automatisables ne soient pas comptés comme reportés. Un écart connu entre le dossier et le code serait marqué
   `xfail` (compté KO dans le bilan) ; il n'y en a aucun aujourd'hui.
4. **Les tests « Reporté » du sprint 1** peuvent être rejoués côté API ; côté éditeur, ils attendent le login.
5. **CU 2.4 : le 404 n'est pas au contrat** (`test_extra_projet_inexistant`). Le § 4.7.12 ne liste que 201, 401, 403 et
   422 ; le code répond 404 pour un projet inexistant, comme les CU 1.5 et 1.6. Le test suit le code : à ajouter au
   dossier, § 4.7.7 et § 4.7.12.
6. **CU 2.4 : le code de l'avertissement « types différents mais compatibles » n'est pas nommé** par le dossier
   (§ 4.7.7 dit seulement « 201, avec un avertissement »). Le code renvoie `TYPE_DIFFERENT`, qui ne figure pas dans la
   liste du § 4.7.12 (`TYPE_INCOMPATIBLE`, `RELATION_EN_DOUBLE`, `RELATION_REFLEXIVE`…). Le test
   `test_extra_types_differents_mais_compatibles` ne contrôle donc que la présence d'un avertissement : à nommer dans
   le dossier.
7. **CU 2.4 : le § 5.1 ne contient pas le contrat de la route des relations** (il s'arrête au § 5.1.7, DELETE d'une
   table). Le contrat utilisé est celui du § 4.7.12, marqué « proposé ». À intégrer au § 5.1 du dossier.
8. **CU 2.4 : une relation masquée par la suppression logique de sa table compte-t-elle pour l'unicité du nom ?**
   Le code les compte (choix signalé dans `app/services/relations.py`), parce qu'elles réapparaissent si la table est
   restaurée (RG-09, RG-15). Le dossier ne tranche pas. Non testé en e2e, en attente de la décision.
9. **CU 2.2 : la forme du corps est à fixer dans le dossier** (§ 4.5.12 « proposition »). Le code attend un champ
   `nature` (`renommer_table`, `ajouter_colonne`, `renommer_colonne`, `modifier_colonne`, `supprimer_colonne`,
   `changer_cle_primaire`) et les champs de cette nature ; les tests suivent le code. La section « `PATCH …/tables/{id_table}` »
   annoncée au § 4.5.12 est à ajouter au § 5.1.
10. **CU 2.2 : la confirmation d'une suppression de colonne.** Le § 4.5.5 la place dans le **corps** ; le CU 2.3 (§ 5.1.7)
    et le front l'envoient en **paramètre de requête** (`?confirme_suppression=true`). Le code accepte les deux ; les
    tests du cahier utilisent le corps (dossier), `test_extra_confirmation_en_chaine_de_requete` la requête. À unifier.
11. **CU 2.2 : le code de l'avertissement « lien devenu incompatible » n'est pas nommé** par le dossier (§ 4.5.7). Le code
    renvoie `RELATION_INCOMPATIBLE`, avec l'identifiant de la relation. `test_t11_avertissements_non_bloquants` ne
    contrôle que sa présence et la relation visée : à nommer dans le dossier.
12. **CU 2.2 : le 404 d'un projet inexistant n'est pas au contrat** (§ 4.5.7), comme au CU 2.4 : le code suit les CU 1.5 et
    1.6 (`test_extra_projet_inexistant`).
13. **CU 3.1 : la route et le corps sont à fixer dans le dossier** (§ 4.9.1, § 4.9.12) : le code expose
    `POST /api/projets/{id_projet}/versions` avec `nom` et `description`, et la réponse 201 contient `id_version`,
    `numero`, `statut`, `numero_sequence`, `id_auteur`, sans instantané. À intégrer au § 5.1.
14. **CU 3.1 : longueurs maximales** non précisées par le dossier ; le code reprend celles du schéma (nom 100,
    description 500). Aucun test, faute d'attendu.
15. **CU 3.1 : version sans changement ou schéma vide** : acceptée (201), « à valider » au § 4.9.7 ; le test 8 suit le
    dossier.
16. **CU 3.2 est livré** (listes et consultation d'une version, `GET …/versions` et `GET …/versions/{id_version}`) : ses
    tests e2e ne sont pas encore écrits. Le catalogue (12 tests) est dans `CONTEXTE_RECETTE_SPRINT2.md`.
