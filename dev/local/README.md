# Notes locales

Ce dossier porte ce que le portage doit garder sans le publier : les points de sécurité sensibles, failles de l'ancien BDOH comprises, et l'inventaire des données à corriger. Git l'ignore, sauf ce fichier : chaque session le lit dans le dépôt, mais rien n'en part sur GitHub, et rien n'en est sauvegardé par Git. On le garde donc court, et on en sort ce qui peut devenir public.

- `security.md` : les failles relevées, avec leur correction et leur vérification ; ce qui reste à faire. À la mise en service du nouveau BDOH, les failles corrigées passent dans `dev/differences.md` (« Corrections de sécurité »).
- `hidden-series.md` : les chroniques cachées, ce que BDOH en montre, les bonnes pratiques et la suite.
- `notes-for-lou.md` : les retours de Claude à Lou, que les actions suivantes ne doivent pas masquer.
- `data-issues.md` : ce qui est faux dans les données des observatoires, avec de vrais codes de stations, à transmettre aux gestionnaires.
- `test-kit-notes.csv` : les constats propres à une station ou une chronique, que `make test-kit` met dans le second onglet des tableurs (`dev/test-kit/README.md`).
- `test-tracking.md` : le suivi des réponses des gestionnaires aux essais, sans aucune adresse. En tête, "Réponses à faire" : pour chaque personne qui a écrit, ce qu'on lui répond et si c'est fait.

Ce qu'on écrit soi-même sur le projet et qui ne doit pas être public vit ici. Ce qui vient des observatoires ou leur part, en fichiers, vit hors du dépôt, dans `../bdoh_reference/test-kit/` (sa forme : `dev/test-kit/README.md`, "Où sont les fichiers") : les pièces reçues, telles quelles, et les courriels écrits pour Lou. Une marche à suivre ou une décision ne va dans aucun des deux : dans un plan, `ROADMAP.md` ou `dev/deploy/README.md`.

Ce qui ne relève pas de la sécurité va dans les fichiers publics : écarts avec l'ancien dans `dev/differences.md`, tâches de la mise en service dans `dev/plans/2026-10-26_deployment.md`, choix dans `dev/decisions.md`.
