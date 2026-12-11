# `data-testid` demandés au front pour les tests Playwright

Ce document est une **demande à l'équipe front** (dépôt `draftdb-front`). Le back ne modifie pas le front : il fournit la
liste ; l'équipe front place les attributs. But : que les tests Playwright (dossier `e2e/` du front) ne dépendent plus du
texte affiché ni de la structure visuelle.

- **Source de la liste** : `origin/develop` du front au commit `07f4003` (11/12/2026), composants lus un par un. Les
  chemins sont ceux de ce commit.
- **Statut** : l'équipe front a posé la plupart des identifiants sur la branche `feat/data-testid-recette` (commits
  `9e4ca53` et `cf725e4`), relue côté back : voir « État de la branche du front » ci-dessous. Les éléments que je n'avais
  pas pu lire en détail sont signalés « à placer » (voir la fin du document).

## État de la branche du front (`feat/data-testid-recette`)

| Point | État |
|---|---|
| Identifiants de ce document posés | **116 sur 121.** Les 8 identifiants `coherence-*` existaient déjà. |
| Changements hors `data-testid` | Aucun. Les seuls changements de code sont la transmission des props (`testId` sur `SelectBox`, `inputTestId` sur `FileUploader`, `...props` sur `EmptyState`). |
| `role="alert"` sur `relationship-error` | **Fait** (commit `cf725e4`). |
| `compare-side-base`, `compare-side-target` et leurs titres | **Posés**, avec une condition `index === 0 ? … : …`. |
| `add-field-button-{tableId}` | Posé, plus la variante `add-field-button-{tableId}-icon` pour le bouton-icône. |
| `access-denied-message` | **Absent** : c'est un toast, voir « À placer par l'équipe front ». |
| Lint, build, Vitest, Playwright sur la branche | **Non vérifiés côté back** : à lancer par le front avant le merge. |

## Pourquoi

Les sélecteurs actuels (`e2e/helpers.ts` et les specs) sont fragiles :

| Sélecteur actuel | Problème |
|---|---|
| `getByText('clients', { exact: true }).first()` | dépend du texte, du premier élément trouvé (liste ou canevas ?) |
| `getByRole('button', { name: 'Ajouter une Table' }).first()` | texte traduit (l'éditeur a 22 langues), `.first()` |
| `locator('button:has(svg.lucide-ellipsis-vertical)').first()` | dépend d'une classe d'icône |
| `getByRole('menuitem', { name: 'Supprimer la Table' })` | texte traduit |
| `locator('input[type=file]')` | dépend du composant interne `FileUploader` |
| `getByLabel('Nom', { exact: true })` | texte traduit, ambigu entre formulaires |
| `getByRole('alert')` | plusieurs alertes possibles en même temps |

## Convention

- `data-testid` en **kebab-case, en anglais**, comme les identifiants déjà en place (`coherence-*`).
- **Jamais de texte traduit ni de nom saisi** dans un identifiant.
- Un préfixe par zone. Un élément qui existe en plusieurs exemplaires prend l'**identifiant ChartDB** (ou l'UUID de la
  version) en suffixe : `table-list-item-{id}`.
- **Unique à l'écran** : si le même élément peut être affiché deux fois (panneau latéral et canevas), les deux
  exemplaires ont des identifiants différents (préfixe `canvas-` pour le canevas).
- Un `data-testid` sur le **conteneur d'une erreur** doit rester sur un élément `role="alert"` quand il existe déjà.
- On ajoute l'attribut, **rien d'autre** : aucun changement de comportement, de style ni de texte.

Priorité : **P1** = remplace un sélecteur des specs actuelles ; **P2** = CU livré sans test navigateur.

## Déjà en place : à conserver

`src/pages/editor-page/side-panel/coherence-section/coherence-section.tsx` : `coherence-section`, `coherence-source`,
`coherence-stale`, `coherence-local-mode`, `coherence-not-checked`, `coherence-errors`, `coherence-warnings`,
`coherence-alert-{code}`.

À **ajouter** dans le même fichier (P2) : `coherence-check-button` sur le bouton qui appelle `verify()` (ligne 159).

## Projet (CU 1.1) · P1

Fichier : `src/dialogs/create-diagram-dialog/create-projet-form/create-projet-form.tsx`

| Élément | `data-testid` |
|---|---|
| `Input` du nom (`id="projet-nom"`) | `project-name-input` |
| `Textarea` de la description (`id="projet-description"`) | `project-description-input` |
| Erreur du nom (`id="projet-nom-error"`, `role="alert"`) | `project-name-error` |
| Erreur de la description (`id="projet-description-error"`, `role="alert"`) | `project-description-error` |
| Bouton `type="submit"` (« Créer le projet ») | `project-submit` |
| Bouton d'annulation (dans `DialogClose`) | `project-cancel` |

