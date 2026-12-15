# Le kit des essais

Ce qu'on envoie aux gestionnaires pour les essais, une fois que Lou a fait les siens sur la VM : un message court et un tableur par observatoire. Les gestionnaires essaient le site, ouvert à Internet derrière le mot de passe d'accès, et valident leur liste. Une réponse par observatoire suffit. Le choix des cases `estvisible` et ses raisons sont dans `dev/decisions.md`, « Ouverture des données ».

```
make test-contacts SOURCE=…brut.dump     # Lou, dans son terminal : production, puis OTHU
make test-kit ARGS="--site https://bdoh.inrae.fr --deadline 'mardi 15 décembre'"
```

- `make test-kit` écrit dans `../bdoh_reference/test-kit/<OBSERVATOIRE>/` le tableur et le message, depuis les bases anonymisées. Il ne reste à compléter à la main que le mot de passe d'accès. Il se relance après tout changement de `kit.py`, des messages ou de `dev/local/test-kit-notes.csv`, et une fois avant l'envoi du 1er décembre, avec les retours du pré-essai : `--site` au nom si le DNS mène `bdoh.inrae.fr` à la VM, sinon l'adresse IP de la VM, comme le pré-essai (`dev/plans/2026-10-26_deployment.md`, Suivi).
- `make test-contacts` ne se relance que si les contacts changent dans la base (gestionnaires, contacts Theia), sur un dump brut de la VM, que Lou passe par le script : la ligne qu'il écrit remplace alors celle du `.env` de la VM, en y rajoutant les adresses ajoutées à la main (deux collègues d'INRAE, 24 novembre : `dev/local/test-tracking.md`).
- Lou relit la liste des destinataires de chaque observatoire, puis envoie les messages.
- `make test-contacts` écrit dans `../bdoh_reference/private-test-contacts/` les adresses par observatoire, et `allowed-recipients.env`, celles à laisser passer pendant les essais (la ligne `MAILER_ALLOWED_RECIPIENTS` du `.env` de la VM). Claude ne lit pas ce dossier : les bases qu'il ouvre n'ont que des adresses anonymisées, et ce script n'affiche que des comptes.
- Les réponses se suivent dans `dev/local/test-tracking.md`, ignoré par Git et sans aucune adresse. Un retour sur l'interface n'est pas une tâche d'office : il revient à Lou (7 décembre, "tous les retours ne sont pas à prendre"). Les fichiers reçus (tableurs remplis, documents annotés) restent tels quels dans `../bdoh_reference/test-kit/retour/<personne>/`, hors du dépôt : ils citent de vrais codes. Les kits sont partis le 30 novembre, la veille de la date prévue. Une chronique à changer se change dans l'administration de la VM, qui deviendra la production.
- Les constats propres à une station ou une chronique viennent de `dev/local/test-kit-notes.csv`, hors de Git parce qu'il cite de vrais codes.

## Tranché (Lou, 10 novembre)

1. L'objet : "BDOH rouvre, ce qu'il me faut pour {observatoire}", sans durée, qu'on ne maîtrise pas (sans deux-points dans le texte, Lou, 23 novembre).
2. La date limite : deux semaines après l'envoi du 1er décembre (Lou, 16 et 19 novembre, d'abord le 30 novembre ; une semaine le 10 novembre) ; elle s'allonge si des problèmes sérieux apparaissent.
3. Les destinataires : les gestionnaires de l'observatoire et de ses sites, son contact, le responsable et les gestionnaires de données Theia (ce que tire `contacts.py`). Lou relit la liste avant d'envoyer.
4. Sans réponse : une relance, puis `estvisible` fait foi, et c'est noté au suivi ; la Licence Ouverte s'applique alors sans validation explicite. Le message ne le dit plus (Lou, 19 novembre, "trop violent") : la relance se fait sans l'annoncer, et on avise si elle reste sans réponse. La relance (Lou, 7 décembre) : un seul message à tous les destinataires, qui nomme les observatoires sans réponse, puis ceux qui ont écrit sans rendre le tableau ni valider, et dit ce que la dernière version a changé. Il demande, en une phrase, si l'invitation à créer un compte suffit à en montrer l'intérêt sans rendre le site volontairement contraignant. Il est écrit dans `../bdoh_reference/test-kit/messages/`, hors du dépôt, puisqu'il dit qui n'a pas répondu.

## Le message

`messages/message.txt`, que `kit.py` complète pour chaque observatoire ; un seul message par observatoire, à tous ses destinataires, INRAE ou non (Lou, 15 novembre). Revu avec Lou élément par élément le 10 novembre (« nickel »), puis dans ses mises à jour du 13 et du 15 ; le tableur (ses deux onglets) et les destinataires, relus par Lou le 15 novembre (le tableur : « parfait »). Il :

