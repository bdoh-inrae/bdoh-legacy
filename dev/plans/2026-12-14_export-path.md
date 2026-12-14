# Le parcours d'export : la connexion par lien et par code, les deux étapes, le style d'ensemble

État : en cours, ouvert le 2026-12-14. Le point 1 de "Avant la réouverture" (`ROADMAP.md`), qui dit ce qu'attend Lou. Lou laisse Claude le mener seul (14 décembre) : chercher ce qui manque, essayer les dispositions en captures et choisir la plus favorable, puis lui présenter les choix, qu'on reprend ensemble. Le point de départ est la 0.11.0, où le parcours est revenu le 13 décembre au soir.

## Ce qui est arrêté

**La connexion par lien et par code**, pour toute connexion du site (page de connexion, inscription, changement d'adresse, fenêtre et page de téléchargement) plutôt que deux mécanismes côte à côte. Le courriel porte un lien et un code à 6 chiffres. La pratique suivie est celle d'Okta ([guide](https://developer.okta.com/docs/guides/email-magic-links-overview/main/)) : le lien ne vaut que dans le navigateur où la connexion a été demandée, et ailleurs on tape le code dans la page de départ. Ce qu'en dit l'OWASP (ASVS 5.0, V6.6) : un code lié à la demande qui l'a fait naître, les essais limités.
- Tout tient dans la session du navigateur de départ, sans table ni migration : le compte, l'empreinte du lien et celle du code (HMAC du secret de l'application), l'heure de fin, les essais, la page où revenir. Une nouvelle demande remplace la précédente : seul le dernier code vaut.
- 10 minutes, un seul usage, 5 essais par code, et une limite d'essais par adresse IP en plus des limites d'envoi qui existent (`config/packages/rate_limiter.yaml`).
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

1. Le mécanisme : service, authentificateur, routes, page de connexion, courriels.
2. L'inscription, le changement d'adresse, les deux étapes de l'export, la page de téléchargement.
3. Le style des trois écrans et des pages du compte, essayé en captures.
4. Les outils : `compare.py` (`accounts`, `open_data_checks`), `expected.py`, `check.py`.
5. Une relecture du mécanisme par un sous-agent, puis toutes les passes et `make browser-check`.
6. `dev/differences.md`, `dev/decisions.md`, `CHANGELOG.md`, et le rapport à Lou.

## Suivi