## Tables (CU 2.1, 2.3) · P1

| Fichier | Élément | `data-testid` |
|---|---|---|
| `side-panel/tables-section/tables-section.tsx` (l. 199) | bouton « Ajouter une table » | `add-table-button` |
| idem (l. 186) | champ de filtre | `tables-filter-input` |
| idem | état vide de la liste (message « Aucune table ») | `tables-empty-message` |
| `dialogs/table-name-dialog/table-name-dialog.tsx` | `Input` (`id="table-name"`) | `table-name-input` |
| idem | erreur (`id="table-name-error"`, `role="alert"`) | `table-name-error` |
| idem | boutons Annuler / Confirmer | `table-name-cancel`, `table-name-confirm` |
| `…/table-list/table-list-item/table-list-item.tsx` | ligne de la liste | `table-list-item-{tableId}` |
| `…/table-list-item-header/table-list-item-header.tsx` (l. 147) | bouton « ⋮ » (`ListItemHeaderButton` dans `DropdownMenuTrigger`) | `table-menu-button-{tableId}` |
| idem (l. 220) | entrée « Supprimer la table » du menu | `table-menu-delete` |
| idem (l. 271) | `Input` de renommage de la table | `table-rename-input` |
| `canvas/table-node/table-node.tsx` | nœud de table sur le canevas | `table-node-{tableId}` |

### Confirmation de suppression (409) · P1

Fichiers : `dialogs/base-alert-dialog/base-alert-dialog.tsx` et `dialogs/base-alert-dialog/table-links-list.tsx`.
Cette boîte est **générique** (`showAlert`, réutilisée hors suppression de table) : ses identifiants le sont aussi.

| Élément | `data-testid` |
|---|---|
| `AlertDialogContent` | `alert-dialog` |
| `AlertDialogAction` (bouton de confirmation) | `alert-dialog-confirm` |
| `AlertDialogCancel` | `alert-dialog-cancel` |
| Liste des liens (`table-links-list`) | `table-links-list` |
| Liste des clés étrangères / des index | `table-links-foreign-keys`, `table-links-indexes` |
| `li` d'une clé étrangère / d'un index | `table-link-fk-{id}`, `table-link-index-{id}` |
| Message « aucun lien » | `table-links-none` |

## Colonnes (CU 2.2) · P2

Le même champ peut être affiché dans le panneau latéral et dans le mode édition du canevas : deux jeux d'identifiants.

| Élément | Panneau latéral (`table-field.tsx`) | Canevas (`table-edit-mode-field.tsx`) |
|---|---|---|
| `Input` du nom | `field-name-input-{fieldId}` | `canvas-field-name-input-{fieldId}` |
| `SelectBox` du type | `field-type-select-{fieldId}` | `canvas-field-type-select-{fieldId}` |
| Bascule « N » (nullable) | `field-nullable-toggle-{fieldId}` | `canvas-field-nullable-toggle-{fieldId}` |
| Bascule clé primaire | `field-pk-toggle-{fieldId}` | `canvas-field-pk-toggle-{fieldId}` |
| Suppression de la colonne | `field-delete-{fieldId}` | `canvas-field-delete-{fieldId}` |

Ajouter l'attribut sur les `TableFieldToggle` (`…/table-field/table-field-toggle.tsx` le transmet déjà au `Toggle`).
Bouton « Ajouter une colonne » : `add-field-button-{tableId}` dans `…/table-list-item-content/table-list-item-content.tsx`
(deux boutons existent, l. 177 et l. 217 : suffixer `-icon` celui qui est une icône seule si les deux coexistent).

## Relation (CU 2.4) · P2

Fichier : `src/dialogs/create-relationship-dialog/create-relationship-dialog.tsx`

| Élément | `data-testid` |
|---|---|
| `DialogContent` | `create-relationship-dialog` |
| `SelectBox` table source (table principale) | `relationship-primary-table-select` |
| `SelectBox` colonne source | `relationship-primary-field-select` |
| `SelectBox` table référencée | `relationship-referenced-table-select` |
| `SelectBox` colonne référencée | `relationship-referenced-field-select` |
| Message d'erreur (`<p className="… text-red-700">{errorMessage}</p>`) | `relationship-error` |
| Bouton Annuler / Créer | `relationship-cancel`, `relationship-submit` |
| Arête sur le canevas (`canvas/relationship-edge/relationship-edge.tsx`) | `relationship-edge-{relationId}` |

