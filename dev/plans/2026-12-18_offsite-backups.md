# Les sauvegardes hors de la VM

État : à faire, en janvier 2027. Ouvert le 18 décembre 2026. `ROADMAP.md` ("Ce que fait Lou") et `dev/plans/2026-10-26_deployment.md` ("La machine", "Sauvegardes hors de la VM") y renvoient.

## Pourquoi

Toutes les sauvegardes de BDOH sont sur la VM, sur le disque de la base : celle de chaque nuit (base, `.env`, fichiers déposés, gardée 8 jours, `bdoh-backup@.service`) et celles d'avant chaque mise à jour (`/var/backups/bdoh-kept/`). La perte de la VM (panne, erreur de manipulation, intrusion) emporterait la base et toutes ses sauvegardes. Hors de la VM ne restent que les dumps bruts de l'ancien BDOH du 21 octobre 2026, sur le poste de Lou.

L'infra sauvegarde sans doute la VM chaque nuit, mais Lou veut un système qui tienne seul, sans dépendre d'elle (18 décembre). Lou dispose d'un stockage S3.

En attendant, une copie de la sauvegarde de la nuit est rapatriée à la main sur le poste de Lou, avant les vacances de Noël (Suivi, plus bas).

## Ce qu'on veut

- Chaque nuit, après la sauvegarde de 2 h, la même sauvegarde copiée sur le S3 : le dump de la base et l'archive du `.env` et des fichiers déposés.
- Illisible pour qui obtiendrait le S3 : elle contient les comptes, leurs adresses, et les chroniques fermées.
- Ineffaçable depuis la VM : une VM prise ne doit pas pouvoir détruire l'historique des sauvegardes.
- Gardée plus longtemps que sur la VM : une copie par nuit sur 8 jours, une par semaine sur 5 semaines, une par mois sur un an. Environ 25 copies de 3 Go.
- Une sauvegarde qui échoue se voit : `vm-status` le dit.
- Une restauration d'essai de temps en temps, sans quoi on ne sait pas si les copies valent quelque chose.

## Comment

- **Chiffrer avec `age`** (paquet d'Ubuntu). La VM ne porte que la clé publique : elle peut chiffrer, pas relire. La clé privée vit hors de la VM, dans le Bitwarden de Lou, et sur un second support. Sans elle, aucune sauvegarde ne se relit : la perdre revient à tout perdre.
- **Envoyer avec `rclone`** (paquet d'Ubuntu), depuis un service lancé après la sauvegarde de la nuit (`bdoh-offsite@.service`, `After=bdoh-backup@%i.service`, ou en fin de `bdoh-backup@.service`). Le fichier chiffré part en flux (`age -r ... < dump | rclone rcat ...`), sans copie en clair de plus sur le disque.
- **Une clé d'accès S3 propre à la VM, qui ne peut qu'écrire.** Une règle du bucket lui permet d'ajouter des objets, mais pas de les lister, les remplacer ni les supprimer. Si le fournisseur le permet, le verrouillage des objets (Object Lock) ou le versionnement empêche aussi de les écraser. Lou garde une autre clé, qui peut tout, hors de la VM.
- **La durée de garde, réglée par le bucket, pas par la VM.** Trois préfixes (`nuit/`, `semaine/`, `mois/`) et une règle d'expiration pour chacun (8 jours, 35 jours, 366 jours). La VM écrit chaque nuit dans `nuit/`, le dimanche aussi dans `semaine/`, le 1er du mois aussi dans `mois/`.
- **Le bucket fermé** : aucun accès public, aucune liste anonyme.
- **Les réglages hors de `.env`.** L'adresse du S3, la clé d'accès de la VM et la clé publique `age` dans un fichier à root seul (`/etc/bdoh/offsite.conf`, 600), écrit par une cible `vm-offsite` qui demande la clé sans l'afficher, comme `vm-mail`. Claude n'en voit jamais le contenu.
- **La surveillance.** Le service écrit, en cas de succès, la date et la taille de l'envoi dans un fichier que `vm-status` affiche, avec son échec éventuel (`systemctl is-failed`).
- **La restauration d'essai**, chaque trimestre et après tout changement de ce système : Lou télécharge la dernière copie sur son poste, la déchiffre, et lance `make anonymize SOURCE=...`. L'anonymisation restaure le dump en entier, dans un volume à root seul, et rend un rapport en comptes. Le rapport prouve que la sauvegarde se restaure, et l'essai donne au passage une base anonymisée à jour pour le développement. Claude ne voit que le rapport, jamais le dump brut.
- **Les dumps du 21 octobre**, dernier état de l'ancien BDOH, chiffrés et déposés une fois sur le même S3, dans un préfixe sans expiration (`archive/`).

## À trancher avant de commencer

1. **Quel S3**, et à qui appartient-il ? Les sauvegardes contiennent des données personnelles des comptes. Chiffrées par une clé que seul Lou détient, elles restent pourtant des données d'INRAE : un stockage d'INRAE, ou au moins situé dans l'Union européenne et accepté par INRAE, vaut mieux qu'un compte personnel. À confirmer avant d'y déposer quoi que ce soit.
2. **Ce que permet ce S3** : des règles de bucket (une clé qui ne fait qu'écrire), le verrouillage des objets ou le versionnement, des règles d'expiration par préfixe. Sans règle de bucket, une autre machine peut tirer les sauvegardes depuis la VM, plutôt que la VM ne les envoie.
3. **Où garder la clé privée `age`**, et son second support.

## Les étapes

1. Lou : le bucket, sa règle (la clé de la VM ne fait qu'écrire), son expiration par préfixe, et les deux clés d'accès. La paire de clés `age`, la privée rangée à deux endroits.
2. Claude : `vm-offsite` (installe `age` et `rclone`, écrit `/etc/bdoh/offsite.conf` sans afficher la clé), le service et son minuteur, l'affichage dans `vm-status`, la marche à suivre dans `dev/deploy/README.md`. Essayés d'abord sur un bucket d'essai, ou un S3 local (MinIO dans Docker).
3. Lou, sur la VM : `sudo make vm-offsite`, puis un premier envoi à la main. Vérifier qu'une suppression ou une liste avec la clé de la VM est refusée.
4. Lou : la première restauration d'essai depuis le S3 (`make anonymize`). Claude lit le rapport.
5. Les dumps du 21 octobre, chiffrés, dans `archive/`.
6. Une version, notée dans `CHANGELOG.md`.

## Suivi

- 2026-12-18 : plan écrit. En attendant, une copie à la main sur le poste de Lou, avant Noël, et l'infra qui sauvegarde sans doute la VM.
