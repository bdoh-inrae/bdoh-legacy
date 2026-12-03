# L'invitation à créer un compte, la fenêtre d'export et la page d'attente

État : en cours, ouvert le 2026-12-03. Le point 4 du plan de la réouverture ([2026-11-16_reopening.md](2026-11-16_reopening.md), "Revu avec Lou le 3 décembre", ses maquettes et les décisions du soir), devenu assez lourd pour son propre fichier. Le repère : `dev/decisions.md`, "Inviter à créer un compte, sans gêner le téléchargement". Lou laisse Claude mener la mise en œuvre seul, dans la direction des maquettes (3 décembre au soir), une fois le texte de l'invitation revu ensemble.

## Ce qui est décidé

Les maquettes : `../bdoh_reference/browser/reopening/point-4-invitation/`, la variante C (`09` à `12`), le texte retenu par Lou après A et B.

- **La fenêtre d'export sans compte.** Plus compacte et plus large (720 pixels au-delà de 768) : le format et le type d'export sur une ligne, la période dans le fuseau à côté du fuseau, en petit, les chroniques en étiquettes au lieu d'une liste à choix multiple. Dessous, un encadré de la couleur de l'observatoire : "Exporter avec un compte ?", une phrase qui dit qu'un compte *aide* les gestionnaires (texte à confirmer avec Lou), et quatre avantages en carré : le lien de l'export par e-mail, les favoris exportés d'un coup, le lien gardé 7 jours au lieu d'une heure, des exports dix fois plus gros. Au pied, la licence en petit, "Déjà un compte ? Se connecter", puis "Fermer", "Exporter", "Exporter et créer un compte". Aucun chiffre d'usage.
- **Connecté**, la fenêtre garde la nouvelle forme, sans l'encadré, avec "Fermer" et "Exporter". Une chronique réservée garde sa case des conditions à la place de la licence.
- **La page d'attente.** À gauche, "Votre export" : ce qui est exporté (chroniques, observatoire, période, format, type), trois étapes ("Demandé", "En cours", "Prêt"), puis "Télécharger l'archive" avec sa taille, et jusqu'à quand le lien vaut. À droite, sans compte : après "Exporter et créer un compte", le formulaire d'inscription ouvert ; après "Exporter", l'invitation et un bouton "Créer un compte" qui ouvre le même formulaire sur place.
- **Un seul formulaire d'inscription**, celui de la page d'attente, que la page d'inscription reprend.
- **L'export fait juste avant compte pour le nouveau compte**, et son lien passe à 7 jours.
- **Un lien sans compte vaut une heure après la fin de l'export** (Lou, 3 décembre : "parfait pour l'heure"), 7 jours avec un compte.

## Comment

Chaque étape se vérifie avant la suivante. Les passes de `compare.py` et `make browser-check` viennent à la fin du lot, le code arrêté (`dev/decisions.md`, "Essayer une passe, et écrire à côté") ; entre-temps, les tests de l'outil, `lint:twig`, `lint:container`, et des captures.

1. **La durée des liens.** Une archive sans compte porte une marque à côté d'elle, `<jeton>.anon`, posée à la demande (`ExportController`), retirée quand l'export rejoint un compte. `ExportFiles` en tire la durée : une heure après l'écriture de l'archive avec la marque, 7 jours sans. `prepare` retire les archives échues des deux sortes, et la marque avec. Une marque plutôt qu'un autre nom d'archive : le chemin passé à la tâche (`--write-to`) ne change jamais, même pendant qu'elle écrit. Les textes qui disent 7 jours le disent selon le cas (`status.finished`, `status.keep`, l'aide de la fenêtre, `AbstractExportCommand` pour le courriel).
2. **La page d'attente.** `statusAction` lit dans les arguments de la tâche ce qui est exporté (`chroniqueIdsOf`, les dates, le format, le type), la taille de l'archive et l'heure de fin de validité. Elle ne se recharge plus par l'en-tête `Refresh`, qui effacerait un formulaire en cours de saisie. Un petit script redemande la page toutes les 10 secondes et n'en remplace que l'encadré de l'export. Sans JavaScript, `<noscript>` garde le rechargement. Le gabarit est en deux colonnes, l'une sous l'autre sur un téléphone.
3. **Le formulaire d'inscription en un gabarit** (`_signup-form.html.twig`) : l'adresse, le prénom, le nom, l'organisme, la catégorie, et en petit ce que deviennent l'organisme et la catégorie (les statistiques des gestionnaires), avec le lien vers les données personnelles. La page d'inscription le reprend, son long bloc "Informations" ramené à l'essentiel, le texte des données personnelles en entier derrière un lien ou un bloc qui se déplie. La création du compte quitte `UtilisateurController::newAction` pour un service, que la page d'attente appelle aussi : même limite de fréquence, même courriel de bienvenue, même ligne d'historique. L'observatoire de cette ligne est celui de l'export, que la page d'attente n'a pas dans son adresse.
4. **Rattacher l'export au nouveau compte.** Sur la page d'attente, le formulaire envoie à `/mesure/export/{id}/{token}/account`, que le jeton garde comme la page. Une erreur rend la page d'attente avec les erreurs du formulaire. Une fois le compte créé :
   - tâche pas encore commencée : `--send-to` ajouté à ses arguments, et le compte à ses entités liées ;
   - tâche commencée ou finie : ses lignes `donneesExport` sans auteur, datées entre son début et sa fin, prennent le compte (la file n'exécute qu'un export à la fois : ce sont les siennes) ; finie, le courriel de bienvenue donne aussi le lien de l'export ;
   - la marque `.anon` retirée : le lien vaut 7 jours.

   La page dit alors "Compte créé : le lien de connexion vous attend dans vos e-mails", et l'export reste là. Limite connue : une personne qui a déjà un compte et s'y connecte depuis cette page ne voit pas son export rattaché. Le formulaire lui dit que l'adresse a un compte, et lui propose de se connecter pour ses prochains exports.