Le message d'erreur de cette boîte n'avait pas `role="alert"`, contrairement aux autres formulaires : l'équipe front l'a
ajouté (commit `cf725e4`).

## Menu (CU 1.5, 3.1, 3.2, 3.3) · P1 pour l'import, P2 pour les versions

Fichier : `src/pages/editor-page/top-navbar/menu/menu.tsx`

| Élément | `data-testid` |
|---|---|
| `MenubarTrigger` « Actions » (l. 184) | `menu-actions` |
| `MenubarSubTrigger` « Importer » (l. 226) | `menu-actions-import` |
| `MenubarItem` « Dump SQL (serveur) » (`openImportDumpDialog`, l. 259) | `menu-actions-import-dump` |
| `MenubarItem` « Créer une version » (l. 213) | `menu-actions-create-version` |
| `MenubarItem` « Consulter une version » (l. 216) | `menu-actions-consult-version` |
| `MenubarItem` « Comparer des versions » (l. 219) | `menu-actions-compare-versions` |

## Import d'un dump (CU 1.5) · P1

Fichier : `src/dialogs/import-dump-dialog/import-dump-dialog.tsx` (et `src/components/file-uploader/file-uploader.tsx`)

| Élément | `data-testid` |
|---|---|
| `DialogContent` | `import-dump-dialog` |
| `<input type="file">` (file-uploader.tsx, l. 111) | `import-dump-file-input` |
| `SelectTrigger` du dialecte | `import-dump-dialect-select` |
| Bouton « Importer » (étape `select`) | `import-dump-submit` |
| Boutons « Annuler » des étapes `select` et `confirm` | `import-dump-cancel` |
| Bloc de l'étape `confirm` (« remplacer le schéma ») | `import-dump-confirm` |
| Bouton « Remplacer » (`variant="destructive"`) | `import-dump-replace` |
| Bloc de l'étape `done` (succès) | `import-dump-success` |
| Liste du rapport d'import (instructions non reprises) | `import-dump-report` |
| `Alert` d'erreur (sortie de `renderError()`) | `import-dump-error` |
| Bouton « Fermer » (étape `done`) | `import-dump-close` |

## Copie locale et serveur · P1

Fichier : `src/dialogs/projet-conflict-dialog/projet-conflict-dialog.tsx`

`projet-conflict-dialog` (contenu du dialogue), `projet-conflict-keep-local`, `projet-conflict-use-server`.

## Créer une version (CU 3.1) · P2

Fichier : `src/dialogs/create-version-dialog/create-version-dialog.tsx`

| Élément | `data-testid` |
|---|---|
| `DialogContent` | `create-version-dialog` |
| `Input` du nom (`id` généré par `useId`) | `create-version-name-input` |
| `Textarea` de la description | `create-version-description-input` |
| Erreur du nom (l. 195, `role="alert"`) | `create-version-name-error` |
| Erreur de la description (l. 238, `role="alert"`) | `create-version-description-error` |
| Erreur renvoyée par le serveur (l. 256, `role="alert"`) | `create-version-error` |
| Bouton « Annuler » / bouton `type="submit"` | `create-version-cancel`, `create-version-submit` |

## Consulter une version (CU 3.2) · P2

Fichiers : `src/dialogs/consult-version-dialog/consult-version-dialog.tsx` et `version-viewer.tsx`

| Élément | `data-testid` |
|---|---|
| `DialogContent` | `consult-version-dialog` |
| Message de chargement / liste vide | `consult-version-loading`, `consult-version-empty` |
| Erreur de chargement de la liste (`role="alert"`, l. 157) | `consult-version-error` |
| Bouton « Réessayer » | `consult-version-retry` |
| `ul` des versions | `consult-version-list` |
| `li` d'une version (`key={version.id}`) | `consult-version-item-{versionId}` |
| Bouton « Consulter » de cette ligne | `consult-version-open-{versionId}` |
| Erreur à l'ouverture d'une version (`role="alert"`, l. 226) | `consult-version-open-error` |
| Bouton « Fermer » | `consult-version-close` |
| Visionneuse plein écran (`role="dialog"`) | `version-viewer` |
| Titre de la visionneuse / mention « lecture seule » | `version-viewer-title`, `version-viewer-readonly` |
| Bouton de fermeture de la visionneuse (`aria-label`) | `version-viewer-close` |
| Erreur d'affichage (`role="alert"`) | `version-viewer-error` |

## Comparer deux versions (CU 3.3) · P2

Fichier : `src/dialogs/compare-versions-dialog/compare-versions-dialog.tsx`

