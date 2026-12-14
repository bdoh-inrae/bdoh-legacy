# Le parcours d'export : la connexion par lien et par code, les deux étapes, le style d'ensemble

État : en cours, ouvert le 2026-12-14. Le point 1 de "Avant la réouverture" (`ROADMAP.md`), qui dit ce qu'attend Lou. Lou laisse Claude le mener seul (14 décembre) : chercher ce qui manque, essayer les dispositions en captures et choisir la plus favorable, puis lui présenter les choix, qu'on reprend ensemble. Le point de départ est la 0.11.0, où le parcours est revenu le 13 décembre au soir.

## Ce qu'attend Lou (12 et 13 décembre, repris de `ROADMAP.md`)

- "Créer un compte et exporter" mène à deux étapes distinctes : la page de création du compte, puis la page de téléchargement (demandé par la responsable de Lou).
- Le compte se valide par le lien du courriel, et l'onglet de départ passe seul à l'étape 2, connecté. Pour un lien ouvert sur un autre appareil, un code dans le même courriel, à taper dans l'onglet de départ : le lien ne doit jamais connecter à distance l'onglet de départ, ce que pourrait déclencher quiconque tape l'adresse d'un autre. La pratique à suivre est celle des fournisseurs reconnus, Okta par exemple : le lien ne vaut que dans le navigateur de départ, et ailleurs on tape le code ([guide d'Okta](https://developer.okta.com/docs/guides/email-magic-links-overview/main/)). Code à usage unique, seul le dernier envoyé valable, 10 minutes au plus, essais limités. La sécurité passe avant la simplicité. Un lien pour télécharger sans attendre le courriel reste sur la page.
- "Exporter" mène à la page de téléchargement, comme dans la 0.11.0, avec la création du compte à côté, et l'export rattaché au compte créé.
- Se connecter depuis la fenêtre d'export, par le même mécanisme : aujourd'hui, l'onglet de départ reste sur "lien envoyé".
- La fenêtre, la page de création du compte et la page de téléchargement, avec et sans compte, se ressemblent : les mêmes blocs aux mêmes places.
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

**Le style.** Les mêmes blocs aux mêmes places : l'export d'abord (les réglages dans la fenêtre, "Votre export" sur les pages, à gauche), le compte ensuite (le cadre teinté de la couleur de l'observatoire, dessous dans la fenêtre, à droite sur les pages). Le même cadre porte l'invitation, le formulaire d'inscription, celui de connexion, l'attente du code et le compte connecté.

## Les étapes

1. Le mécanisme : service, authentificateur, routes, page de connexion, courriels. Fait.
2. L'inscription, le changement d'adresse, les deux étapes de l'export, la page de téléchargement. Fait.
3. Le style des trois écrans et des pages du compte, essayé en captures. Fait, choix à montrer à Lou (plus bas).
4. Les outils : `compare.py` (`accounts`, `open_data_checks`), `expected.py`, `check.py`. Écrits, puis joués : `accounts` et `state` propres (Suivi).
5. Une relecture du mécanisme par un sous-agent, puis toutes les passes et `make browser-check`. Fait (Suivi).
6. `dev/differences.md`, `dev/decisions.md`, `CHANGELOG.md` (faits), et le rapport à Lou.

## Les choix faits seul, à montrer à Lou sur le site

1. Les boutons de la fenêtre : "Créer un compte et exporter", "Exporter", "Fermer", de gauche à droite, alignés à droite. L'action d'abord, comme les autres fenêtres et formulaires de BDOH (la fenêtre de vidage, les conditions, la connexion, l'inscription) et comme le recommandent Nielsen et le système de design britannique : la cohérence compte plus que le choix (Lou). La 0.11.0 mettait l'action à droite par une règle de style (`order`), seule fenêtre du site à le faire.
2. La licence sous le champ "Chronique", et "Déjà un compte ? Se connecter" en dernière ligne du cadre du compte : le cadre touche ses boutons, et le pied de la fenêtre ne porte plus que les boutons.
3. Les deux étapes : le titre "Créer un compte et exporter" et le repère "1 Votre compte, 2 Votre export" sur les deux pages ; l'export à gauche, le compte à droite, comme sur la page de téléchargement ; l'étape 1 dit que l'export se prépare et propose "Télécharger sans créer de compte".
4. Le compte connecté, sur la page de téléchargement : "Exporté avec votre compte. Cet export est rattaché à votre compte : son lien reste valable 7 jours."
5. La page de connexion dans le même cadre que l'inscription, "Annuler" en lien sous le cadre au lieu d'un bouton rouge.
6. Le code tapé dans la page : 6 chiffres écrits "123 456" dans le courriel, un champ assez grand pour les recopier, "Renvoyer un code" et "Changer d'adresse" dessous.

Les captures, et les scripts qui les font : `../bdoh_reference/browser/reopening/2026-12-14_export-path/` (`path.py` joue les trois chemins sur le site de développement).

## Ce qui reste ouvert

- "Changer d'adresse" (`?again=1`) est un lien sans jeton : une page tierce peut annuler une demande en cours, ce qui ne fait que redemander un code (relecture du 14 décembre). Laissé ainsi.
- Changer l'adresse de son compte déconnecte avant que la nouvelle soit confirmée : une faute de frappe ferme le compte, que seul le support rouvre (déjà le cas avant ; relecture du 14 décembre). À proposer à Lou : ne changer l'adresse qu'une fois le code de la nouvelle tapé.
- Une page de départ qui interroge le serveur au moment où le lien connecte peut recevoir un cookie de session vide ; le cookie de 30 jours reconnecte à la requête suivante (relecture du 14 décembre).

## Pour reprendre

Le poste : le site de développement lit `bdoh_small` (`use-base.sh`), sans Mailpit ; `compare.py` et `make browser-check` lancent eux-mêmes ce qu'il leur faut. Un essai à la main se fait sur une copie (`bdoh_try`, avec `MAILER_DSN=smtp://mailpit:1025` dans `.env.local` et `make worker-start`), jamais pendant une passe ; `path.py` (captures, plus haut) rejoue les trois chemins.

Deux pièges des essais à la main : les limites d'envoi (3 liens par quart d'heure pour une adresse) se vident par `docker exec bdoh-app php bin/console cache:pool:clear cache.rate_limiter --env=prod` ; un script qui attend `networkidle` sur une page qui attend un code ne finit jamais, la page interrogeant le serveur toutes les 2,5 secondes (attendre `load`).

La 0.12.0 est publiée (Suivi). Reste la séance avec Lou sur le site, pour les choix ci-dessus et le changement d'adresse à trancher (`dev/differences.md`), puis une version corrective si ses choix changent quelque chose.

Pour `admin`, les images de la production sortent de `public/uploads/` le temps de la passe (`dev/plans/2026-11-16_reopening.md`, "Méthode") : 135 fichiers, dont 75 dans `images/` et `documents/`, à remettre à leur chemin ; la liste se tire des deux archives (`tar tzf`, chemins sous `web/uploads/`).

## Suivi

- 2026-12-14, matin, **la 0.12.0**. Toutes les passes sur le code final : `pages` 493/0/0/1101/0, `admin` 114/0/0/565/0, `exports` 40/0/0/384/0, `queue` 11/0/0/0/0, `imports` 65/0/0/56/0, `theia` 19/0/0/19/0, `accounts` et `state` plus bas ; `make browser-check` 98 étapes sans problème. Trouvés en chemin, des défauts de l'outil seulement : la copie exacte d'un barème jouée sur un autre observatoire dans une passe `imports` complète (latent depuis le 8 décembre) ; les parcours de `journeys.py` qui suivaient l'ancien lien (le lien suivi dans le navigateur de la demande, la page qui attend le code, un parcours par le code) ; les deux chemins du parcours qui laissaient connectée la session "sans compte" (ses cookies effacés après chacun) ; l'étape du téléphone, désormais dans un contexte émulé.
- 2026-12-14, nuit, **`accounts` et `state` propres**, en autonomie (Lou : jusqu'à une version prête à installer). Les règles des écarts attendus, sous `CODE` dans `expected.py` : la page de connexion (`LOGIN_CODE`), l'inscription et la page du compte (`SIGNUP_CODE`, `EDIT_CODE`), la page qui attend le code après une inscription (`SIGNUP_WAITING`, au lieu de la page de connexion de l'ancien), le courriel de bienvenue (`MAIL_CODE`). Les lignes du lien seul qui ne paraissent plus sont retirées de `LOGIN_PAGE`, `NEW_ACCOUNT`, `SIGNUP_FORM` et `EDIT_ACCOUNT`, et la règle d'un cas que la passe ne joue plus ("téléphone trop court") est partie. Deux défauts de l'outil, pas de BDOH : la section neuve de `open_data_checks` réutilisait les noms `token` et `other`, qui écrasaient le jeton d'un export et la seconde chronique des seuils (d'où un arrêt du cas, puis deux seuils en 400) ; un arrêt du cas écrit désormais sa trace sur la sortie. Passes : `accounts` 58/0/0/16/0, `state` 114/0/0/2/0, tests de l'outil (71).
- 2026-12-14, **le parcours codé, en autonomie** (Lou : chercher, essayer, choisir, puis présenter). La connexion par un lien ou un code (548e5de), puis les deux étapes de l'export, la page de téléchargement qui attend le code, l'export rattaché à la connexion depuis le navigateur qui l'a demandé, le style d'ensemble. Essayé dans Chromium sur `bdoh_try` : les trois chemins de la fenêtre jusqu'au bout (l'étape 1 qui passe seule à l'étape 2 quand le lien est ouvert dans un autre onglet, le code tapé sur la page de téléchargement, la connexion qui rouvre la fenêtre), le lien ouvert dans un autre navigateur qui ne connecte rien, le code faux, puis juste, le lien servi qui ne sert plus, et l'affichage à 390 pixels. Un défaut trouvé en chemin : la page de téléchargement nommait déjà `pending` l'export en attente, que la demande de connexion écrasait (renommée `loginPending`). Relecture de sécurité par un sous-agent (Sonnet) : aucun moyen de se connecter au compte d'un autre, ni de deviner sans limite, ni d'énumérer les adresses ; trois points corrigés (le code collé avec son espace insécable refusé par le motif du champ, un lien d'export qui circule rattachable au compte de qui l'ouvre, les essais de code bornés par compte : `login_code_account`, 20 par heure), trois laissés ouverts (plus haut). Vérifié : tests de l'outil (71), `lint:twig`, `lint:container`. Aucune passe jouée.
