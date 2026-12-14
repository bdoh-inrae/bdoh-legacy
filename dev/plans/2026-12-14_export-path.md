# Le parcours d'export : la connexion par lien et par code, les deux étapes, le style d'ensemble

État : terminé le 2026-12-14, revu avec Lou sur le site le jour même ("Revu avec Lou", plus bas). Reste à trancher par Lou le changement d'adresse d'un compte (`dev/differences.md`, "Connexion par un lien ou un code"). Le point 1 de "Avant la réouverture" (`ROADMAP.md`). Codé seul la nuit du 13 au 14, à partir de la 0.11.0, puis publié dans la 0.12.0 ; ses choix, revus le 14 avec Lou, partent dans la version suivante.

## Ce qu'attend Lou (12 et 13 décembre, corrigé le 14)

- "Créer un compte et exporter" mène à deux étapes distinctes : la page de création du compte, puis la page de téléchargement (demandé par la responsable de Lou).
- Le compte se valide par le lien du courriel, et l'onglet de départ passe seul à l'étape 2, connecté. Pour un lien ouvert sur un autre appareil, un code dans le même courriel, à taper dans l'onglet de départ : le lien ne doit jamais connecter à distance l'onglet de départ, ce que pourrait déclencher quiconque tape l'adresse d'un autre. La pratique à suivre est celle des fournisseurs reconnus, Okta par exemple : le lien ne vaut que dans le navigateur de départ, et ailleurs on tape le code ([guide d'Okta](https://developer.okta.com/docs/guides/email-magic-links-overview/main/)). Code à usage unique, seul le dernier envoyé valable, 10 minutes au plus, essais limités. La sécurité passe avant la simplicité. Aucun lien pour télécharger sans compte à l'étape 1 : il brouille les deux étapes, et qui ne veut pas de compte a le bouton "Exporter" (Lou, 14 décembre : la phrase qui voulait ce lien avait été ajoutée la nuit du 13, sans venir d'elle).
- "Exporter" mène à la page de téléchargement, comme dans la 0.11.0, avec la création du compte à côté, et l'export rattaché au compte créé.
- Se connecter depuis la fenêtre d'export, par le même mécanisme : aujourd'hui, l'onglet de départ reste sur "lien envoyé".
- À gauche de la page, ce que le bouton a demandé : le compte aux deux étapes de "Créer un compte et exporter", l'export après "Exporter" (Lou, 14 décembre). Elle remplace "les mêmes blocs aux mêmes places" du 13, qui mettait l'export avant le compte à l'étape 1 et contredisait l'ordre du bouton. Les deux parcours peuvent différer : c'est le but.
- Le but : que télécharger soit le plus simple possible, et donner envie de créer un compte sans forcer ni tromper. Toute proposition dans ce sens est bienvenue.
- À essayer avec Lou, sur le site et pas en captures, rien n'étant décidé avant son choix : l'ordre des boutons ("Créer un compte et exporter", "Exporter", "Fermer", comme l'ancien BDOH, qui met l'action d'abord, ou le bouton principal à droite, comme la 0.11.0 ; les conventions se contredisent, et la cohérence compte plus que le choix : [Nielsen](https://www.nngroup.com/articles/ok-cancel-or-cancel-ok/) et le [système de design britannique](https://design-system.service.gov.uk/components/button/) mettent l'action d'abord, l'[exemple de fenêtre de Bootstrap](https://getbootstrap.com/docs/3.4/javascript/#modals) et GNOME l'action à droite) ; la licence sous le champ "Chronique", pour que rien ne sépare le cadre du compte de ses boutons ; la ligne du pied de la fenêtre.

## Ce qui est arrêté

**La connexion par lien et par code**, pour toute connexion du site (page de connexion, inscription, changement d'adresse, fenêtre et page de téléchargement) plutôt que deux mécanismes côte à côte. Le courriel porte un lien et un code à 6 chiffres. La pratique suivie est celle d'Okta ([guide](https://developer.okta.com/docs/guides/email-magic-links-overview/main/)) : le lien ne vaut que dans le navigateur où la connexion a été demandée, et ailleurs on tape le code dans la page de départ. Ce qu'en dit l'OWASP (ASVS 5.0, V6.6) : un code lié à la demande qui l'a fait naître, les essais limités.
- Tout tient dans la session du navigateur de départ, sans table ni migration : le compte, l'empreinte du lien et celle du code (HMAC du secret de l'application), l'heure de fin, les essais, la page où revenir. Une nouvelle demande remplace la précédente : seul le dernier code vaut.
- 10 minutes, un seul usage, 5 essais par code, et des limites d'essais par adresse IP et par compte, en plus des limites d'envoi qui existent (`config/packages/rate_limiter.yaml`).
- La page de départ montre le champ du code et demande au serveur, toutes les 2 à 3 secondes et quand on revient sur l'onglet, si la session est connectée. Elle continue alors d'elle-même. L'onglet du lien dit que la connexion est faite, avec un bouton pour continuer là.
- Ouvert dans un autre navigateur, le lien ne connecte rien et dit de taper le code dans la page de départ. Une messagerie qui ouvre le lien pour l'analyser n'a pas la session : elle ne consomme rien.
- Une adresse sans compte reçoit le même accueil (la page attend un code), pour ne pas dire quelles adresses ont un compte.
- Le lien de la console (`security:users:login-link`), signé, valable 15 minutes dans tout navigateur, reste pour le support et pour les outils de comparaison : c'est le `login_link` de Symfony, que la page de connexion n'envoie plus.

**Le parcours**, dans l'ordre des écrans :

```
fenêtre d'export
 ├─ "Créer un compte et exporter" → 1. création du compte (l'export part déjà) → lien ou code → 2. téléchargement, connecté
 ├─ "Exporter"                    → téléchargement, la création du compte à côté, l'export rattaché au compte créé
 └─ "Se connecter"                → connexion → lien ou code → la chronique, la fenêtre rouverte
```

Sur la page de téléchargement, se connecter rattache aussi l'export au compte, s'il a été demandé depuis ce navigateur (la session le garde) : un lien qui circule ne se rattache pas.

**Le style.** À gauche de la page, ce que le bouton a demandé : le compte aux deux étapes de "Créer un compte et exporter", l'export après "Exporter". Le titre de la page reprend de même la demande : "Exporter la chronique" (ou "les chroniques"), le titre de la fenêtre, ou "Créer un compte et exporter". Le compte est toujours dans le cadre teinté de la couleur de l'observatoire, qui porte l'invitation, le formulaire d'inscription, celui de connexion, l'attente du code et le compte connecté ; l'export dans une carte. Dans la fenêtre, les réglages, puis le cadre du compte.

## Les étapes

1. Le mécanisme : service, authentificateur, routes, page de connexion, courriels. Fait.
2. L'inscription, le changement d'adresse, les deux étapes de l'export, la page de téléchargement. Fait.
3. Le style des trois écrans et des pages du compte, essayé en captures. Fait, puis revu avec Lou (plus bas).
4. Les outils : `compare.py` (`accounts`, `open_data_checks`), `expected.py`, `check.py`. Écrits, puis joués : `accounts` et `state` propres (Suivi).
5. Une relecture du mécanisme par un sous-agent, puis toutes les passes et `make browser-check`. Fait (Suivi).
6. `dev/differences.md`, `dev/decisions.md`, `CHANGELOG.md`, et le rapport à Lou. Fait.
7. La séance avec Lou sur le site. Faite le 14 décembre (plus bas).

## Revu avec Lou, le 14 décembre

Les six choix faits seul la nuit, revus sur le site, un écran après l'autre :
1. Les boutons de la fenêtre, l'action d'abord ("Créer un compte et exporter", "Exporter", "Fermer"), comme les autres fenêtres de BDOH : gardés.
2. La licence sous le champ "Chronique", et "Déjà un compte ? Se connecter" dans le cadre du compte : écartés. La licence revient entre le cadre du compte et les boutons, et "Déjà un compte ? Se connecter" à gauche des boutons, comme dans la 0.11.0, sans trait au-dessus du pied. L'air mesuré dans le navigateur : 24 pixels entre la chronique et le cadre, 16 entre le cadre et la licence, 16 entre la licence et les boutons.
3. Les deux étapes : l'export à gauche et le lien "Télécharger sans créer de compte" écartés (Ce qu'attend Lou, plus haut). Le compte à gauche, l'export à droite, de même largeur, aux deux étapes, sans échange de place entre elles.
4. "Exporté avec votre compte", une fois connecté : gardé.
5. La page de connexion dans le même cadre que l'inscription : gardée.
6. Le code tapé dans la page : gardé.

Et, en chemin :
- La page de téléchargement prend le titre de la fenêtre, et son invitation celui de la fenêtre, "Exporter avec un compte ?" (Lou préfère ce titre à "Créer un compte ?") ; sans compte, la note sous l'export ne redit plus les avantages d'un compte, que l'invitation liste à côté (Lou : le moins possible à lire).
- L'en-tête de toutes les fenêtres du site : un seul trait sous le titre (celui de Bootstrap s'ajoutait au filet des titres, `#main h1`), la croix dans l'angle, "Aide" en toutes lettres à sa gauche, de la même couleur, au lieu d'une icône "?", le titre sur leur ligne, 26 pixels sous le trait comme sous le titre d'une page. Essayés et écartés : la croix dans une case sur la ligne du titre, puis le titre sous une barre blanche qui porte la croix et "Aide".
- Les boutons de la barre d'outils d'une page ("Exporter la chronique") : le texte centré sur son icône, qu'il dépassait de 2 pixels.

Les captures : `../bdoh_reference/browser/reopening/2026-12-14_export-window/` (la fenêtre de la 0.12.0, écartée, et la nouvelle, pour la responsable de Lou) et `2026-12-14_two-steps/parcours/` (les trois chemins, joués sur `bdoh_try` avec les courriels de Mailpit par `2026-12-14_export-path/path.py`).

## Ce qui reste ouvert

- "Changer d'adresse" (`?again=1`) est un lien sans jeton : une page tierce peut annuler une demande en cours, ce qui ne fait que redemander un code (relecture du 14 décembre). Laissé ainsi.
- Changer l'adresse de son compte déconnecte avant que la nouvelle soit confirmée : une faute de frappe ferme le compte, que seul le support rouvre (déjà le cas avant ; relecture du 14 décembre). À proposer à Lou : ne changer l'adresse qu'une fois le code de la nouvelle tapé.
- Une page de départ qui interroge le serveur au moment où le lien connecte peut recevoir un cookie de session vide ; le cookie de 30 jours reconnecte à la requête suivante (relecture du 14 décembre).

## Pour reprendre

Un essai à la main se fait sur `bdoh_try`, jamais sur `bdoh_small` ni pendant une passe. `use-base.sh` ne sait pas y brancher le site, `bdoh_try` n'existant que sur le serveur du nouveau : écrire soi-même `.env.local` (`DATABASE_URL="postgresql://bdoh@db:5432/bdoh_try?serverVersion=18&charset=utf8"` et `MAILER_DSN=smtp://mailpit:1025`, les codes arrivant dans Mailpit), puis `cache:clear`, et vérifier la base lue (`php bin/console dbal:run-sql "SELECT current_database()" --env=prod`) avant de jouer quoi que ce soit ; à la fin, `dev/compare/use-base.sh bdoh_small`, qui réécrit `.env.local`. Les courriels partent sans la file de tâches ; `make worker-start` seulement pour voir un export aller au bout.

Deux pièges : les limites d'envoi (3 liens par quart d'heure pour une adresse) se vident par `docker exec bdoh-app php bin/console cache:pool:clear cache.rate_limiter --env=prod` ; un script qui attend `networkidle` sur une page qui attend un code ne finit jamais, la page interrogeant le serveur toutes les 2,5 secondes (attendre `load`).

## Suivi

- 2026-12-14, midi, **revu avec Lou sur le site**, un écran après l'autre ("Revu avec Lou", plus haut). Un parcours d'essai a été joué par erreur sur `bdoh_small`, le branchement sur `bdoh_try` ayant échoué ("Pour reprendre") : son compte, sa ligne d'historique et sa tâche retirés, les compteurs remis ; de même, les 13 tâches laissées par les essais de Lou sur le site de développement. Les trois chemins rejoués ensuite sur `bdoh_try`, avec les courriels de Mailpit : le code tapé à l'étape 1 mène à l'étape 2, connecté ; le lien ouvert dans un autre onglet fait continuer la page de départ ; la connexion depuis la fenêtre la rouvre. La vérification des deux étapes de `state` (`open_data_checks`) suit la décision de Lou : le compte avant l'export aux deux étapes, aucun lien pour télécharger sans compte. Passes : `pages` 493/0/0/1101/0, `accounts` 58/0/0/16/0, `state` 114/0/0/2/0, `exports` 40/0/0/384/0, tests de l'outil (71), `make browser-check` 98 étapes sans problème ; la fenêtre vue à 390 pixels.
- 2026-12-14, matin, **la 0.12.0**. Toutes les passes sur le code final : `pages` 493/0/0/1101/0, `admin` 114/0/0/565/0, `exports` 40/0/0/384/0, `queue` 11/0/0/0/0, `imports` 65/0/0/56/0, `theia` 19/0/0/19/0, `accounts` et `state` plus bas ; `make browser-check` 98 étapes sans problème. Trouvés en chemin, des défauts de l'outil seulement : la copie exacte d'un barème jouée sur un autre observatoire dans une passe `imports` complète (latent depuis le 8 décembre) ; les parcours de `journeys.py` qui suivaient l'ancien lien (le lien suivi dans le navigateur de la demande, la page qui attend le code, un parcours par le code) ; les deux chemins du parcours qui laissaient connectée la session "sans compte" (ses cookies effacés après chacun) ; l'étape du téléphone, désormais dans un contexte émulé.
- 2026-12-14, nuit, **`accounts` et `state` propres**, en autonomie (Lou : jusqu'à une version prête à installer). Les règles des écarts attendus, sous `CODE` dans `expected.py` : la page de connexion (`LOGIN_CODE`), l'inscription et la page du compte (`SIGNUP_CODE`, `EDIT_CODE`), la page qui attend le code après une inscription (`SIGNUP_WAITING`, au lieu de la page de connexion de l'ancien), le courriel de bienvenue (`MAIL_CODE`). Les lignes du lien seul qui ne paraissent plus sont retirées de `LOGIN_PAGE`, `NEW_ACCOUNT`, `SIGNUP_FORM` et `EDIT_ACCOUNT`, et la règle d'un cas que la passe ne joue plus ("téléphone trop court") est partie. Deux défauts de l'outil, pas de BDOH : la section neuve de `open_data_checks` réutilisait les noms `token` et `other`, qui écrasaient le jeton d'un export et la seconde chronique des seuils (d'où un arrêt du cas, puis deux seuils en 400) ; un arrêt du cas écrit désormais sa trace sur la sortie. Passes : `accounts` 58/0/0/16/0, `state` 114/0/0/2/0, tests de l'outil (71).
- 2026-12-14, **le parcours codé, en autonomie** (Lou : chercher, essayer, choisir, puis présenter). La connexion par un lien ou un code (548e5de), puis les deux étapes de l'export, la page de téléchargement qui attend le code, l'export rattaché à la connexion depuis le navigateur qui l'a demandé, le style d'ensemble. Essayé dans Chromium sur `bdoh_try` : les trois chemins de la fenêtre jusqu'au bout (l'étape 1 qui passe seule à l'étape 2 quand le lien est ouvert dans un autre onglet, le code tapé sur la page de téléchargement, la connexion qui rouvre la fenêtre), le lien ouvert dans un autre navigateur qui ne connecte rien, le code faux, puis juste, le lien servi qui ne sert plus, et l'affichage à 390 pixels. Un défaut trouvé en chemin : la page de téléchargement nommait déjà `pending` l'export en attente, que la demande de connexion écrasait (renommée `loginPending`). Relecture de sécurité par un sous-agent (Sonnet) : aucun moyen de se connecter au compte d'un autre, ni de deviner sans limite, ni d'énumérer les adresses ; trois points corrigés (le code collé avec son espace insécable refusé par le motif du champ, un lien d'export qui circule rattachable au compte de qui l'ouvre, les essais de code bornés par compte : `login_code_account`, 20 par heure), trois laissés ouverts (plus haut). Vérifié : tests de l'outil (71), `lint:twig`, `lint:container`. Aucune passe jouée.