- commence par « Bonjour », dit que « normalement ça colle », et annonce les changements : la connexion par lien, les données ouvertes, la carte et l'apparence, les conditions communes avec l'aide et les gestionnaires dans un onglet, les blocs de citation à regarder, l'export CSV par défaut (0.7.1) ;
- donne l'identifiant et le mot de passe d'accès au site sur deux lignes, prévient de la courte page de vérification d'Anubis à la première visite (`dev/plans/2026-11-26_ai-robots.md`), et dit que c'est la vraie base : les corrections restent, une modification destructrice se signale, et se répare depuis la sauvegarde faite avant les essais (Lou, 10 et 16 novembre ; `dev/plans/2026-11-16_before-kit.md`, « Les données après les essais ») ;
- ne parle pas du VPN : le site est ouvert à Internet pour l'envoi du 1er décembre, derrière le mot de passe d'accès (Lou, 19 novembre ; `dev/plans/2026-11-16_reopening.md`, point 9) ;
- porte des paragraphes propres à certains observatoires (`kit.py`) : Theia, seulement pour ceux qui ont des fiches sur le portail Theia/OZCAR (Draix, OHM-CV, ORACLE, Real Collobrier, Yzeron, vérifié le 15 novembre) : leurs fiches publiées ont des coordonnées décalées, corrigées au prochain envoi, et le mot de passe Theia/OZCAR est à ressaisir, la VM ayant une clé neuve ; et, dans `SPECIAL`, OTHU (la fusion, les libellés rapprochés, ses trois questions, l'accord de ses producteurs ; il a un code Theia mais aucune fiche publiée, `NOT_ON_THEIA`), ORACLE (la fin de ses conditions propres) et Arc-Isère (ses chroniques ouvertes d'EDF).

Mis à jour pour la 0.7.1 le 16 novembre, puis pour la réouverture le 19, avec Lou : l'ouverture en une phrase (la politique de science ouverte d'INRAE, et des choses plus simples pour tous), la chronique cachée réservée aux membres de l'observatoire, les photographies ouvertes comme les données, une porte ouverte aux questions. La visio a lieu avant les essais : le message n'y renvoie pas. Repris le 25 novembre avec Lou, après un premier retour du pré-essai. Le message ne justifie plus l'ouverture. Il dit ce qui change et ce que les gestionnaires y gagnent, et la visio en donne les raisons. Toute justification y appelait une discussion, que la visio porte mieux. Cela ne vaut que pour ce message. Dans les textes officiels de BDOH (le site, le dépôt, ses documents), la politique de science ouverte d'INRAE reste un argument juste et factuel. Le message dit aussi ce que durent le lien de connexion et la connexion, et ce qu'apporte un compte. Il dit "les chroniques visibles sont maintenant ouvertes", pas "ouvertes par défaut" : la case "visible" n'a pas changé (une chronique naît visible, dans l'ancien comme dans le nouveau), c'est son sens qui change, et "par défaut" laissait croire à un réglage changé. Le second onglet des tableurs est complété par la relecture du 19 novembre (`dev/plans/2026-11-19_review.md`).

Écrire aux gestionnaires (Lou, 19 novembre) : simple et sans insister. Pas de justification de l'ouverture (25 novembre, plus haut) : la visio explique l'ouverture, et le message reste ouvert à la discussion. On demande plutôt qu'on impose (« dites-moi si ça vous va », jamais « retirez-les ») : ce sont leurs données et leur observatoire.

## Le pré-essai

`messages/pre-test.txt` : quelques lignes que Lou met au-dessus du kit de leur observatoire, pour les deux gestionnaires du pré-essai (`dev/local/test-tracking.md`), des collègues proches : le tutoiement collectif, le but et le contexte en deux phrases, sans justification. Le pré-essai part au plus tard le lundi 24 novembre (Lou, 19 novembre), avec un retour demandé pour le vendredi 27 novembre (23 novembre). Un kit chacun, celui de leur plus gros observatoire (Lou, 24 novembre) : leurs autres observatoires partent le 1er décembre avec tous les autres. Ses deux courriels, prêts à coller, sont dans `../bdoh_reference/test-kit/pre-test/`, le mot du pré-essai au-dessus du message de leur kit. Ils mènent à `https://bdoh.inrae.fr` depuis que le DNS mène ce nom à la VM (25 novembre), et disent que le site ne s'ouvre que sous VPN, tant que son ouverture à Internet n'est pas éprouvée. Il s'ouvre sans VPN, avec son certificat, depuis le 26 novembre : Lou les prévient d'un mot. `kit.py` ne l'écrit pas : Lou le colle à la main. Refaits le 25 novembre avec le message revu après le premier retour.

## Où sont les fichiers

Hors du dépôt, dans `../bdoh_reference/test-kit/`, rien n'étant public (15 décembre) :

```
<OBSERVATOIRE>/        le kit de chaque observatoire, écrit par make test-kit : son message et son tableur
pre-test/              les deux courriels du pré-essai, avec leur tableur
messages/              les courriels écrits pour Lou, nommés par leur date : AAAA-MM-JJ_sujet.txt
retour/<personne>/     les pièces reçues, telles quelles, une personne par dossier
contacts-counts.csv    les comptes de make test-contacts
```

Un tableur reçu se lit avec ses commentaires de cellule et ses images collées (`xl/comments*.xml`, `xl/media/`), que l'extraction du texte des cellules ne montre pas : le 15 décembre, la capture d'un cahier de tests et des commentaires d'un tableur n'avaient pas été relevés.

Le suivi des réponses, et ce qu'on répond à chacun : `dev/local/test-tracking.md`, ignoré par Git (`dev/local/README.md`).

