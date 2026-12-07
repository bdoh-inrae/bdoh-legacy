# Essais de l'interface

`check.py` essaie le nouveau BDOH dans un vrai navigateur (Playwright, Chromium sans fenêtre) : ce que `dev/compare/compare.py`, qui ne lance pas de JavaScript, ne voit pas. Il tourne sur une copie de la base réduite, et sur un observatoire sans aucune chronique cachée.

```
python3 -m venv .python_env
.python_env/bin/pip install -r dev/browser/requirements.txt
.python_env/bin/playwright install chromium
make start
make browser-check
```

Les captures vont dans `../bdoh_reference/browser/`, hors du dépôt. Les requêtes vers l'extérieur qui échouent sont ignorées : le réseau du développement n'en a pas besoin.

`check.py` joue les pages une à une, puis `journeys.py` les parcours de bout en bout : un nouveau compte, du formulaire au lien reçu par courriel ; un droit donné puis retiré sur une chronique cachée ; un import jusqu'au bout ; une période vidée ; une station créée puis supprimée ; un calcul relancé. Puis il parcourt tous les liens, sans compte et en gestionnaire, et ouvre et enregistre chaque fiche de chaque administration. Environ 20 minutes. Les parcours lisent leurs courriels dans Mailpit, que la cible lance d'elle-même (`make mail-start`). Le bilan s'affiche à la fin, et s'écrit dans `rapport.txt`, à côté des captures (`../bdoh_reference/browser/<date>/`) : une passe se juge sur lui, pas sur sa seule fin.

Ce que ça voit et que `compare.py` ne voit pas : le JavaScript, et ce qu'un navigateur envoie vraiment. Le 5 novembre, un parcours a ainsi trouvé la page « Pas trouvé » qui suivait toute suppression dans l'administration, alors que tous les modes passaient (`dev/decisions.md`).

Un téléphone ne s'imite pas en rétrécissant la fenêtre. Sans émulation (`is_mobile=True` dans le contexte de Playwright), Chromium ignore la balise `viewport`, et la page se rend à la largeur demandée. Un vrai téléphone, lui, rend sur 980 pixels toute page qui n'a pas cette balise. L'étape à 390 pixels de `check.py` passait ainsi, alors que l'en-tête replié de la 0.9.1 ne se montrait jamais sur un téléphone : la balise manquait jusqu'au 8 décembre (`dev/differences.md`, "Description des pages et aperçus de partage"). Pour juger l'affichage sur un téléphone : un contexte émulé, et `window.innerWidth` égal à la largeur de l'écran, sans quoi un élément déborde et le navigateur réduit la page.
