# Les bibliothèques JavaScript servies, à jour

État : à faire. Ouvert le 18 décembre 2026, à la demande de Lou, quand les alertes Dependabot du dépôt ont été activées. `ROADMAP.md`, "Le code", 15, y renvoie.

Ce fichier dit ce qui est servi aux navigateurs, ce que disent les alertes, ce qui en touche vraiment BDOH, et comment mettre ces bibliothèques à jour sans changer de version majeure. Le passage à jQuery 3 et à un Encore récent reste un autre chantier ("Plus tard", "Chaîne de compilation du JavaScript à jour"). La fin de ce fichier dit ce qu'il demandera.

## Les alertes, le 18 décembre

93 alertes Dependabot ouvertes, toutes sur `package-lock.json`. Aucune sur Composer, que `composer audit` suit dans les contrôles de GitHub.

- **65 visent les outils de compilation** (webpack 3, babel 6, et ce qu'ils tirent : `elliptic`, `node-forge`, `browserify-sign`, `loader-utils`, `minimist`...). Ils ne tournent qu'à la compilation, sur notre propre code, et aucun n'est servi : leurs noms n'apparaissent dans aucun fichier de `public/assets` (le seul "form-data" trouvé est le texte `multipart/form-data` de jQuery). Ils partiront avec un Encore récent.
- **28 visent les bibliothèques servies aux navigateurs**, figées par `package-lock.json` aux versions de l'ancien BDOH (`dev/decisions.md`, "JavaScript compilé comme l'ancien").

Pour les revoir : `gh api 'repos/bdoh-inrae/bdoh-legacy/dependabot/alerts?state=open&per_page=100' --paginate --jq '.[] | select(.dependency.scope=="runtime") | [.dependency.package.name, .security_advisory.severity, .security_vulnerability.first_patched_version.identifier, .security_advisory.cve_id] | @tsv'`.

## Ce qui est servi, et comment

- **La compilation.** Encore 0.15 et webpack 3 (`webpack.config.js`), sous le Node d'Ubuntu avec `NODE_OPTIONS=--openssl-legacy-provider`. `make assets` lance `npm ci` puis Encore dans le conteneur `bdoh-app`. Sur la VM, `vm-build` fait de même, à chaque `vm-update`. `npm ci` exige que `package.json` et `package-lock.json` s'accordent.
- **L'entrée partagée `vendor`** : jQuery, lodash et moment, fournis à tout le code sous `$`, `jQuery`, `_` et `moment` (`autoProvideVariables`).
- **Bootstrap 3** : son JavaScript par `require('bootstrap')` (`BdohBundle/Resources/assets/entries/bdoh/index.js`), son LESS par `@import "~bootstrap/less/bootstrap"` (`entries/bdoh/style.less`). Les thèmes des observatoires se compilent aussi, à la volée, depuis `node_modules/bootstrap`, par `CssManager` et less.php (`wikimedia/less.php`), dans `public/css/themes/`.
- **jQuery UI** : seulement la fabrique de widgets (`require('jquery-ui/ui/widget')`, dans `chronique/export-modal.js` et `lib/date-time/rx-widget.js`). Le sélecteur de dates, `.position()` et les cases à cocher de jQuery UI, que visent ses avis, ne sont pas compilés.
- **DataTables** et son style Bootstrap 3 (`datatables.net`, `datatables.net-bs`), par `BdohBundle/Resources/assets/lib/datatables/` (`index.js`, `theme.js`, `column-filters.js`, `row-grouping.js`). Les langues par `dt.defaults.language`, dans `BdohInternationalisationBundle/Resources/assets/locales/en.js` et `fr.js`. `drmonty-datatables-plugins` n'est plus appelé que dans des lignes en commentaire.
- **Select2** et `select2-bootstrap-theme`, par `BdohBundle/Resources/assets/lib/select2.js`.
- **minicolors**, dans la page des couleurs d'un observatoire (`BdohAdminBundle/Resources/assets/entries/colors/index.js`).
- **lodash** : `_.merge` dans les deux fichiers de langue, aucun `_.template`, `_.unset`, `_.omit` ni `_.pullAt` dans `src/`.
- **moment**, partout où une date s'affiche.
- Sans alerte, mais anciens : jqPlot (pris à un commit de GitHub), jquery-form 3.46 (import de fichiers de formes), toastr 2.1.2, rx 4 et rx-jquery, rasterizehtml, excanvas, babel-polyfill. Trumbowyg et Leaflet sont copiés à part, hors de la compilation.
- Hors de ce plan : le JavaScript de Sonata Admin, servi depuis son paquet Composer (`public/bundles/sonataadmin`), qui suit les mises à jour de Composer.

## Bibliothèque par bibliothèque

La portée écrite dans `package.json` admet déjà chaque version visée : seul `package-lock.json` les retient.

- **Bootstrap 3.3.7, vers 3.4.1.** Sept avis de XSS (moyens), dans les attributs `data-*` des greffons (`data-target`, `data-parent`, `data-template`...) et dans les bulles et fenêtres en HTML. La 3.4.1 en corrige six, et ajoute un filtre des bulles en HTML (`sanitize`, balises admises par `whiteList`). Le septième (CVE-2024-6485, `data-loading-text` du greffon des boutons) n'a pas de correctif en version 3. BDOH remplit cet attribut d'un texte traduit (`templates/macros.html.twig`, lignes 93, 109 et 135), jamais d'une saisie.
- **jQuery UI 1.12.1, vers 1.13.3** (ou la dernière 1.13). Quatre avis de XSS (moyens), tous dans des modules que BDOH ne compile pas. À mettre à jour pour fermer les alertes, sans risque attendu : seule la fabrique de widgets est employée.
- **DataTables 1.10.16, vers la dernière 1.13** (au moins 1.11.3), avec `datatables.net-bs` à la même version. Un avis élevé (pollution de prototype, CVE-2020-28458, corrigé en 1.10.22) et un moyen (XSS, CVE-2021-23445, corrigé en 1.11.3 : un tableau passé à la fonction d'échappement n'était pas échappé).
- **lodash 4.17.4, vers la dernière 4.18.** Neuf avis, dont un critique (pollution de prototype par `_.defaultsDeep`, `_.merge`...). BDOH n'appelle `_.merge` que sur ses propres textes de langue.
- **moment 2.18.1, vers la dernière 2.30.** Trois avis élevés : deux dénis de service par expression régulière, sur des chaînes de date très longues, et un parcours de chemin dans `moment.locale`, qui ne joue que sous Node.
- **Select2 4.0.3, vers 4.0.13.** Un avis moyen (XSS, CVE-2016-10744, corrigé en 4.0.6).
- **minicolors 2.2.6, vers 2.3.6.** Un avis moyen (XSS, CVE-2021-32850).
- **jQuery 2.2.4 : reste.** Quatre avis moyens de XSS, corrigés en 3.0, 3.4 et 3.5 : du HTML non sûr passé à `.html()`, `$()`, `.append()`, ou `$.extend(true, ...)` sur un objet reçu. Passer à jQuery 3 est le chantier d'après.

Aucune de ces failles n'a de chemin connu dans BDOH. Ce qu'il passe à jQuery, à jQuery UI, à DataTables, à Select2 et aux bulles de Bootstrap a été relu les 15, 19 et 23 novembre, et les textes de la base qu'il insérait en HTML sont échappés depuis (`dev/local/security.md`, hors de Git). La mise à jour ferme les alertes et ajoute une défense, elle ne bouche pas une faille ouverte.

## Le plan

Hors d'une passe de comparaison : `make assets` change `public/assets`, que sert le site de développement. Une branche courte, fusionnée dans `main` à la fin.

1. **Les versions.** Vérifier les dernières de chaque branche (`npm view bootstrap@3 version`, `npm view jquery-ui@1.13 version`, `npm view datatables.net@1 version`, `npm view lodash@4 version`, `npm view moment@2 version`, `npm view select2@4.0 version`, `npm view @claviska/jquery-minicolors@2 version`). Les installer d'un coup, avec l'image et les droits de `make assets` (variable `NPM` du `Makefile`) :
   ```
   docker run --rm --user $(id -u):$(id -g) -e HOME=/tmp -v $PWD:/var/www/bdoh bdoh-app npm install --no-audit --no-fund bootstrap@3.4.1 jquery-ui@1.13.3 datatables.net@1.13.X datatables.net-bs@1.13.X lodash@4.18.X moment@2.30.X select2@4.0.13 @claviska/jquery-minicolors@2.3.6
   ```
   Relire le diff de `package.json` et de `package-lock.json` : seules ces bibliothèques, et ce qu'elles tirent, doivent changer. Puis `make assets`, qui repart de `npm ci` et prouve que le verrou tient.
2. **La compilation.** `make assets` doit finir sans erreur. Lister les fichiers de `public/assets` qui changent (`git status`), et regarder que les tailles restent du même ordre.
3. **Les thèmes.** `rm public/css/themes/*.css`, puis ouvrir l'accueil de quelques observatoires : `CssManager` recompile leur thème avec le Bootstrap 3.4.1, par less.php. Une erreur de compilation s'écrit dans `var/log/prod-*.log`. Comparer à l'œil avec la production : boutons, formulaires, onglets, barre de navigation.
4. **Les bulles en HTML.** Le filtre de Bootstrap 3.4.1 retire des bulles (`.tooltip({html:true})`) toute balise ou tout attribut hors de sa liste. Celles du visualiseur (`BdohConsultBundle/Resources/assets/lib/viewer/widgets/y-axis/index.js`) affichent des textes traduits avec un saut de ligne (`<br>`, admis). Chercher dans les traductions qu'elles emploient toute autre balise, et vérifier à l'écran que leur contenu est intact.
5. **Les essais dans le navigateur.** `cache:clear`, puis `make browser-check`, dont le bilan est dans le `rapport.txt` de ses captures. Puis, à la main, une page par bibliothèque :
   - la recherche d'un observatoire (`/{observatoire}/nos-donnees`) : DataTables, ses filtres par colonne, Select2
   - la page d'une chronique : taux de remplissage et barèmes (DataTables), la fenêtre d'export (jQuery UI)
   - le visualiseur : bulles de Bootstrap, dates (moment)
   - l'historique (`/historique`) : DataTables, Select2
   - la liste des comptes et les tâches : DataTables
   - les transformations dans l'administration : DataTables
   - les couleurs d'un observatoire dans l'administration : minicolors
   - l'import d'un fichier de formes : jquery-form, inchangé, mais à voir avec le reste
6. **La comparaison.** La passe `pages`. Le JavaScript n'y change rien en principe, mais les adresses des fichiers compilés et `/translations/messages.js` y passent.
7. **Les alertes qui restent.** Une fois poussé, Dependabot ferme seul les alertes corrigées. Écarter les autres, une par une, avec leur raison :
   ```
   gh api -X PATCH repos/bdoh-inrae/bdoh-legacy/dependabot/alerts/NUMERO -f state=dismissed -f dismissed_reason=tolerable_risk -f dismissed_comment="..."
   ```
   - jQuery 2.2.4 (4 alertes) : "jQuery 3 est prévu (ROADMAP, Chaîne de compilation). Ce que BDOH passe à jQuery a été relu."
   - Bootstrap, CVE-2024-6485 : raison `not_used`, "data-loading-text n'est rempli que d'un texte traduit".
   - Les 65 des outils de compilation : "Outil de compilation, jamais servi aux navigateurs. Partira avec un Encore récent (ROADMAP)."
8. **La version.** `CHANGELOG.md` (Sécurité), `dev/differences.md` si une page change d'aspect, puis une version. Sur la VM, `vm-update` recompile le JavaScript et les thèmes.

## Après : jQuery 3 et un Encore récent

Ce que demandera le chantier suivant, relevé ici pour ne pas le refaire :

- jQuery 3.7, avec jQuery Migrate le temps de trouver ce qui casse (il le signale dans la console).
- Les bibliothèques qui en dépendent : Bootstrap 3.4.1 accepte jQuery 3, jQuery UI 1.13 aussi. jquery-form passe en 4.x. jqPlot, pris à un commit de GitHub, est à éprouver. rx-jquery aussi.
- Un Encore récent (webpack 5) remplacerait webpack 3 et babel 6, et fermerait les 65 alertes des outils, sans `--openssl-legacy-provider`. Tous les fichiers compilés changent : `make browser-check` et la passe `pages` suffisent à le vérifier, la comparaison avec l'ancien n'y voyant que le HTML.