5. **La fenêtre d'export.** Le gabarit (`Modal/export.html.twig`) en sa nouvelle forme. Deux boutons d'envoi, "Exporter" et "Exporter et créer un compte" (`name="account"`), que `export-modal.js` active ou désactive ensemble. `ExportController` passe le second à la page d'attente, qui ouvre alors le formulaire. Le style dans `appearance.less`, à la couleur de l'observatoire (`@inkColor`, `@tintColor`). Une icône de plus dans `public/images/icons/` (`mail`, `schedule`, Material Symbols, Apache 2.0, comme les autres).
6. **Les textes**, en français et en anglais : la fenêtre, la page d'attente, l'inscription, l'aide de la fenêtre, les mentions légales (l'organisme et la catégorie d'un compte servent aux statistiques des gestionnaires ; un lien sans compte vaut une heure), `dev/differences.md`.
7. **La vérification.**
   - `compare.py` : les règles des pages qui portent la fenêtre (`pages`, chroniques), la page d'inscription (`accounts`), la page d'attente et la durée (`state`, `open_data_checks`, dont les deux cas de l'en-tête `Refresh`), un cas nouveau seul par règle neuve (la marque, l'heure, l'export rattaché avant et après son exécution, les lignes de l'historique qui prennent le compte).
   - `make browser-check` : l'export sans compte jusqu'au fichier, par chacun des deux boutons ; le formulaire de la page d'attente qui garde sa saisie pendant qu'elle se met à jour ; l'inscription jusqu'au courriel ; la fenêtre connectée ; un téléphone.
   - Puis tous les modes et `make browser-check`, et des captures pour Lou avant la version.
8. **La version**, une mineure (0.11.0), que Lou installe sur la VM et annonce aux gestionnaires.

## Pour Lou

- Le texte de l'invitation, à revoir ensemble (3 décembre au soir).
- Les captures de la mise en œuvre, avant la version.

## Suivi

- 2026-12-03, nuit, **la disposition revue** sur la remarque de Lou : le carré des quatre avantages n'allait pas, avec des trous irréguliers dans la fenêtre et des retours à la ligne au hasard dans la colonne étroite de la page d'attente. Essayés : quatre tuiles égales (l'icône au-dessus du libellé), et une liste verticale, une ligne par avantage, à droite du texte dans la fenêtre, sous lui sur la page d'attente. Retenue par Claude, à confirmer par Lou : la liste, qui ne coupe aucun libellé et aligne ses icônes ; les tuiles laissaient des mots orphelins. La fenêtre fait 551 pixels de haut. Le texte, en cours avec Lou, garde l'idée d'orienter les projets, sans "partenariats", trop commercial. Maquettes : `../bdoh_reference/browser/reopening/point-4-invitation/proposition-3/`.
- 2026-12-03, nuit, **étape 1, la durée des liens** : la marque `<jeton>.anon` posée avant la tâche, `ExportFiles` qui en tire une heure ou 7 jours, et le nettoyage des deux sortes ; la page d'attente dit le temps qui reste en minutes plutôt qu'une heure exacte, que le site, en UTC, écrirait une heure trop tôt pour la France. Les textes de l'aide et de la page, en français et en anglais. Essayé sur une copie de `bdoh_small` (`bdoh_try`) : la marque posée, "encore 60 minutes" à la fin, le lien expiré deux heures après (l'archive répond 404), l'archive et sa marque retirées par l'export suivant, qui garde les siennes. Les passes viennent à la fin du lot : `state` attend encore l'ancienne clé `status.keep(%days%)`.
- 2026-12-03, soir : ouvert, sur les décisions de Lou et la variante C des maquettes. Rien n'est codé.
