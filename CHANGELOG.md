# Journal des modifications

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Numéros de version : [SemVer](https://semver.org/lang/fr/).

## Non publié

## 1.0.2 - 2026-12-18

Une version de sécurité : Symfony et Guzzle à jour, les pages d'erreur d'Apache hors de PHP, une VM qui redémarre d'elle-même après ses correctifs de la nuit, les journaux de l'ouverture gardés un mois, et l'activité du site vue depuis la VM.

### Sécurité

- Symfony 7.4.27, contre 50 avis des 10 et 16 décembre sur 16 de ses paquets, qui font échouer les contrôles de GitHub (`composer audit`). Ceux qui touchent ce dont BDOH se sert : un fichier envoyé fabriqué qui désigne un fichier du serveur, les sessions à la connexion et à la déconnexion, les liens de connexion et le cookie de 30 jours, l'envoi des courriels, le contrôle d'accès par chemin. Guzzle 7.19.1, contre un avis du 17 décembre qui ne touche pas BDOH.
- Les erreurs qu'Apache produit lui-même (400, 500) sont servies par sa page intégrée, jamais par PHP (`make vm-apache`). Une page d'erreur servie par PHP ouvre une faille critique du module PHP d'Apache (CVE-2026-151113, 17 décembre). BDOH n'en posait pas, et ces lignes le garantissent, quoi qu'ajoute la configuration de la machine.
- La VM redémarre d'elle-même, juste après les correctifs de sécurité de la nuit, quand l'un d'eux le demande (un noyau, `libc6`). Une mise à jour de BDOH ne se lance donc pas entre 6 h et 7 h.
- Les journaux du serveur web des premières semaines du site ouvert, du 15 au 31 décembre 2026, sont gardés jusqu'au 15 janvier 2027, pour sa sécurité pendant les congés de fin d'année, et les mentions légales le disent. Les autres restent à quatorze jours. Un script lancé par la rotation des journaux d'Apache les copie, puis s'efface le 15 janvier (`config/deploy/bdoh-keep-logs`, installé une fois à la main).

### Ajouté

- `make vm-activity` : l'activité du site sur quinze jours, dans le terminal de la VM, lue dans les journaux d'Apache. Visiteurs, pages, observatoires, exports, erreurs et robots arrêtés par Anubis, sans cookie ni adresse IP affichée.
- `SECURITY.md` : comment signaler une faille en privé, par le formulaire de GitHub, ou en demandant un contact au support.
- `make vm-status` dit la place libre sur `/var`, la dernière sauvegarde de la nuit et si elle a échoué, et si Ubuntu demande un redémarrage, pour quels paquets.

### Modifié

- `make vm-update` vérifie d'abord qu'il reste assez de place pour sa sauvegarde et pour le contrôle qui suit, et s'arrête sans rien changer s'il en manque (le 15 décembre, une mise à jour avait rempli le disque). Il ne garde que les trois dernières sauvegardes d'avant mise à jour.
- `make vm-update` dit qu'il laisse la file arrêtée quand elle l'était à son début, au lieu d'écrire "reprise de la file".

## 1.0.1 - 2026-12-15

Des textes revus après l'ouverture.

### Modifié

- Sur l'accueil d'un observatoire, "Data papers et autres DOI de l'observatoire" au lieu de "Articles de données et autres DOI de l'observatoire".
- Les chroniques réservées : le site dit ce qu'elles sont, pas pourquoi. Les conditions d'utilisation disent seulement qu'elles sont réservées aux membres de leur observatoire, pour son travail interne, et que leurs métadonnées restent visibles, sans parler d'accords avec des partenaires. La page d'une chronique réservée ne dit plus "BDOH n'en assure pas la diffusion : pour l'obtenir, adressez-vous aux partenaires qui la portent.".
- Les conditions d'utilisation, relues pendant les essais : "Les chroniques sont de deux sortes" au lieu de "Ses chroniques", et une citation "que propose BDOH (titre, observatoire et adresse de la page)" au lieu de "que compose BDOH".
- La présentation de BDOH sur le portail, en anglais, reprend telle quelle la version proposée pendant les essais ("stakeholders for environment protection", "More functionalities are available through specific accounts."), que la 0.13.0 avait retouchée.

## 1.0.0 - 2026-12-15

L'ouverture au public : BDOH ouvert à tous, sans le mot de passe des essais.

### Modifié

- BDOH est ouvert à tous : le site ne demande plus le mot de passe des essais (`config/deploy/apache-site.conf`), et les courriels partent à leurs destinataires.
- `make vm-worker` démarre la file sans adresse de renvoi, et `make vm-mail` n'en demande plus : la production n'en a plus depuis l'ouverture. `make vm-apache` ne crée plus le mot de passe d'accès, et `make vm-status` attend un accueil en 200.

### Ajouté

- `make vm-open`, une fois, à l'ouverture au public : il vide `MAILER_DIVERT_TO` et `MAILER_ALLOWED_RECIPIENTS`, relance la file, vide le compteur des consultations, qui a compté les essais, et retire le fichier du mot de passe (`dev/deploy/README.md`, "À l'ouverture au public").

## 0.13.0 - 2026-12-15

La version de la réouverture : "Mes téléchargements", le changement d'adresse confirmé, l'icône de BDOH, les textes revus pendant les essais, le titre des onglets et le nom des stations au survol de la carte.

### Ajouté

- "Mes téléchargements", au menu sous le nom du compte : les exports du compte, de tous les observatoires, avec ce qu'ils contiennent, leur état, et "Télécharger" tant que leur lien vaut. "Relancer" refait un export sur les données du jour, et son lien arrive par e-mail. Un export fait sans compte puis rattaché au compte y paraît aussi.
- L'icône de BDOH, "BD" sur "OH" à l'encre du titre sur un carré blanc, à la place de celle d'Irstea, avec l'icône des téléphones et l'image des aperçus de partage.
- Sur les cartes des stations, survoler un point montre le nom de ses stations, et leur observatoire sur le portail. Le clic ouvre toujours la bulle, avec le lien vers chaque station.

### Modifié

- Le titre d'un onglet commence par la page, puis l'observatoire, et finit par BDOH : "Chronique « LAVAL / Q » - Draix - BDOH" au lieu de "BDOH - Draix - Chronique « LAVAL / Q »", et "BDOH Admin" au bout dans l'administration. Un onglet ne montre que le début du titre. Le portail s'appelle "BDOH".
- Changer l'adresse de son compte ne déconnecte plus : la nouvelle adresse reçoit un lien et un code, et ne remplace l'ancienne qu'une fois confirmée, depuis la page du compte qui attend le code. Une faute de frappe ne ferme plus le compte.
- La présentation de BDOH sur le portail, en français et en anglais, reprend le texte proposé par une gestionnaire pendant les essais : des observatoires nés de dispositifs de recherche français, et des données d'une manière générale ouvertes. La licence de la fenêtre d'export est plus courte.
- Les conditions d'utilisation disent que les observatoires mettent leurs chroniques à disposition, et la mention de source proposée devient "observatoire [nom], BDOH, données téléchargées le [date]".
- Sur l'accueil d'un observatoire, "Articles de données et autres DOI de l'observatoire" au lieu de "Autres DOI de l'observatoire".
- Le lien de la demande d'accès, dans la barre d'un compte, devient "Accès aux chroniques réservées", comme le titre de sa page, qui dit ce que devient la demande : ses gestionnaires examinent chaque demande.
- Dans les exports CSV, `latitude_wgs84` et `longitude_wgs84` au lieu de `latitude` et `longitude` dans `meta_station.csv`, et `is_gap` au lieu de `gap` dans `meta_quality.csv`.
- "Créer un compte et exporter" suit l'ordre de son bouton : le compte à gauche et l'export à droite, à la création du compte comme au téléchargement. La création du compte n'a plus de lien pour télécharger sans compte, qui brouillait les deux étapes : qui n'en veut pas a le bouton "Exporter".
- La page de téléchargement prend le titre de la fenêtre, "Exporter la chronique" (ou "Exporter les chroniques"), au lieu de "Export de chroniques", et son invitation celui de la fenêtre, "Exporter avec un compte ?". Sans compte, la note sous l'export ne redit plus les avantages d'un compte, que l'invitation liste à côté.
- Dans la fenêtre d'export, la licence revient entre le cadre du compte et les boutons, et "Déjà un compte ? Se connecter" à gauche des boutons, comme dans la 0.11.0, avec plus d'air autour du cadre.
- L'en-tête des fenêtres : un seul trait sous le titre, au lieu de deux, la croix dans l'angle, et le titre sur sa ligne, avec plus d'espace sous le trait. Dans la fenêtre d'export, "Aide" en toutes lettres à côté de la croix, de la même couleur, au lieu d'une icône "?".

### Corrigé

- Dans les menus déroulants (le compte, l'administration, la gestion des données), le texte d'un lien à icône garde sa marge à droite. Il touchait le bord du menu.
- Dans la barre du compte, une barre verticale a le même espace de chaque côté : le lien à sa gauche, comme "Accès aux chroniques réservées", en était trop près.
- Dans les boutons de la barre d'outils d'une page ("Exporter la chronique", la modification, le vidage), le texte est centré sur son icône. Il passait 2 pixels au-dessus.

## 0.12.0 - 2026-12-14

Le parcours d'export en deux étapes, la connexion par un lien ou un code, et les corrections relevées pendant les essais.

### Ajouté

- Un observatoire peut être masqué à qui n'en est pas membre, le temps d'une décision : il quitte les listes du portail, sa carte et l'aide, et ses pages demandent de se connecter, puis sont refusées à un compte sans rôle sur lui. Un réglage de la machine, sans changement de la base (`HIDDEN_OBSERVATORIES`, `sudo make vm-hidden OBS=…`). OTHU l'est, le temps de sa décision.
- Chaque page dit ce qu'elle est aux moteurs de recherche et aux aperçus d'un lien partagé : une description (BDOH sur le portail, la présentation d'un observatoire sur son accueil, l'observatoire, la commune et les paramètres d'une station, le libellé, l'unité et les années de mesures d'une chronique, la description d'un jeu de données), les balises Open Graph, et la couleur de l'observatoire pour la barre des navigateurs de téléphone.
- Sous le nom d'un observatoire, son formulaire dit que le modifier change l'adresse de toutes ses pages, et demande de prévenir le support avant.
- Les gestionnaires choisissent l'ordre des partenaires sur l'accueil de leur observatoire : un rang par partenaire, qu'on donne directement dans la liste Administration, Partenaires (colonne "Ordre sur l'accueil"). Les partenaires sans rang viennent ensuite, par ordre alphabétique, au lieu d'un ordre qui changeait à chaque modification.
- Sur la page de téléchargement, se connecter rattache l'export au compte, comme le créer, s'il a été demandé depuis ce navigateur.
- L'ancienne adresse d'un observatoire renommé renvoie vers la nouvelle : `/DRAIX/` mène à `/DRAIX-BLEONE/`, l'adresse de Draix depuis son renommage pendant les essais. Une ligne de la configuration d'Apache, à installer par `make vm-apache`.

### Corrigé

- Un gestionnaire peut supprimer un partenaire de son observatoire, s'il ne produit aucune chronique et ne porte aucune personne Theia. Seul un administrateur le pouvait.
- Une unité au libellé anglais déjà pris, et de même un nom d'observatoire, de jeu de qualités, un code ou un nom d'échantillonnage, une commune : le formulaire dit que la valeur est déjà utilisée, au lieu de "Une erreur est intervenue".
- Deux stations au même point de la carte : la bulle du point les liste toutes, au lieu d'une seule.
- Le calendrier d'un champ de date vide s'ouvre sur aujourd'hui, entre les dates de la chronique, et le jour choisi remplit le champ. Il n'écrivait rien.
- La connexion et l'inscription ramènent à la page où l'on était, au lieu de l'accueil du compte : chaque lien "Se connecter" et "Créer un compte" la porte, et le lien du courriel la garde, même ouvert dans un autre navigateur. Depuis la fenêtre d'export, la connexion ramène à la chronique, la fenêtre rouverte.
- Une ligne de la recherche ou de la liste d'une station s'ouvre dans un nouvel onglet par Ctrl+clic ou par le clic molette, et le clic droit y ouvre le menu d'un lien ("Ouvrir dans un nouvel onglet"). Ctrl+clic ouvrait une fenêtre à part, le clic molette rien.
- Sur un téléphone, les pages s'affichent à la largeur de l'écran, et l'en-tête se replie sous son bouton de menu, comme prévu depuis la 0.9.1. Sans la balise qui le demande, le téléphone les rendait sur 980 pixels, réduites. Un tableau plus large que l'écran défile dans son cadre.

### Modifié

- La connexion se fait par un lien ou un code, envoyés ensemble par e-mail et valables 10 minutes. Le lien ne connecte que le navigateur où la connexion a été demandée, et la page restée ouverte continue alors d'elle-même. Sur un autre appareil, on tape le code dans cette page. Il en va de même pour l'inscription et le changement d'adresse.
- "Créer un compte et exporter" (au lieu de "Exporter et créer un compte") mène à deux étapes : la création du compte, pendant que l'export se prépare, puis la page de téléchargement, une fois l'adresse confirmée. Un lien permet de télécharger sans compte dès la première.
- La fenêtre d'export, la création du compte et la page de téléchargement montrent les mêmes blocs aux mêmes places : l'export d'abord, le compte ensuite, dans un même cadre. Dans la fenêtre, la licence passe sous la chronique, "Se connecter" dans le cadre du compte, et les boutons suivent l'ordre des autres fenêtres, l'action d'abord. La page de connexion prend le même cadre.
- À l'import d'un barème, la copie exacte d'un barème de l'observatoire (même nom, mêmes unités, mêmes valeurs) est refusée, avec la date de son import. Un nom déjà pris par un barème aux autres valeurs ou aux autres unités se signale à l'étape de validation, et l'import reste possible, pour réimporter une version corrigée sous son nom. Les barèmes déjà en base ne changent pas.
- Dans la liste des chroniques d'une station ou d'un jeu de données, "Réservée aux membres de l'observatoire" passe à gauche du cadenas, un peu plus grand et d'un gris plus foncé, plus lisible.

### Sécurité

- Guzzle 7.18.0, contre cinq avis du 7 décembre, qui font échouer les contrôles de GitHub (`composer audit`) depuis le 10. BDOH s'en sert pour deux appels sortants, vers des adresses qu'il connaît : les citations des DOI (doi.org) et l'envoi des fiches à Theia.

## 0.11.0 - 2026-12-03

L'invitation à créer un compte, dans une fenêtre d'export et une page d'attente remises en forme.

### Ajouté

- Sans compte, la fenêtre d'export invite à en créer un : un compte aide les gestionnaires à connaître l'intérêt porté à leurs données, et apporte quatre avantages (le lien de l'export par e-mail, les favoris exportés d'un coup, le lien gardé 7 jours, des exports dix fois plus gros). Deux boutons : "Exporter" et "Exporter et créer un compte".
- Sur la page d'attente d'un export sans compte, le formulaire d'inscription, ouvert d'emblée après "Exporter et créer un compte", sinon derrière un bouton "Créer un compte". Le compte créé, l'export le rejoint : son lien vaut 7 jours, part par e-mail, et l'historique de l'observatoire le compte au nom du nouveau compte.
- "Qui télécharge" dans les statistiques des gestionnaires : les organismes et les catégories des comptes qui ont téléchargé, par année, sans nom de personne.

### Modifié

- Le lien d'un export sans compte vaut une heure après la fin de l'export, au lieu de 7 jours, qui restent ceux d'un compte.
- La fenêtre d'export, plus large et moins haute : le format et le type sur une ligne, les chroniques en étiquettes, l'aide en icône "?". Ses boutons restent à l'écran d'un portable.
- La page d'attente dit ce qui est exporté, où en est l'export en trois étapes, la taille de l'archive et le temps qui reste au lien. Elle se met à jour sans se recharger, ce qui garde la saisie du formulaire, et ramène à la chronique par "Retour à la chronique" et par son fil d'Ariane.
- La page d'inscription reprend le même formulaire, les libellés au-dessus des champs.
- L'information sur les données personnelles (inscription, courriel de bienvenue) et les mentions légales disent que l'organisme et la catégorie d'un compte servent aux statistiques des gestionnaires, et combien de temps vaut le lien d'un export.

## 0.10.5 - 2026-12-03

La recherche d'un grand observatoire s'affiche de nouveau en quelques secondes.

### Corrigé

- La recherche d'un grand observatoire mettait de longues secondes à s'afficher : 13,5 s pour les 1 223 chroniques de l'OSR sur le poste de développement, contre 3 s dans l'ancien BDOH. Le script qui rend les lignes cliquables relisait la mise en page de toute la page à chaque ligne. Il lit désormais toutes les lignes avant d'en marquer aucune : 3,7 s, et les mêmes lignes cliquables.

## 0.10.4 - 2026-12-03

Le graphique d'une chronique ne se fige plus quand on change de période pendant un chargement.

### Corrigé

- Le graphique d'une chronique pouvait rester vide, ou ne plus suivre la période, avec l'erreur "this._disposables is null", quand on choisissait une période (dans la bande, par une présélection ou avec les dates) pendant que la précédente se chargeait encore, par exemple juste après l'ouverture de la page. La réponse en retard est désormais ignorée, et le graphique montre la dernière période demandée. Le défaut venait de l'ancien BDOH, où il fallait cliquer deux fois de suite sur "Visualiser". La bande et l'affichage dès l'ouverture le rendaient bien plus fréquent.

## 0.10.3 - 2026-11-30

Les barèmes techniques une seule fois dans la page des transformations, et la page qui dit pour quelles unités un barème est proposé.

### Corrigé

- La fusion d'OTHU avait repris ses trois barèmes techniques (Identité, Lacune, Manuel), communs à toute l'instance, sous de nouveaux identifiants : la page des transformations les proposait deux fois. Une migration retire les copies, et ce qui les citait passe aux originaux, sans changer aucun calcul (les fonctions de calcul reconnaissent ces barèmes à leur nom). Le script de la fusion les rapproche désormais par leur nom, et les contrôles d'intégrité comptent les barèmes techniques en double.

### Modifié

- La page des transformations ne propose, pour une chronique mère, que les barèmes à ses unités, comme l'ancien BDOH, mais sans le dire : un barème qu'on venait d'importer pouvait ne pas paraître dans la liste. La fin de l'import dit désormais pour quelles unités la liste le proposera, et une bulle « (?) » à côté de « Jeu de barèmes » donne la règle.

## 0.10.2 - 2026-11-26

Les boutons de la bande du graphique, de nouveau cliquables à la semaine, et la bulle de l'allègement qui dit le bon seuil.

### Corrigé

- Sur le graphique d'une chronique, à la semaine et en deçà, les dates de l'axe, qui portent alors l'heure et s'écrivent plus longues à la verticale, débordaient sous le graphique : elles couvraient la ligne de la bande, et ses boutons de période ne se cliquaient plus. La place sous la grille suit désormais la longueur des dates, dans la même hauteur de graphique : la bande ne bouge pas. La grille s'arrête aussi à la même verticale que la bande, à droite, comme le zoom à la molette le supposait.
- La bulle de l'allègement du graphique disait encore "au-delà de 50 000 mesures valides" : elle dit le seuil réglé (`GRAPH_MAX_POINTS`, 5 000 par défaut), et le suivra s'il change.

## 0.10.1 - 2026-11-26

Le graphique allégé au-delà de 5 000 valeurs, et le site qui dit sa règle aux humains comme aux robots.

### Modifié

- Le graphique d'une chronique s'allège au-delà de 5 000 valeurs au lieu de 50 000 (`GRAPH_MAX_POINTS`) : à l'œil, le même dessin, pics et qualités compris, dix fois plus léger, et dix fois plus long à aspirer. Il se dit allégé plus souvent ; les valeurs exactes reviennent en zoomant.
- Les conditions d'utilisation des données disent, sous « L'accès par des programmes », que le site est fait pour des personnes et les moteurs de recherche, que les robots qui collectent en masse n'y sont pas admis sans que cela change la licence, et où écrire pour un accès en masse. Les mentions légales citent le cookie du contrôle anti-robots et la limite des données des graphiques.
- Anubis n'écrit plus dans le journal du système que ses avertissements : les adresses IP restent dans le seul journal d'accès d'Apache (`make vm-anubis` à relancer).

## 0.10.0 - 2026-11-26

Les robots d'IA écartés, les humains et les moteurs de recherche admis.

### Ajouté

- Anubis devant BDOH sur la VM (`make vm-anubis`, avant `make vm-apache`) : les robots d'IA connus et les navigateurs sans écran refusés, les moteurs de recherche admis, vérifiés par leurs adresses, et tout autre visiteur mis au défi, quelques secondes de calcul dans le navigateur à la première visite. Un script (curl, Python) n'atteint plus les pages.
- Une limite par adresse IP sur les données des graphiques, qui rendaient sans compte jusqu'à 50 000 valeurs par requête : 600 requêtes par heure (`GRAPH_DATA_PER_HOUR`), puis 429.

### Modifié

- `robots.txt` admet Google, Bing, Qwant, DuckDuckGo et Apple, hors des données, des exports et des pages de compte, et refuse tout autre robot, l'entraînement des IA de Google et d'Apple compris. Il donne l'adresse du support pour un accès en masse.

## 0.9.8 - 2026-11-26

Symfony corrigé, le port 80 renvoyé vers https, et les courriels retenus pendant les essais marqués.

### Ajouté

- Le port 80 renvoie tout vers le site en https, chemin compris (`make vm-apache`) : le nom tapé seul, un lien en http ou une adresse IP y mènent, au lieu de la page par défaut d'Ubuntu.
- Pendant les essais, un courriel dont un destinataire n'est pas dans la liste (`MAILER_ALLOWED_RECIPIENTS`) le dit en tête de son objet, en majuscules : "[ESSAIS : NON ENVOYÉ À …]". L'adresse de détournement reçoit toujours tout, mais distingue ainsi un courriel retenu d'un courriel bien arrivé.

### Sécurité

- Symfony 7.4.24, contre quinze avis du 25 novembre sur neuf de ses paquets, qui font échouer les contrôles de GitHub (`composer audit`) depuis le 26. Neuf touchent ce dont BDOH se sert : l'envoi des courriels (`require_tls` contournable, réponses injectées par un intermédiaire), les redirections et la génération d'adresses vers un autre hôte, les jetons du cookie de connexion, le contrôle d'accès, le sérialiseur.

## 0.9.7 - 2026-11-26

Le certificat du site peut se demander sous le service Apache d'Ubuntu 26.04.

### Corrigé

- `make vm-certificate` arrêtait Apache : le service d'Ubuntu 26.04 rend `/etc` en lecture seule, où `mod_md` rangeait ses comptes et ses certificats. Ils vont dans `/var/lib/apache2/md`, et `make vm-apache` est à relancer avant l'étape.
- Si Apache s'arrête en chargeant `mod_md`, l'étape retire le module et le relance, au certificat auto-signé, au lieu de laisser le site hors ligne. Elle ne commence pas si Apache ne tourne pas.

## 0.9.6 - 2026-11-25

La page des favoris parle de sélection.

### Modifié

- La page "Mes favoris" parle de sélection, comme son bouton "Exporter la sélection", au lieu des "cochés" : "Ajouter l'étiquette à la sélection", "Retirer l'étiquette de la sélection", "Retirer la sélection des favoris", et une aide et une introduction réécrites en phrases simples. Même chose en anglais.

## 0.9.5 - 2026-11-25

Les sites aussi ont leur chevron, et le survol tient jusqu'au chevron.

### Ajouté

- Sur l'accueil d'un observatoire, chaque pastille de site sous la carte, si le site a des chroniques, a à sa fin un chevron qui mène à la recherche de ses données, comme son nom dans la liste des sites.

### Corrigé

- Survoler le chevron d'une pastille garde allumées ses stations sur la carte : elles s'éteignaient dès qu'on quittait le nom.

## 0.9.4 - 2026-11-25

Le chevron des pastilles de l'accueil, rapproché du nombre.

### Modifié

- Sur l'accueil de BDOH, le chevron de chaque pastille d'observatoire est à un pixel du nombre, et non plus à trois (Lou).

## 0.9.3 - 2026-11-25

Twig corrigé, et un chemin vers chaque observatoire depuis la carte de l'accueil.

### Ajouté

- Sur l'accueil de BDOH, chaque pastille d'observatoire sous la carte a, à sa fin, un chevron qui mène à la page de l'observatoire. La pastille elle-même cadre toujours la carte sur ses stations.

### Sécurité

- Twig passe à 3.31.1, qui corrige neuf avis publiés les 23 et 24 novembre. Un seul peut toucher BDOH : une variable nommée comme l'alias d'un import de macros pouvait échapper à l'échappement automatique. Les huit autres visent le bac à sable de Twig, que BDOH n'emploie pas.

## 0.9.2 - 2026-11-25

Le certificat du site, que la VM demande et renouvelle elle-même.

### Ajouté

- `make vm-certificate` demande à Let's Encrypt le certificat du nom public, par le module `mod_md` d'Apache, qui le renouvelle ensuite seul. Le nom se valide par le port 443, le 80 restant fermé depuis Internet. Les navigateurs n'avertissent plus d'un risque de sécurité. Sans certificat au bout de trois minutes, le site revient de lui-même au certificat auto-signé.

### Modifié

- Le site Apache porte le nom de `DEFAULT_URI` : `make vm-apache` est à relancer après la mise à jour.

## 0.9.1 - 2026-11-23

La version du pré-essai : le contenu de la base relu, les logos des partenaires ajoutés et ceux d'INRAE uniformisés, l'en-tête replié sur un téléphone.

### Modifié

- Sur un téléphone, les deux barres de l'en-tête se replient sous un bouton de menu, à droite de "BDOH", et s'ouvrent sur toute la largeur, une entrée par ligne.
- La boîte "Métriques" dit ce que comptent ses chiffres dans une bulle, derrière un "?" de son titre, qui s'ouvre au survol, au doigt et au clavier, au lieu d'une ligne de texte.
- Le formulaire d'un compte dans l'administration ne demande plus ni téléphone ni adresse, comme l'inscription.
- Les observatoires dont le logo était celui d'INRAE (Arc-Isère, Haute-Loire, Ardières-Morcille) ont tous le même : sa version nette, sans la Marianne.
- 31 partenaires d'observatoire qui n'avaient pas de logo en reçoivent un, pris sur le site de chaque organisme, dans l'onglet "Partenaires" de l'accueil. Les fichiers ne sont pas dans le dépôt : l'installation les prend dans une archive à part, avec la source de chacun.

### Corrigé

- Le contenu de la base relu : les descriptions d'observatoire et de site perdent ce que Word y avait laissé (code invisible, paragraphes vides) sans changer de texte ; les référentiels communs (paramètres, familles, unités, qualités, catégories de compte) corrigés en français et en anglais, et les unités sans libellé anglais en reçoivent un ; quelques titres anglais et noms de partenaires ; les DOI écrits avec leur résolveur ramenés à l'identifiant, et le DOI principal de trois observatoires renseigné. Chaque changement est inscrit dans la base (`content_review_log`), pour la trace et le retour arrière.
- Dans le formulaire d'une chronique, la liste des producteurs suit l'ordre de leur création, au lieu d'un ordre qui changeait quand un partenaire était modifié.

## 0.9.0 - 2026-11-23

Les statistiques d'usage de chaque chronique et de chaque observatoire, une page claire pour qui arrive sur une chronique réservée, deux README et le code du paramètre dans chaque export, une inscription sans téléphone ni adresse.

### Ajouté

- Les statistiques d'usage, la contrepartie de l'ouverture des données. La page de chaque chronique a une boîte "Métriques" : combien de fois elle a été consultée et téléchargée, chaque chiffre depuis sa date de départ. Un compteur des consultations suit les règles de COUNTER (un visiteur une fois par heure, sans les robots), sans garder de donnée personnelle ni poser de cookie. Une page "Statistiques", pour qui voit l'historique, donne la vie de l'observatoire par année et par chronique, en tableaux téléchargeables en CSV ; pour qui gère tous les observatoires, celle de tout BDOH.

### Modifié

- La page d'une chronique réservée dit, à qui n'y a pas droit, ce qu'est la chronique : réservée aux membres de l'observatoire pour son travail interne, diffusée par les partenaires qui la portent, avec son producteur, sa station et le lien des gestionnaires. Un membre y est invité à se connecter, puis à demander l'accès.
- Dans la liste des chroniques d'une station ou d'un jeu de données, une chronique réservée le dit en clair, à côté du cadenas.
- Le lien "Demander un accès aux données" devient "Accès des membres de l'observatoire". Au menu du compte comme dans le courriel de bienvenue, il ne paraît plus que dans un observatoire qui a des chroniques réservées.
- Sans compte, la fenêtre d'export dit en deux lignes ce qu'un compte apporte, et la licence en deux phrases, pour que le bouton "Exporter" reste à l'écran d'un portable. Le README d'un export ne parle plus d'usage commercial.
- L'inscription et la page du compte ne demandent plus ni téléphone ni adresse. Le texte sur les données personnelles dit à quoi servent les informations d'un compte, et les mentions légales que le nom des gestionnaires se voit sur l'accueil de leur observatoire, leur adresse une fois connecté.
- L'archive d'un export porte deux README, en français et en anglais, quelle que soit la langue de l'export, et chacun donne la date de dernière mise à jour de chaque chronique, que la Licence Ouverte demande de mentionner.
- Le format CSV : une colonne `parameter`, le code du paramètre, dans les fichiers de valeurs, pour prendre tous les débits ou toutes les températures de la table longue ; dans `meta_series.csv`, `parameter` porte désormais le code (le nom passe dans `parameter_name`), et `updated` la date de dernière mise à jour. La description CSVW est en français et en anglais.
- Les seuils de volume d'un export se règlent dans l'environnement de la machine, sans nouvelle version. Le second seuil des valeurs calculées passe de 1 million à 1 200 000 : un export que l'ancien BDOH acceptait n'est jamais refusé, au plus il demande un compte.

### Corrigé

- Des textes saisis dans l'administration (nom d'une station, nom d'une chronique) sont échappés là où une bulle, une page ou la fenêtre qui choisit les chroniques du visualiseur les affiche en HTML.
- L'adresse d'une chronique inconnue, ou sous une station inconnue, répond "page introuvable" (404) au lieu d'une erreur interne.

## 0.8.0 - 2026-11-19

Les chroniques réservées dites pour ce qu'elles sont, un export réglé sur son volume plutôt que sur sa période, l'unité dans chaque fichier CSV, une invitation à créer un compte, les photographies sous Licence Ouverte, et les textes relus en français et en anglais.

### Modifié

- Les chroniques en accès restreint sont dites réservées aux membres de leur observatoire, pour son travail interne : la page des conditions, l'accueil de BDOH, l'inscription, le courriel de bienvenue, l'aide, la fenêtre d'export des favoris et la bulle du cadenas ne proposent plus au public d'en demander l'accès, et renvoient aux partenaires qui en portent la diffusion. La demande d'accès reste, pour les membres, et sa page le dit.
- Un export à pas de temps fixe n'est plus limité à 2 ans par minute de pas : toute la période se demande d'un coup. À la place, le serveur compte le volume de chaque demande en valeurs écrites, toutes chroniques réunies : au-delà d'un premier seuil, un compte est demandé ; au-delà d'un second, la demande est refusée, et le message donne le volume, la limite et quoi faire. Les seuils : 5 et 50 millions de valeurs lues (à l'identique, interpolées), 100 000 et 1 million de valeurs calculées (moyenne, cumul) ; le second est provisoire, à régler sur la machine de production.
- Sur l'accueil d'un observatoire, son logo est à gauche du bloc de citation, et non plus à côté de son nom. Sur l'accueil de BDOH, les fiches des observatoires n'ont plus de logo : le nom, le début de la présentation et le nombre de stations.
- Les fichiers de données d'un export CSV portent l'unité de chaque valeur, dans une colonne `unit`, entre `value` et `quality` : un fichier se lit sans les métadonnées, et le format long garde l'unité de chaque ligne.
- L'historique affiche « Sans compte » pour un export fait sans compte, au lieu de « Utilisateur supprimé depuis ».
- La page de suivi d'un export sans compte dit de garder son adresse, qui seule mène à l'export, jusqu'à 7 jours après sa fin.
- Sans compte, la fenêtre d'export et la page de suivi disent ce qu'un compte apporte : le lien de l'export par courriel, les favoris et leurs étiquettes.
- Les photographies des observatoires sont sous Licence Ouverte 2.0, comme les données : la page des conditions et les mentions légales le disent, et le formulaire d'un observatoire rappelle, sous les champs des photos, de ne déposer que ses propres photos, ou avec l'accord de leur auteur.
- Les textes relus, en français et en anglais (pages publiques, compte et courriels, administration, imports, historique, exports) : fautes, accords et accents, anglais fautif, incomplet ou resté en français, libellés anglais manquants. Les libellés familiers restent.

### Corrigé

- Un export en moyenne ou en cumul demandé sans pas de temps répond « requête invalide » au lieu d'une erreur interne.
- Les descriptions d'un observatoire et d'un site, mises en forme dans l'éditeur, ne doublent plus l'espace entre deux paragraphes, et un texte collé de Word n'y a plus ses lignes coupées.
- Les pages d'erreur ont leur version anglaise.
- Un message d'erreur sur l'unité de sortie d'un barème montrait, en anglais, `%uniteSortieBareme` au lieu de l'unité ; deux messages anglais du sélecteur de dates demandaient l'inverse de ce qu'il fallait ; la date maximale d'une chronique se disait « minimum » en anglais.
- Dans l'administration, en anglais, les liens des aides des thèmes et des catégories INSPIRE étaient cassés (un attribut mal fermé) ; les aides de l'import de données géographiques avaient des balises orphelines.

## 0.7.1 - 2026-11-16

Ce qui vaut pour tout BDOH, au pied de chaque page : l'aide, les mentions légales et la déclaration d'accessibilité ; sur l'accueil d'un observatoire, ses gestionnaires et un bloc de citation, comme dans Dataverse ; une fenêtre d'export ouverte sur toute la période, en CSV.

### Ajouté

- Une page d'aide, `/help`, où mène le « ? » de toutes les pages, portail compris : la notice d'utilisation, le contact du support pour le site, et, pour les données d'un observatoire, l'onglet de ses gestionnaires.
- Un bloc de citation en haut de l'accueil d'un observatoire et de la page d'un jeu de données, comme Dataverse : la citation officielle de son DOI, tirée de doi.org et gardée un mois, sinon celle que compose BDOH ; pour un jeu sans DOI propre, ce dont il fait partie ; sous l'observatoire, ses autres DOI. Il remplace la liste des DOI de la présentation, et le README d'un export reprend la citation de l'observatoire.
- Une page des mentions légales, `/legal` : éditeur, publication, hébergement, ce que deviennent les données personnelles, crédits, et la déclaration d'accessibilité ; BDOH, qui n'a pas encore été audité, y est déclaré non conforme.

### Modifié

- Les deux barres alignent chaque élément au milieu de leur hauteur ; la langue s'écrit « FR EN », sans drapeau ni menu, et l'aide est une icône « ? ».
- Le pied de page porte une ligne de liens, la même partout (aide et contact, conditions d'utilisation, mentions légales, accessibilité, code source), puis le bloc Marianne et INRAE. Les mentions légales, en petit sous chaque page, passent sur leur page ; les logos des partenaires d'un observatoire, à l'onglet « Partenaires » de son accueil, chacun à côté de son nom.
- L'accueil d'un observatoire montre son logo à gauche de son nom, et ses photos dans un cadre de taille fixe, chacune entière, avec deux flèches discrètes s'il y en a deux : le texte ne bouge plus d'une photo à l'autre.
- L'accueil d'un observatoire a un troisième onglet, « Gestionnaires » : leurs noms pour tous, leur adresse pour qui est connecté. L'ancienne page de contact d'un observatoire y renvoie ; la notice et le support sont sur la page d'aide. Les onglets restent sur la ligne du nom, à droite, comme avant, et l'adresse dit l'onglet ouvert.
- Le titre d'une station, d'une chronique ou d'un jeu de données : le nom seul, sans guillemets ni italique, puis ce qu'est la page, en petit ; sur l'accueil d'un observatoire, « Observatoire » remplace « Bienvenue ». Le même espace entre chaque titre et son filet, et un titre sur son filet pour les pages d'aide, des conditions et des mentions légales.
- Sur l'accueil de BDOH, une pastille par observatoire sous la carte allume ses stations au survol ; un clic les garde allumées et cadre la carte sur elles, un second ramène la vue de départ. Les boutons des sites d'un observatoire font de même. Les points se cachent pendant un zoom, au lieu de grossir avec la carte.
- « Mes favoris » n'est plus que dans la barre, plus dans le menu du compte.
- La fenêtre d'export s'ouvre sur toute la période de la chronique et le format CSV.
- Le nom de l'archive d'un export sépare ses champs par « _ », écrit ses dates sans tirets et donne la station et la chronique à part, sans point ni « + » : `BDOH-export_obs-DRAIX_sta-LAVAL_chr-Q_type-identical_format-csv_period-20200101-20241231_on-20261116.zip`.
- Les conditions d'utilisation tiennent en une page pour tout BDOH, `/terms_of_use`, liée au pied de chaque page ; l'adresse des conditions de chaque observatoire y renvoie, et les fiches envoyées à Theia la citent.
- Le site d'un observatoire et ceux de ses partenaires s'ouvrent dans un nouvel onglet.
- Installation sur la VM : `NOM=prod` n'est plus à donner aux cibles, puisqu'il n'y a plus qu'une instance. La mise à jour vers cette version le demande encore, une dernière fois, au script de la 0.7.0.

### Corrigé

- Installation sur la VM : la construction vide le cache de l'application avant ses commandes, qui démarraient avec le conteneur compilé de la version d'avant (« Too few arguments » à la mise à jour vers la 0.7.0).

## 0.7.0 - 2026-11-15

Des exports plus FAIR : un format CSV, avec ses métadonnées et leur description CSVW, un README à la place du rapport, et un nom d'archive qui dit ce qu'elle contient ; les barres rangées, l'observatoire en haut, le compte en dessous. La version des essais des gestionnaires.

### Ajouté

- Un format d'export CSV, à côté de BDOH et de Hydro2 QTVAR : un fichier par chronique, aux mêmes colonnes pour toutes (on les met bout à bout pour le format long), UTF-8, virgule, point décimal, dates ISO 8601 avec le fuseau, `NA` pour une valeur absente ; avec lui, les chroniques, leurs stations (position en WGS 84) et les codes de qualité en CSV, et leur description CSVW, la norme du W3C.

### Modifié

- L'archive d'un export porte un `README.txt` à la place du `Report.txt` : ce que disait le rapport, plus la licence, comment citer, la liste des fichiers et la description de leurs colonnes, et de quoi lire les fichiers en R et en Python, dates comprises.
- L'archive d'un export ne s'appelle plus `export.zip` : son nom dit l'observatoire, la chronique (ou leur nombre), le rééchantillonnage, le format, la période et le jour de l'export.
- La barre du haut porte ce qui tient à l'observatoire, dont « Recherche », à sa place de l'ancien ; celle du dessous, ce qui tient au compte : « Mes favoris » à gauche, puis l'administration et la gestion des données, puis le nom, qui ouvre le menu du compte. La barre d'un gestionnaire tient sur une ligne.
- « Recherche avancée » s'appelle « Recherche ».

### Corrigé

- Installation sur la VM : la dernière étape de la fusion d'OTHU, la liste des chroniques de la production changées, ne dépend plus de la langue du système ; elle s'arrêtait sur une erreur de tri.

## 0.6.0 - 2026-11-13

La fusion d'OTHU dans la production, prête pour la VM ; des conditions d'utilisation communes à tous les observatoires, autour de la Licence Ouverte 2.0 ; l'information sur les données personnelles ; la mise à jour de la VM qui gardait l'apparence de la version d'avant.

### Ajouté

- La fusion d'OTHU dans la production : un script écrit à la main, en une seule transaction, qui rapproche ses listes communes de celles de la production, recopie ses données sous de nouveaux identifiants et vérifie l'empreinte de chaque chronique avant de valider ; son retour arrière ; les cibles de la VM `vm-merge-othu` et `vm-unmerge-othu`, et `make merge-othu` pour l'éprouver sur les copies anonymisées. Le mode `merge` de la comparaison juge ce que la fusion change aux pages et aux exports d'OTHU.
- Sur la page d'inscription et dans le courriel de bienvenue, ce que deviennent les informations d'un compte, et les droits de chacun (RGPD).

### Modifié

- Le lien « Conditions d'utilisation » d'un observatoire mène à une page, la même pour tous : la Licence Ouverte 2.0 pour les chroniques ouvertes, comment citer, les conditions générales pour les chroniques en accès restreint. ORACLE ne sert plus ses propres conditions, une copie de celles de 2014, et la contrainte d'accès des jeux de données dit la licence (migration).
- La fenêtre d'export mène au texte de la Licence Ouverte 2.0 et dit qu'elle permet l'usage commercial ; les conditions générales renvoient au bon article pour la citation, et au code civil d'aujourd'hui pour la force majeure.
- Le téléphone et l'adresse d'un compte deviennent facultatifs.
- L'accueil du portail dit INRAE et non plus Irstea ; « Terms of use » sans faute ; le libellé de la contrainte d'accès en français.
- Installation sur la VM : une seule instance, OTHU y devenant un observatoire ; le code se lit par tous dans le dossier de l'instance, `.env` et `var/` restant fermés ; chaque étape longue s'annonce à l'heure ; la sauvegarde d'avant une mise à jour ou la fusion va dans `/var/backups/bdoh-kept/`, que la sauvegarde de la nuit ne vide pas.

### Corrigé

- Les exports instantanés d'OTHU, toujours vides dans l'ancien (sa table des qualités d'une valeur interpolée l'était), donnent leurs valeurs une fois OTHU fondu dans la production.
- Installation sur la VM : une mise à jour (`make vm-update`) poursuit, après le passage au tag, avec le script de la version qu'elle installe. Elle gardait celui de la version d'avant : le passage de la 0.3.2 à la 0.5.0 a ainsi laissé les thèmes des observatoires compilés par la 0.3.2, et le site sans sa nouvelle apparence.
- Le lien d'un DOI enregistré avec son résolveur (`https://doi.org/…`) ne le double plus.

## 0.5.0 - 2026-11-13

Les favoris d'un compte et leurs étiquettes, la connexion depuis le portail, et la fin de l'interface modernisée : fil d'Ariane et barres rangées, ligne d'état du graphique, graphique sans limite de 5 ans, un seul symbole de chargement.

### Modifié

- Le graphique d'une chronique n'a plus de limite de 5 ans, et son bouton « Exporter » n'est plus bloqué au-delà : on affiche toute une chronique. Au-delà de 5 ans, les cumuls s'additionnent par mois (« mm/mois »), et une période de plus de 50 000 mesures s'allège en une seule lecture, avec le même dessin, pics compris.
- Dans les listes de chroniques et de stations, toute la ligne mène à sa fiche, et le survol le montre.
- En haut à gauche, « BDOH » remplace le logo de l'observatoire et mène au portail ; le site de l'observatoire s'ouvre d'une icône à côté du titre de son accueil.
- La barre du haut porte le choix d'un observatoire, celui qu'on consulte, l'aide et la langue ; celle du dessous, « Recherche avancée » (l'ancien « Consultation des données ») et le compte.
- Le fil d'Ariane commence par « BDOH », puis l'observatoire, au lieu de « Accueil », et toute page en a un, le portail compris : le contenu commence toujours au même endroit.
- Les titres du portail et de l'accueil d'un observatoire perdent leurs guillemets.
- Le pied de page s'allège : un filet, les logos sur une ligne, puis les mentions légales en petit.
- Autour du graphique d'une chronique, une ligne d'état, d'une seule taille et d'une seule couleur, réunit le type de données, les points de contrôle, le pas des cumuls, l'allègement et la légende ; les aides au maniement tiennent en une ligne sous la bande. L'astuce de saisie des dates passe dans la bulle des champs.
- Les courbes et les barres des graphiques prennent une palette adoucie, de la même famille de couleurs.
- Un seul symbole de chargement, un petit trait qui s'enroule, et seulement quand le chargement dure plus de 0,8 s : à la place du voile sombre et de la barre de progression du graphique, du « Rafraîchissement en cours » qui le vidait, et des sabliers de la recherche avancée et du visualiseur. Un graphique qui se met à jour pâlit légèrement jusqu'au nouveau tracé. Dans les imports, les boutons d'envoi gardent leur libellé au lieu de devenir « Chargement… », le symbole à côté, et les fenêtres d'attente le montrent au lieu d'une image animée.
- Le visualiseur de plusieurs chroniques s'allège : un panneau vide est un cadre clair au lieu d'un bloc gris, l'axe des dates perd son fond jaune, et le pas des cumuls et l'allègement d'une série s'indiquent par un « i » discret après son nom.
- L'axe des dates des graphiques n'écrit plus deux dates l'une sur l'autre à ses bords, et espace ses dates de 2, 5 ou 10 ans sur une longue période.
- Après une mise à jour, le navigateur recharge les feuilles de style, les scripts et les images qui ont changé : leur adresse porte la date du fichier.

### Ajouté

- À côté de chaque champ de date, un bouton ouvre le calendrier du navigateur ; la saisie au clavier reste.
- La bande sous le graphique se cale d'un bouton sur une semaine, un, trois ou six mois, un ou cinq ans, ou toute la chronique.
- Sur l'accueil de BDOH, on se connecte et on crée un compte sans choisir d'observatoire ; connecté, on l'est partout. Un compte créé ainsi ne prévient aucun gestionnaire.
- Les favoris d'un compte : une étoile sur la page d'une chronique et dans les listes la met en favori ; « Mes favoris », dans le menu du compte, les range par observatoire, leur pose des étiquettes, dont un clic coche le groupe, et exporte les cochés d'un coup, un export par observatoire, avec les rééchantillonnages que toutes permettent. Une migration ajoute leur table.
- La comparaison avec l'ancien BDOH passe aussi sur la base d'OTHU, dans tous ses modes : un cas que la base ne permet pas de jouer y est nommé, et les écarts admis prennent les identifiants de la base comparée.

### Retiré

- La création d'un compte ne prévient plus les gestionnaires de l'observatoire par courriel ; une demande d'accès les prévient toujours. Le courriel de bienvenue au compte, qui porte le premier lien de connexion, reste.

### Corrigé

- Sur la page des droits d'un compte, ses demandes d'accès s'affichent dans l'ordre où elles ont été faites : elles sortaient dans un ordre que changeait une mise à jour.

## 0.4.1 - 2026-11-11

Des retouches de l'interface, après le regard de Lou.

### Modifié

- L'accueil d'un observatoire revient à trois colonnes, sites, paramètres et jeux de données, tassées en haut, la recherche avancée gardée au-dessus.
- La carte des stations zoome par niveaux entiers : entre deux, son fond était flou.

### Corrigé

- Les paragraphes vides d'une description d'observatoire ne creusent plus de grands blancs.

## 0.4.0 - 2026-11-11

Une interface modernisée, sans changer les pages ni leurs adresses : les accueils organisés autour de la carte, un habillage sur la charte d'INRAE, et un graphique qu'on parcourt directement.

### Modifié

- L'accueil du portail montre la carte de toutes les stations en tête, la présentation, puis une fiche par observatoire ; survoler une fiche allume ses stations sur la carte. La liste dont le survol remplaçait tout le panneau disparaît.
- L'accueil d'un observatoire montre la carte de ses stations en bandeau, avec un bouton par site qui allume les siennes, puis la présentation, qui coule autour des photos, puis la recherche avancée en tête des listes : sites et jeux de données d'un côté, paramètres deux fois plus larges, sur deux colonnes, de l'autre, les longues descriptions repliées. Sans station placée, plus de carte vide.
- La carte des stations a un fond plus doux, le plan de l'IGN atténué, avec le réseau hydrographique à l'échelle d'un observatoire ; elle se zoome en pinçant ou avec Ctrl et la molette, la molette seule faisant défiler la page.
- L'habillage suit la charte d'INRAE : titres en Raleway, texte en Inter, plus grand ; toutes les couleurs d'un observatoire tirées de sa couleur principale et rendues lisibles au besoin, liens compris ; barres et blocs à plat ; icônes d'un seul trait ; logo d'INRAE plus grand. Les observatoires restés sur l'ancienne couleur par défaut, et le portail, prennent le bleu pétrole d'INRAE.
- Le graphique d'une chronique s'affiche dès l'ouverture, sur sa dernière année, sur fond blanc, ses courbes dans des couleurs plus douces de la même famille que celles des qualités. Les lacunes et les mesures invalides s'y dessinent en bandes pâles sur toute la hauteur, au lieu d'un trait rouge.

### Ajouté

- Sous le graphique d'une chronique, une bande de toute la chronique, dont on glisse ou élargit la fenêtre pour choisir la période affichée ; Ctrl et la molette zooment sur le graphique.

## 0.3.5 - 2026-11-10

La carte des stations, pour que les gestionnaires l'essaient.

### Ajouté

- Une carte des stations, sur l'accueil du portail et sur celui de chaque observatoire, sur le plan de l'IGN : un point par station qui a une position, avec un lien vers sa page, et le nombre de stations sans position.

## 0.3.4 - 2026-11-10

Deux bogues de l'ancien BDOH corrigés, que les testeurs verront : les lacunes du graphique, et les logos de partenaires de même nom. Et des cas de plus dans la comparaison, pour l'administration.

### Corrigé

- Les lacunes du graphique d'une chronique et du visualiseur se dessinent à la hauteur voulue à chaque affichage : après un changement de période ou de chronique, elles pouvaient se dessiner à une autre hauteur, ou en pente (bogue de l'ancien BDOH).
- Deux partenaires de même nom dans deux observatoires ont chacun leur fichier de logo : ils partageaient le même, si bien que l'un remplaçait ou effaçait le logo de l'autre (bogue de l'ancien BDOH).
- L'image de mesure de couverture (`dev/coverage/`) installe PCOV pour PHP 8.5 : elle ne se construisait plus depuis la 0.3.3.

### Ajouté

- Un essai du navigateur de plus : les lacunes du graphique à la hauteur que demande le serveur, d'une période à l'autre.
- Les courriels d'une instance de la VM se règlent par une cible du Makefile (`make vm-mail`) : l'adresse de renvoi des essais, puis le relais, dont l'identifiant et le mot de passe se lisent au clavier.
- Des cas de plus dans la comparaison, pour l'administration : fichiers joints remplacés et retirés, thème d'un observatoire recompilé après un changement de couleurs, fiche d'une chronique qui a déjà des limites, bassin et cours d'eau supprimés ; et les shapefiles importés en gardant l'existant.

## 0.3.3 - 2026-11-10

Le développement sur les mêmes versions que la VM, et les commandes d'installation corrigées en installant la production. Le code de l'application est celui de la 0.3.1.

### Modifié

- L'application du développement tourne sur les paquets d'Ubuntu 26.04 (PHP 8.5, Node 22), ceux de la VM : tous les modes de la comparaison et les 62 étapes du navigateur y donnent les mêmes résultats que sous PHP 8.4.
- Installation sur la VM : le compte du mot de passe d'accès des essais s'appelle `test` ; `make vm-db` dit « aucune » quand l'empreinte des mesures n'a pas changé, et si les logos ont été déballés.

### Corrigé

- `make vm-mail-test` envoyait depuis `from@example.org`, l'expéditeur par défaut de Symfony, que le relais refuserait : il envoie depuis `bdoh@inrae.fr`, comme BDOH.

## 0.3.2 - 2026-11-10

L'installation sur la VM, par le Makefile, sur Ubuntu 26.04. Le code de l'application est celui de la 0.3.1.

### Ajouté

- L'installation et la mise à jour sur la VM par des cibles du Makefile, lancées dans un clone du dépôt (`make vm-…`, `dev/deploy/README.md`) : paquets d'Ubuntu 26.04, une instance par dossier, site, file de tâches et sauvegarde quotidienne. Une mise à jour passe à une version précise, arrête la file, sauvegarde la base avant ses migrations et la contrôle avant et après.

### Modifié

- La base du développement tourne sur les paquets d'Ubuntu 26.04 (PostgreSQL 18, PostGIS 3.6), ceux de la VM : les trois bases s'y restaurent identiques au bit près à celles de PostgreSQL 11.
- Le service de la file de tâches vise une instance (`config/deploy/bdoh-job-worker@.service`), et suit PostgreSQL 18.

## 0.3.1 - 2026-11-09

La 0.3.0, plus une régression corrigée, trouvée en élargissant les cas de la comparaison.

### Corrigé

- Vider une période d'une chronique discontinue la vide de nouveau, au lieu d'une erreur interne (régression de la 0.1.0).

### Ajouté

- Des cas de plus dans la comparaison, tirés de la mesure de couverture et de l'usage réel : droits sur un observatoire et ses sites, plages et chevauchements d'import, fichiers refusés, points de contrôle, transformations, pas d'export employés en production, visualiseur de chaque échantillonnage ; et 300 exports tirés au hasard, sans écart.

## 0.3.0 - 2026-11-06

Les données ouvertes, sur le portage éprouvé : une chronique visible se télécharge sans compte, sous Licence Ouverte, et la comparaison avec l'ancien BDOH n'admet plus que les écarts inscrits à son registre, avec lequel elle voit les 47 fautes remises dans le code. C'est l'état que verront les testeurs. Pas encore en service.

### Modifié

- Les données ouvertes s'ouvrent : une chronique visible se télécharge sans compte, sous Licence Ouverte Etalab, et ses points de contrôle se voient avec elle. Une chronique cachée reste fermée, sur demande de droit, comme avant.
- Un export se récupère par un lien, valable 7 jours, sur une page de suivi sans compte, par courriel avec un compte ; il n'y a plus de pièce jointe.
- Sans compte, un export porte sur 5 millions de mesures au plus, une adresse IP en demande 20 par heure au plus, et aucun n'est accepté quand 30 attendent déjà ; au-delà, il faut un compte. Les archives occupent 20 Go au plus (`EXPORTS_MAX_BYTES`) : les plus anciennes partent d'abord.
- Le zip d'un export porte la licence de ses chroniques : la Licence Ouverte 2.0, en français et en anglais, pour une chronique visible ; les conditions d'utilisation pour une chronique cachée, actualisées : INRAE, portée limitée à ces chroniques, RGPD.
- L'adresse de contact devient `bdoh.support@listes.inrae.fr`.

### Corrigé

- Après une suppression dans l'administration, on revient à la liste, et plus à une page « Pas trouvé » (régression de la 0.1.0).

### Ajouté

- Des parcours de bout en bout dans un vrai navigateur, comme les ferait quelqu'un, rejoués par `make browser-check` : inscription, lien reçu par courriel, demande d'accès, droit sur une chronique cachée, export jusqu'au fichier, import, suppression.
- Le registre des écarts admis avec l'ancien BDOH, sous une forme que la comparaison lit : tout autre écart fait échouer un mode (`dev/compare/expected.py`). Les 47 fautes remises dans le code sont toutes vues avec lui ; un nombre qui change de valeur, même au dernier chiffre, n'est jamais admis.
- Pendant les essais sur le vrai dump, les courriels peuvent être détournés, sauf vers une liste d'adresses (`MAILER_DIVERT_TO`, `MAILER_ALLOWED_RECIPIENTS`).
- Le kit des essais : message et tableur par observatoire, contacts tirés du dump brut, suivi (`dev/test-kit/`).
- La mesure de ce que la comparaison exécute, en PHP et en SQL (`dev/coverage/`).
- Les étapes de l'installation sur la VM, pour les deux instances, en texte, à éprouver sur place (`dev/deploy/README.md`).

### Sécurité

- Symfony passe à 7.4.23, pour les 16 avis publiés le 4 novembre 2026. D'après leur lecture et le code, BDOH n'y était pas exposé : ni connexion par programme, ni `methods` dans `access_control`, ni sérialiseur sur des données reçues, ni fragments en ligne, ni `private_ranges`.

## 0.2.0 - 2026-11-04

Le portage corrigé et éprouvé, avant l'ouverture des données : le comparateur a vu toutes les fautes remises dans le code, le recalcul de la base complète retrouve les mesures, et tous les modes passent sur les paquets de Debian 13 avec un rôle sans superuser.

### Corrigé

- Un import qui échoue en route ne laisse rien : l'ancien BDOH pouvait laisser une période vide, ou une partie de ses chroniques importée sans historique. De même pour les points de contrôle.
- Un disque plein pendant un import est dit, et rien n'est importé.
- Deux imports en archive zip menés en même temps ne se mêlent plus quand leur fichier intérieur porte le même nom.
- À l'import de points de contrôle, une date future est refusée et une valeur écrite `0` acceptée.
- Vider l'intérieur d'une chronique met bien ses mesures en lacune, même si sa première ou sa dernière mesure a des millisecondes.
- Une réponse illisible d'un serveur distant n'arrête plus la file de tâches.
- Un calcul de chronique qui échoue à l'insertion laisse ses mesures en place : l'ancien BDOH la laissait vide, avec des métadonnées qui en annonçaient toujours.
- Aux imports QJO et Qtvar, une valeur écrite `0` reste un zéro : l'ancien BDOH en faisait une lacune, sans message.
- À l'import QJO, un trou de plus d'un mois se comble entièrement par des lacunes, et des lignes qui reviennent en arrière n'en ajoutent plus.
- Une station créée avec ses coordonnées a désormais son point, et apparaît donc sur les cartes.
- Le choix de la langue tient pour un visiteur sans compte (régression de la 0.1.0).
- Plus d'erreur JavaScript sur les pages de l'administration (régression de la 0.1.0).
- Une suppression que la base refuse n'est plus notée dans l'historique.
- La page de l'historique ne tombe plus en erreur après la suppression d'un milieu, d'un critère, d'une contrainte d'accès ou d'un thème INSPIRE.
- L'emprise d'un jeu de données envoyée à Theia/OZCAR est la vraie, et non le point d'une de ses stations.
- Un envoi vers Theia/OZCAR redirigé est un échec, et non un envoi réussi sans contenu ; sans code ou sans mot de passe, un message remplace l'erreur brute de la tâche.
- Le format d'export Vigilance, que rien ne savait écrire, n'est plus accepté, et une adresse de l'administration qui répondait toujours par une erreur interne est retirée.
- Des corrections de sécurité, décrites à la mise en service du nouveau BDOH.

### Modifié

- Les fichiers PHP et JavaScript de `src/` portent deux lignes SPDX au lieu de l'entête « IRSTEA, tous droits réservés » de l'ancien : IRSTEA n'existe plus, et le code est sous AGPL (`LICENSE`).
- Toutes les dates produites par BDOH sont en UTC, comme celles des mesures ; la file de tâches écrivait à l'heure de Paris.
- Les mentions légales citent INRAE, et non plus Irstea.

### Ajouté

- La comparaison avec l'ancien BDOH est éprouvée : 29 fautes remises dans le code, toutes vues (`dev/compare/mutants.py`), et un petit jeu de calcul aux résultats écrits à la main, joué aussi sous PostgreSQL 11 (`dev/compare/invented.py`).
- Chaque page publique indique la licence et un lien vers le code source, comme le demande l'AGPL.
- `CITATION.cff` et `codemeta.json` : qui a fait BDOH, comment le citer.
- Essais de l'interface dans un vrai navigateur (`make browser-check`), en plus de la comparaison.
- Migration qui construit le point des stations qui ont des coordonnées sans point, à appliquer à la bascule.

## 0.1.0 - 2026-11-03

Le portage complet vers Symfony 7.4 et PHP 8.4, comparé module par module à l'ancien BDOH. Pas encore en service : cette version marque l'état à faire essayer aux gestionnaires d'observatoire.

### Ajouté

- Anonymisation des dumps de production (`make anonymize`) : chaque colonne de texte est classée, une colonne non classée arrête tout ; le rapport ne contient que des comptes, et aucun dump n'est produit en cas de fuite possible. Passée sur les bases de production et d'OTHU du 21 octobre 2026.
- Serveur de référence local, PostgreSQL 11 et PostGIS 2.5 comme la production, sur un réseau Docker interne (`make db`) ; base de travail réduite (`make db-small`).
- Application de référence : l'ancien BDOH au commit en production, installé comme le faisait le déploiement, sur les bases anonymisées, avec sa file de tâches, sans accès à l'extérieur (`make reference-app`, `reference-start`, `reference-stop`). Pages en UTC et file de tâches en `Europe/Paris`, comme en production.
- Outil de comparaison de deux BDOH (`dev/compare/compare.py`) : pages publiques et visualiseur par profil, exports en ligne de commande ; les cas sont tirés de la base par des règles, et les écarts écrits hors du dépôt.
- Essai de PostgreSQL 17 et PostGIS 3.5 (Debian 13) avec l'ancien code : la base complète s'y restaure sans erreur et donne les mêmes comptes d'intégrité ; une fois corrigé `EXTRACT` (ci-dessous), les exports sont identiques à ceux de PostgreSQL 11, et les pages aussi, à l'ordre des listes sans tri et au seizième chiffre près.
- Migrations du nouveau BDOH, à appliquer à la bascule : les compteurs d'identifiants en retard recalés, et `EXTRACT(EPOCH …)` ramené au type de PostgreSQL 11 dans les fonctions de calcul, sans quoi les exports en moyenne et en cumul échouent sous PostgreSQL 14 et plus.
- Contrôles d'intégrité d'une base BDOH, qui ne sortent que des comptes (`make inspect`, `dev/reference/inspect.sql`).
- Licence GNU AGPL v3.
- Contrôles à chaque envoi sur GitHub (`.github/workflows/checks.yaml`) : failles connues des dépendances, analyse statique, syntaxe de la configuration et des gabarits, cohérence des services.
- Nouveau BDOH sous Symfony 7.4 et PHP 8.4 (paquets de Debian 13), sur la structure de base de la production, sans conversion des données. Socle : entités, types et correspondance Doctrine, lus exactement comme l'ancien les lisait (comparaison des métadonnées et des entités chargées). Plan : `dev/plans/2026-10-23_socle.md`.
- File de tâches et exports du nouveau BDOH : recalculs, conversions, taux de remplissage, « vider une période », exports des quatre sortes aux formats BDOH et Qtvar, courriel de l'export, pages de suivi des tâches. Identiques à l'ancien sur les bases anonymisées, réduite et complète. Un exécuteur à nous sur les tables de JMS JobQueue garde une tâche à la fois par chronique (essai de l'audit passé). Plan : `dev/plans/2026-10-23_jobs-exports.md`.
- Imports du nouveau BDOH : mesures (formats BDOH, BDOH par plages, QJO, Qtvar), points de contrôle et leur export, barèmes et transformations, shapefiles. Identiques à l'ancien, réponses de chaque étape et état de la base, sur 49 cas tirés de la base et leurs variantes. Plan : `dev/plans/2026-10-25_imports.md`.
- Comptes, connexion et droits du nouveau BDOH : inscription, modification du compte, demandes d'accès, attribution des droits, liste des comptes, courriels aux gestionnaires, création d'un compte d'administration en ligne de commande ; identiques à l'ancien sur la base anonymisée, sauf la connexion (ci-dessous). Plan : `dev/plans/2026-10-26_comptes.md`.
- Connexion par un lien envoyé par courriel, sans mot de passe ni captcha : lien valable 15 minutes et une seule fois, session de 30 jours, adresse confirmée par la première connexion, formulaires qui envoient un courriel limités en fréquence. Le mot de passe oublié disparaît ; ses adresses renvoient à la page de connexion. La console crée un lien pour un compte dont le courriel n'arrive pas (`security:users:login-link`).
- Consultation publique et visualiseur du nouveau BDOH : pages, données des chroniques, manuel, choix de la langue ; identiques à l'ancien pour chaque profil, sur les bases réduite et complète. JavaScript et feuilles de style compilés dans le dépôt, avec les paquets de l'ancien et le Node de Debian 13 (`make assets`). Plan : `dev/plans/2026-10-23_consultation.md`.
- Administration du nouveau BDOH sur Sonata Admin 4 : les 34 administrations, les couleurs, la conversion, les taux de remplissage, l'historique ; mêmes listes, mêmes formulaires et même état de la base après chaque écriture que l'ancien, pour un administrateur, un gestionnaire et un administrateur technique. Plan : `dev/plans/2026-10-26_administration.md`.
- Envoi des fiches des observatoires vers Theia/OZCAR : format pivot, contrôle par le schéma de Theia, envoi par la file de tâches ; identiques à l'ancien, du JSON produit au contenu reçu, sur les bases réduite et complète. Adresses du portail réglables par l'environnement (`THEIA_SEND_URI`, `THEIA_SCHEMA_URI`). Plan : `dev/plans/2026-10-27_theia.md`.
- Les droits d'un compte suivent l'observatoire de la page consultée, et non celui où il s'est connecté.
- Outil de comparaison : l'administration (`compare.py admin`, avec des fichiers joints de remplacement), l'envoi vers Theia/OZCAR (`compare.py theia`, avec un récepteur de développement) ; l'état de la base après les calculs, les exports demandés par le formulaire et la file de tâches (`compare.py state`, courriels lus dans Mailpit, `make mail-start`) ; l'essai de la file de tâches (`compare.py queue`) ; les imports étape par étape (`compare.py imports`) ; les parcours de comptes (`compare.py accounts`), avec un DNS de développement qui donne un MX aux adresses de test.

### Corrigé

Bogues de l'ancien BDOH, corrigés dans le nouveau (détail dans `dev/differences.md`) :

- Des corrections de sécurité, décrites à la mise en service du nouveau BDOH.
- Erreurs internes sur des pages publiques : le choix de la langue, une station ou une chronique inconnues.
- Un fichier joint impossible à supprimer arrêtait l'enregistrement d'un observatoire sur une erreur fatale.
- Une tâche ne s'annule ou ne se relance que si son état le permet ; une annulation et un démarrage simultanés ne donnent plus une tâche annulée qui tourne.
- Importer un barème sans fichier, ou d'un type refusé, affiche le message d'erreur au lieu d'une erreur interne.
- Créer un compte d'administration en ligne de commande ne donne tous les droits que si on le demande.
- Les seuils de validité d'une chronique ne sont plus arrondis à trois décimales à chaque enregistrement.
- Demander le calcul des taux de remplissage d'une chronique inconnue répond 404 au lieu d'une erreur interne.
- Enregistrer une station rattachée à un site que le compte ne gère pas ne l'en détache plus.
- Modifier un observatoire depuis la page d'un autre n'efface plus ses gestionnaires de données ni son responsable : l'édition se fait depuis sa propre page.
- Le clonage d'une chronique vérifie qu'elle existe et qu'on peut la modifier, et n'échoue plus sur le choix d'un jeu de données.
- L'altitude et les coordonnées d'une station ne sont plus arrondies à trois décimales à chaque enregistrement.
- Les coordonnées envoyées à Theia/OZCAR sont demandées en WGS 84 : l'ancien, sous PostGIS 2.5, les décalait de 300 à 700 m.
- Un serveur de Theia qui ne répond pas ne fait plus échouer l'envoi sur une erreur fatale.

### Modifié

- Modifier le compte d'un autre est réservé aux administrateurs. Un gestionnaire garde la liste des comptes, leur création et l'attribution des droits de ses observatoires.

### Sécurité

- `symfony/mime` passe à 7.4.22 ([CVE-2026-45070](https://symfony.com/cve-2026-45070)). BDOH n'y était pas exposé : il ne construit aucun nom de paramètre d'en-tête de courriel à partir d'une saisie. `compare.py accounts`, `state`, `admin` et `imports` donnent les mêmes résultats qu'avant.