| Élément | `data-testid` |
|---|---|
| `DialogContent` | `compare-versions-dialog` |
| `SelectTrigger` de la première / de la seconde version | `compare-first-select`, `compare-second-select` |
| `SelectItem` « état actuel » | `compare-option-current` |
| `SelectItem` d'une version | `compare-option-{versionId}` |
| Bouton d'échange (`aria-label` swap) | `compare-swap` |
| Bouton « Comparer » | `compare-submit` |
| Erreur de chargement de la liste / de la comparaison (`role="alert"`) | `compare-list-error`, `compare-error` |
| Bouton « Réessayer » / « Fermer » | `compare-retry`, `compare-close` |
| `section` de chaque côté (base, cible) | `compare-side-base`, `compare-side-target` |
| `h3` de chaque côté (titre de la version) | `compare-side-base-title`, `compare-side-target-title` |
| Mention « ordre inversé » (`result.reordered`) | `compare-reordered` |
| Onglets « Différences » / « Description » | `compare-tab-differences`, `compare-tab-description` |
| Message « aucune différence » | `compare-no-difference` |
| `li` du résumé par nature (`added`, `removed`, `changed`) | `compare-summary-{kind}` |
| `li` d'une différence (`key` = objet, nature, id) | `compare-entry-{object}-{kind}-{id}` |

`kind` vaut `added`, `removed` ou `changed` ; `object` vaut `table`, `field`, `index` ou `relationship`
(types `DiffKind` et `DiffObject` de `src/lib/domain/diagram-diff.ts`).

## À placer par l'équipe front (non localisé ou non lu)

- **Message « Vous ne participez pas à ce projet. »** : ce n'est **pas un élément de page** mais un **toast** destructif
  (`src/pages/editor-page/use-diagram-loader.tsx`, l. 119 à 138), suivi d'une redirection vers `/`. Il n'y a donc pas de
  composant où poser l'attribut. Proposé : `access-denied-message`, avec le `testId` du `Toaster` décrit ci-dessous. Sans
  cette modification, le test navigateur vérifie la **redirection vers `/`** et le texte du toast, comme le fait déjà
  `full-stack.spec.ts`.
- **État vide de la liste des tables** (« Aucune table ») : proposé `tables-empty-message`, à placer sur son conteneur.
- **Fenêtre de modification d'une colonne** (`table-field-modal.tsx`, `TableFieldPopover`) : le bouton de suppression de la
  colonne et la confirmation (409 `CONFIRMATION_REQUISE`) de la suppression d'une colonne liée n'ont pas été lus. Les
  identifiants `field-delete-{id}` sont proposés ; la boîte de confirmation de suppression d'une **colonne** passe peut-être
  par la boîte générique `alert-dialog`.
- **Avertissements non bloquants** (`TYPE_INCOMPATIBLE`, `RELATION_EN_DOUBLE`, `NOM_RESERVE`…, EX-05) : **le front les
  affiche déjà**, sous forme de toasts (`chartdb-provider.tsx` : `notifyWarnings`, pour l'ajout d'une table l. 442, la
  modification l. 660 et la relation l. 1718). Titres : « Table ajoutée avec un avertissement », « Modification
  enregistrée avec un avertissement », « Relation ajoutée avec un avertissement ». Il manque seulement un `data-testid`
  sur ces toasts.
- **Toasts** (accès refusé, avertissements, succès d'une création de version…) : ils sont créés par `toast({...})` et le
  conteneur n'a pas d'identifiant propre. Proposition **facultative** : ajouter un champ `testId` au type `ToasterToast`
  (`src/components/toast/use-toast.ts`), le lire dans `Toaster` (`toaster.tsx`) et le poser en `data-testid` sur
  `<Toast>`. Un `'data-testid'` passé directement dans `toast({...})` ferait échouer TypeScript (propriété inconnue).
  Identifiants proposés (les trois derniers sont de nouveaux noms) :

  | Toast | `data-testid` |
  |---|---|
  | Accès refusé à l'ouverture d'un projet (`use-diagram-loader.tsx`) | `access-denied-message` |
  | Table ajoutée avec avertissement | `toast-warning-table` |
  | Modification enregistrée avec avertissement | `toast-warning-update` |
  | Relation ajoutée avec avertissement | `toast-warning-relation` |

  Sans cette modification, le texte du toast reste la vérification de repli.

## Vérifier après coup

Une fois les attributs posés, côté front : `git grep -n 'data-testid' -- src ':!*__tests__*'` doit retrouver chaque
identifiant de ce document. Ensuite les specs peuvent passer à `page.getByTestId('…')`.
