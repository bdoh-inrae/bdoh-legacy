#!/usr/bin/env bash
# Installe et met à jour BDOH sur la VM (Ubuntu 26.04, sans Docker). Appelé par les cibles vm-… du
# Makefile, en root, dans le dossier de l'instance : /var/www/bdoh-prod, un clone du dépôt. OTHU y est un
# observatoire, fondu par vm-merge-othu (dev/plans/2026-11-13_othu-merge.md). L'ordre des étapes et ce qu'il faut regarder entre deux : dev/deploy/README.md.
# Chaque étape s'arrête à la première erreur. Aucune ne supprime une base, ni ne restaure dans une base
# qui existe déjà.
#
# Tout est dans des fonctions, appelées par la dernière ligne : bash a ainsi lu le script entier avant
# de l'exécuter, et une mise à jour (git checkout) peut le remplacer en cours de route.
set -euo pipefail

sources=/var/backups/bdoh-sources   # les dumps bruts et les fichiers déposés, copiés par Lou
backups=/var/backups/bdoh           # les sauvegardes de chaque nuit, gardées 8 jours (bdoh-backup@.timer)
kept=/var/backups/bdoh-kept         # celles d'avant une mise à jour ou la fusion, gardées jusqu'à ce qu'on les supprime

die() { echo "$*" >&2; exit 1; }
# Ce que fait le script, à l'heure : les étapes longues (sauvegarde, empreinte) n'écrivent rien d'elles-mêmes
step() { echo "[$(date +%T)] $*"; }
pg() { runuser -u postgres -- psql -v ON_ERROR_STOP=1 "$@"; }
console() { runuser -u www-data -- php bin/console --env=prod --no-interaction "$@"; }

# Une seule instance depuis la fusion d'OTHU (2026-11-13) : NOM vaut prod, et n'est plus à donner (2026-11-15).
# Il nomme encore le dossier, la base, le rôle et les services, comme lorsque OTHU devait avoir la sienne.
instance() {
    NOM=${NOM:-prod}
    [[ $NOM == prod ]] || die "Une seule instance, prod : NOM=$NOM n'existe pas"
    port=443
    [[ $PWD == /var/www/bdoh-$NOM ]] || die "À lancer dans /var/www/bdoh-$NOM"
    base=bdoh_$NOM role=bdoh_$NOM
}

# Les comptes d'inspect.sql et l'empreinte au bit près d'une base, lus par root (postgres n'entre pas
# dans le dossier). Une sortie vide s'arrête : elle passerait sinon pour « rien n'a changé ».
controle() {
    local f
    for f in inspect fingerprint; do
        pg -d "$base" -qAt -F '|' < "dev/reference/$f.sql" > "/root/$f-$NOM-$1.txt"
        [[ -s /root/$f-$NOM-$1.txt ]] || die "Contrôle $f vide ou en erreur"
    done
}

# Ce qu'ont changé les migrations. inspect.sql : seulement la ligne « séquences en retard ». L'empreinte
# ne lit que les quatre tables de mesures, qu'aucune migration ne touche : aucune chronique attendue.
changes() {
    local changed
    echo "--- inspect.sql, avant et après :"
    diff "/root/inspect-$NOM-avant.txt" "/root/inspect-$NOM-apres.txt" || true
    echo "--- empreinte des mesures, chroniques changées (attendu : aucune) :"
    changed=$(diff "/root/fingerprint-$NOM-avant.txt" "/root/fingerprint-$NOM-apres.txt" \
        | sed -n 's/^[<>] //p' | cut -d'|' -f1-2 | sort -u || true)
    echo "${changed:-aucune}"
}

# Les correctifs de sécurité d'Ubuntu, chaque nuit entre 6 h et 7 h (minuteur d'Ubuntu), après la sauvegarde de 2 h.
# needrestart redémarre de lui-même les services qu'ils touchent, Apache compris (vu le 17 décembre 2026). Ce qu'il ne
# peut pas renouveler (le noyau, libc6, dbus), un redémarrage de la machine le fait, juste après, quand Ubuntu le
# demande : une coupure de nuit vaut mieux qu'un correctif qui attend (Lou, 18 décembre 2026). WithUsers ne protège
# pas une mise à jour de BDOH en cours : Ubuntu 26.04 ne tient plus /var/run/utmp, où unattended-upgrades cherche les
# connexions (users vide, 18 décembre 2026). Réécrit par vm-deps et à chaque mise à jour de BDOH.
unattended_config() {
    printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' \
        > /etc/apt/apt.conf.d/20auto-upgrades
    printf '%s\n' 'Unattended-Upgrade::Automatic-Reboot "true";' \
        'Unattended-Upgrade::Automatic-Reboot-WithUsers "false";' \
        'Unattended-Upgrade::Automatic-Reboot-Time "now";' > /etc/apt/apt.conf.d/52bdoh-reboot
}

cmd_deps() {
    [[ -f config/deploy/postgresql.conf ]] || die "À lancer dans un clone du dépôt"
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        apache2 apache2-utils libapache2-mod-php8.5 php8.5-cli \
        php8.5-apcu php8.5-curl php8.5-gd php8.5-intl php8.5-mbstring php8.5-pgsql php8.5-xml php8.5-zip \
        postgresql-18 postgresql-18-postgis-3 postgis locales openssl ssl-cert rsync unattended-upgrades \
        git composer nodejs npm unzip
    locale-gen en_US.UTF-8 fr_FR.UTF-8
    unattended_config
    install -m 644 config/deploy/postgresql.conf /etc/postgresql/18/main/conf.d/bdoh.conf
    systemctl restart postgresql
    a2enmod -q ssl headers
    a2dissite -q 000-default || true
    systemctl restart apache2
    install -m 644 config/deploy/bdoh-job-worker@.service config/deploy/bdoh-backup@.service \
        config/deploy/bdoh-backup@.timer /etc/systemd/system/
    systemctl daemon-reload
    install -d -m 750 -o postgres -g postgres "$backups"
    install -d -m 700 /var/backups/bdoh-files
    # Le compte d'administration y copie les dumps bruts ; ils contiennent les comptes : lui et root seuls
    install -d -m 700 -o "${SUDO_USER:-root}" "$sources"
    echo "Prêt. /tmp : $(findmnt -no FSTYPE,SIZE /tmp) (un tmpfs serait à éviter : dev/deploy/README.md)"
}

cmd_env() {
    instance
    [[ -n ${ADRESSE:-} ]] || die "Préciser ADRESSE= : l'adresse IP de la VM, ou son nom"
    [[ ! -e .env ]] || die ".env existe déjà : rien n'est changé"
    local password hosts
    password=$(openssl rand -hex 24)
    hosts=$(printf '%s' "$ADRESSE" | sed 's/\./\\./g')
    pg -qc "DO \$\$ BEGIN CREATE ROLE $role LOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END \$\$"
    pg -qc "ALTER ROLE $role PASSWORD '$password'"
    pg -qc "ALTER ROLE $role SET search_path = bdoh, public"
    (umask 027; cat > .env <<EOF
APP_ENV=prod
APP_SECRET=$(openssl rand -hex 32)
DATABASE_URL="postgresql://$role:$password@127.0.0.1:5432/$base?serverVersion=18&charset=utf8"
DEFAULT_URI=https://$ADRESSE:$port
SYMFONY_TRUSTED_HOSTS='^$hosts\$'
THEIA_PASSWORD_SECRET_KEY=$(openssl rand -hex 32)
# Le relais de courrier de l'infra, par exemple smtp://hote:25 ; null://null n'envoie rien.
MAILER_DSN=null://null
# Pendant les essais, tant que le site n'est pas ouvert : tout courriel part à MAILER_DIVERT_TO, sauf vers
# les adresses de MAILER_ALLOWED_RECIPIENTS (la ligne de allowed-recipients.env, dev/test-kit/README.md).
MAILER_DIVERT_TO=
MAILER_ALLOWED_RECIPIENTS=
EOF
    )
    chgrp www-data .env
    echo ".env écrit. À compléter avant de lancer la file : MAILER_DSN, MAILER_DIVERT_TO, MAILER_ALLOWED_RECIPIENTS."
}

# Les bibliothèques et le JavaScript, en root : le code appartient à root, et le serveur web n'écrit que
# dans var/, public/uploads/ et public/css/themes/ (thèmes compilés par CssManager avec node_modules/bootstrap).
build() {
    [[ -f .env ]] || die "D'abord : make vm-env"
    export COMPOSER_ALLOW_SUPERUSER=1 HOME=/root
    step "Bibliothèques PHP (Composer)"
    composer install --no-dev --no-scripts --no-interaction --classmap-authoritative
    step "Bibliothèques JavaScript (npm)"
    npm ci --no-audit --no-fund
    step "Compilation du JavaScript et des styles"
    NODE_OPTIONS=--openssl-legacy-provider node_modules/.bin/encore production
    mkdir -p var public/uploads public/css/themes
    # Les thèmes compilés de la version précédente : CssManager ne recompile un thème que s'il manque, à la
    # première page de chaque observatoire, avec les feuilles et les couleurs de cette version.
    rm -f public/css/themes/*.css
    # Le conteneur compilé de la version précédente : en prod, sans débogage, toute commande de la console démarre
    # avec lui sans le revérifier, cache:clear compris, et le code nouveau n'y trouve pas ses services (« Too few
    # arguments », mise à jour vers la 0.7.0, 2026-11-15). cache:clear, plus bas, le reconstruit.
    rm -rf var/cache/prod
    php bin/console assets:install public --env=prod --no-debug
    step "Droits et cache"
    # Le code est celui du dépôt public : lisible par tous, pour qu'on y lise le Makefile ; fermés aux autres
    # comptes, les secrets (.env) et ce que le site écrit (var/ : exports, dont des séries cachées, journaux, sessions)
    chown -R root:www-data . && chmod -R g-w,o-rwx .
    find . -path ./var -prune -o ! -name '.env*' -exec chmod o+rX {} +
    chown -R www-data:www-data var public/uploads public/css/themes
    console cache:clear
}

cmd_build() {
    instance
    build
    echo "Construit : $(git describe --tags --always)"
}

cmd_db() {
    instance
    [[ -f ${DUMP:-} ]] || die "Préciser DUMP= : le dump brut de l'instance, dans $sources"
    [[ -f .env ]] || die "D'abord : make vm-env"
    # Les logos et images de la production, et les logos des partenaires que cite une migration (Version20261123220000)
    local archive archives=(bdoh-uploads-prod.tar.gz bdoh-uploads-partners.tar.gz)
    for archive in "${archives[@]}"; do
        [[ -f $sources/$archive ]] || die "D'abord : copier $archive dans $sources (dev/deploy/README.md, section 2)"
    done
    [[ -z $(pg -Atc "SELECT 1 FROM pg_database WHERE datname = '$base'") ]] \
        || die "La base $base existe déjà : rien n'est restauré"
    runuser -u postgres -- createdb -T template0 -E UTF8 --locale=en_US.UTF-8 "$base"
    pg -qc "REVOKE CONNECT ON DATABASE $base FROM PUBLIC"
    install -o postgres -m 600 "$DUMP" /var/lib/postgresql/restore.dump
    trap 'rm -f /var/lib/postgresql/restore.dump' EXIT
    echo "Restauration de $(basename "$DUMP") dans $base…"
    runuser -u postgres -- pg_restore -d "$base" --no-owner --no-privileges -j 4 /var/lib/postgresql/restore.dump
    pg -qc "ALTER DATABASE $base OWNER TO $role"
    sed "s/OWNER TO bdoh/OWNER TO $role/" dev/reference/own-by-bdoh.sql | pg -d "$base" -q
    pg -d "$base" -qc 'VACUUM ANALYZE'
    step "Contrôle de la base avant les migrations (comptes et empreinte des mesures, quelques minutes)"
    controle avant
    # Avant les migrations : celle des logos des partenaires s'arrête sur un logo sans fichier
    for archive in "${archives[@]}"; do
        tar -xzf "$sources/$archive" --strip-components=1 -C public web/uploads
    done
    chown -R www-data:www-data public/uploads
    echo "Logos et images déballés : $(find public/uploads -type f | wc -l) fichiers."
    step "Migrations"
    console doctrine:migrations:migrate
    console cache:clear
    step "Contrôle de la base après les migrations (quelques minutes)"
    controle apres
    changes
    echo "Base $base prête."
}

# Le nom du site, celui de DEFAULT_URI (.env)
site_name() {
    local name
    name=$(sed -n 's|^DEFAULT_URI=https\?://\([^:/]*\).*|\1|p' .env)
    [[ -n $name ]] || die "DEFAULT_URI introuvable dans .env"
    printf '%s' "$name"
}

# Anubis devant BDOH, qui écarte les robots d'IA (dev/plans/2026-11-26_ai-robots.md) : le paquet du projet,
# qu'Ubuntu 26.04 n'a pas, à la version et à l'empreinte fixées ici ; ses réglages et sa règle, tirés du dépôt.
# À relancer quand config/deploy/anubis* change, ou pour changer de version (les deux lignes ci-dessous).
anubis_version=1.28.2
anubis_sha256=fbcd0f3ec8cad426eacc1873b0073285d824dafb4163fcfe3e1261f7d8190701

cmd_anubis() {
    instance
    local name dir
    name=$(site_name)
    if [[ $(dpkg-query -W -f '${Version}' anubis 2>/dev/null) != "$anubis_version" ]]; then
        dir=$(mktemp -d)
        step "Téléchargement d'Anubis $anubis_version"
        curl -fsSL -o "$dir/anubis.deb" \
            "https://github.com/TecharoHQ/anubis/releases/download/v$anubis_version/anubis_${anubis_version}_amd64.deb"
        echo "$anubis_sha256  $dir/anubis.deb" | sha256sum -c --quiet \
            || die "Le paquet d'Anubis n'a pas l'empreinte attendue : rien n'est installé ($dir)"
        apt-get install -y "$dir/anubis.deb"
        rm -rf "$dir"
    fi
    sed -e "s/@NOM@/$NOM/g" -e "s/@NAME@/$name/g" config/deploy/anubis.env > "/etc/anubis/bdoh-$NOM.env"
    sed -e "s/@NOM@/$NOM/g" config/deploy/anubis-policy.yaml > "/etc/anubis/bdoh-$NOM.botPolicies.yaml"
    # Le service tourne sous un compte créé à son lancement (DynamicUser) : sa règle doit lui être lisible
    chmod 644 "/etc/anubis/bdoh-$NOM.env" "/etc/anubis/bdoh-$NOM.botPolicies.yaml"
    systemctl enable -q "anubis@bdoh-$NOM"
    systemctl restart "anubis@bdoh-$NOM"
    sleep 2
    systemctl is-active --quiet "anubis@bdoh-$NOM" \
        || { journalctl -u "anubis@bdoh-$NOM" -n 20 --no-pager; die "Anubis ne démarre pas"; }
    step "Anubis en service sur 127.0.0.1:8923. Puis sudo make vm-apache, qui lui passe le site"
}

cmd_apache() {
    instance
    local name
    name=$(site_name)
    # Le site passe tout à Anubis : sans lui, il répondrait 503
    systemctl is-active --quiet "anubis@bdoh-$NOM" || die "Anubis ne tourne pas : sudo make vm-anubis d'abord"
    sed -e "s/@NOM@/$NOM/g" -e "s/@PORT@/$port/g" -e "s/@NAME@/$name/g" config/deploy/apache-site.conf \
        > "/etc/apache2/sites-available/bdoh-$NOM.conf"
    a2enmod -q proxy proxy_http remoteip headers
    a2ensite -q "bdoh-$NOM"
    apache2ctl configtest
    systemctl reload apache2
    # Un rechargement accepté peut finir en arrêt d'Apache, une fois la configuration relue (Suivi du 26 novembre)
    sleep 3
    systemctl is-active --quiet apache2 || die "Apache s'est arrêté en rechargeant : journalctl -u apache2"
    echo "Site en ligne sur le port $port, derrière Anubis."
}

# Le certificat du nom public, par mod_md (dev/deploy/README.md, section 3), une fois le nom mené à la VM et le
# port 443 ouvert à Internet. Tant qu'il n'a pas de certificat, mod_md répond 503 au nom : sans certificat au bout
# de trois minutes, ou si Apache s'arrête en chargeant le module, celui-ci est retiré, et le site revient au
# certificat auto-signé. Le magasin de mod_md : MDStoreDir, dans config/deploy/apache-site.conf.
md_store=/var/lib/apache2/md

has_certificate() {
    [[ -f $md_store/domains/$1/pubcert.pem || -f $md_store/staging/$1/pubcert.pem ]]
}

md_off() {
    echo "Ce qu'en dit mod_md :"
    grep -F -e '[md:' -e 'AH00020' /var/log/apache2/error.log | tail -n 6 || true
    a2dismod -q md
    systemctl restart apache2
    die "$1 mod_md retiré : le site est revenu au certificat auto-signé."
}

# Un rechargement accepté peut finir en arrêt d'Apache, une fois la configuration relue : systemd ne le dit qu'après
md_reload() {
    systemctl reload apache2 || md_off "Rechargement refusé."
    sleep 3
    systemctl is-active --quiet apache2 || md_off "Apache s'est arrêté en rechargeant."
}

cmd_certificate() {
    instance
    local name i
    name=$(site_name)
    [[ ! $name =~ ^[0-9.]+$ ]] || die "DEFAULT_URI porte une adresse IP ($name) : le certificat demande le nom"
    grep -q "ServerName $name\$" "/etc/apache2/sites-available/bdoh-$NOM.conf" \
        || die "Le site Apache ne porte pas le nom $name : sudo make vm-apache d'abord"
    grep -q "MDStoreDir $md_store\$" "/etc/apache2/sites-available/bdoh-$NOM.conf" \
        || die "Le site Apache n'a pas le magasin de mod_md sous /var : sudo make vm-apache d'abord"
    systemctl is-active --quiet apache2 || die "Apache ne tourne pas : sudo systemctl start apache2 d'abord"
    a2enmod -q md
    apache2ctl configtest || md_off "Configuration refusée."
    # Chargé, mod_md ne se met au travail qu'au rechargement suivant
    md_reload
    md_reload
    step "Demande du certificat de $name à Let's Encrypt (trois minutes au plus)"
    for ((i = 0; i < 90; i++)); do
        has_certificate "$name" && break
        sleep 2
    done
    has_certificate "$name" || md_off "Pas de certificat."
    # Un certificat obtenu ou renouvelé attend dans md/staging, et prend effet au rechargement d'Apache :
    # maintenant, puis celui que logrotate fait chaque nuit
    md_reload
    echo | openssl s_client -connect 127.0.0.1:443 -servername "$name" 2>/dev/null \
        | openssl x509 -noout -subject -issuer -enddate || true
    step "Certificat en place pour $name"
}

# Une ligne du .env remplacée, la valeur lue sur l'entrée standard : rien ne passe par la ligne de commande,
# et un caractère spécial de la valeur ne compte pas pour le shell. La ligne doit exister, une fois.
env_set() {
    php -r '$k = $argv[1]; $v = stream_get_contents(STDIN);
        $t = preg_replace_callback("/^" . preg_quote($k, "/") . "=.*$/m", fn() => "$k=$v", file_get_contents(".env"), 1, $n);
        if ($n !== 1) { fwrite(STDERR, "$k introuvable dans .env : aucun changement\n"); exit(1); }
        file_put_contents(".env", $t);' "$1"
}

# Les courriels d'une instance : le relais de l'infra, avec le compte de l'ancienne production, dont l'identifiant
# et le mot de passe se lisent au clavier, le mot de passe sans s'afficher, et s'écrivent encodés dans MAILER_DSN.
# Le relais se donne à la commande : le dépôt ne le nomme pas. Pour une instance d'essai, RENVOI= écrit d'abord
# l'adresse où tout part (MAILER_DIVERT_TO), pour qu'aucun courriel ne parte ailleurs ; depuis l'ouverture au public
# (1.0.0, vm-open), la production l'a vide.
cmd_mail() {
    instance
    [[ -n ${RELAIS:-} ]] || die "Préciser RELAIS= : le relais de courrier, hôte:port"
    if [[ -n ${RENVOI:-} ]]; then
        printf '%s' "$RENVOI" | env_set MAILER_DIVERT_TO
    fi
    local user pass
    read -rp 'Identifiant du relais : ' user
    read -rsp 'Mot de passe du relais : ' pass; echo
    printf '%s\n%s\n%s' "$RELAIS" "$user" "$pass" | php -r '[$r, $u, $p] = explode("\n", stream_get_contents(STDIN), 3);
        echo "smtp://" . rawurlencode($u) . ":" . rawurlencode($p) . "@" . $r;' | env_set MAILER_DSN
    unset user pass
    # La file lit .env à son démarrage
    systemctl try-restart "bdoh-job-worker@$NOM" || true
    echo "MAILER_DSN écrit. Puis : sudo make vm-mail-test TO=…"
}

# Un courriel d'essai, par le relais : il arrive à TO, ou, tant que MAILER_DIVERT_TO est rempli, à cette adresse, et
# à TO seulement s'il est dans MAILER_ALLOWED_RECIPIENTS. Sur une instance neuve, avant la file de tâches, qui
# enverra les courriels des tâches restées en attente dans le dump : il doit arriver à MAILER_DIVERT_TO seul.
cmd_mail_test() {
    instance
    # L'expéditeur de BDOH : celui de Symfony par défaut, from@example.org, serait refusé par le relais
    console mailer:test --from=bdoh@inrae.fr "${TO:-quelquun@example.org}"
}

cmd_worker() {
    instance
    systemctl enable --now "bdoh-job-worker@$NOM"
    systemctl --no-pager status "bdoh-job-worker@$NOM" | head -5
}

cmd_backup() {
    instance
    systemctl enable --now "bdoh-backup@$NOM.timer"
    systemctl --no-pager list-timers "bdoh-backup@$NOM.timer"
}

# Une nouvelle version : un tag, jamais main. File arrêtée et base sauvegardée sous un nom à part avant
# tout changement ; pour revenir en arrière, la version précédente par la même commande, et ce dump.
cmd_update() {
    instance
    [[ -n ${V:-} ]] || die "Préciser V= : la version à installer, par exemple V=v0.3.2"
    git fetch --tags --quiet
    git rev-parse -q --verify "refs/tags/$V" > /dev/null || die "Version inconnue : $V"
    # La place, avant de rien changer : la sauvegarde (quelques Go), puis le contrôle, qui écrit en fichiers
    # temporaires plus de 20 Go pour une base de 50 (le 15 décembre 2026, une mise à jour a rempli le disque).
    # Il faut la moitié de la base, plus 5 Go.
    local need free
    need=$(( $(pg -Atc "SELECT pg_database_size('$base')") / 2 / 1024**3 + 5 ))
    free=$(df --output=avail -BG /var/lib/postgresql | tail -1 | tr -dc 0-9)
    (( free >= need )) || die "Place insuffisante : $free Go libres sur /var, $need Go nécessaires. Rien n'a changé. Supprimer d'anciennes sauvegardes de $kept, puis relancer."
    local worker=bdoh-job-worker@$NOM was_active=no
    systemctl is-active -q "$worker" && was_active=yes
    if [[ $was_active == yes ]]; then
        step "Arrêt de la file de tâches (elle reprend à la fin ; un arrêt en route la laisse arrêtée)"
        systemctl stop "$worker"
    else
        step "La file de tâches est déjà arrêtée : elle le restera"
    fi
    step "Sauvegarde de la base $base dans $kept (quelques minutes)"
    install -d -m 750 -o postgres -g postgres "$kept"
    runuser -u postgres -- pg_dump -Fc -f "$kept/$NOM-avant-$V-$(date +%F-%H%M).dump" "$base"
    step "Contrôle de la base avant les migrations (comptes et empreinte des mesures, quelques minutes)"
    controle avant
    step "Passage à $V"
    git -c advice.detachedHead=false checkout --quiet "$V"
    # Le script qui tourne est celui de la version d'avant, lu avant le checkout : la suite (construction,
    # migrations, contrôles) est celle de la version installée, relancée depuis son propre fichier. Le
    # passage de la 0.3.2 à la 0.5.0 a ainsi gardé les thèmes de la 0.3.2, que seule la 0.5.0 supprimait.
    if grep -q '^cmd_update_installed()' "$0"; then
        exec env UPDATE_WORKER="$was_active" UPDATE_SECONDS="$SECONDS" "$0" update-installed
    fi
    update_installed "$was_active"
}

cmd_update_installed() {
    instance
    [[ -n ${V:-} && -n ${UPDATE_WORKER:-} ]] || die "Étape interne de make vm-update"
    SECONDS=${UPDATE_SECONDS:-0}
    update_installed "$UPDATE_WORKER"
}

update_installed() {
    local worker=bdoh-job-worker@$NOM was_active=$1
    build
    step "Migrations"
    console doctrine:migrations:migrate
    console cache:clear
    step "Contrôle de la base après les migrations (quelques minutes)"
    controle apres
    changes
    unattended_config
    if [[ $was_active == yes ]]; then
        step "Rechargement d'Apache et reprise de la file"
        systemctl reload apache2
        systemctl start "$worker"
    else
        step "Rechargement d'Apache. La file était arrêtée avant la mise à jour : elle le reste (sudo make vm-worker pour la relancer)"
        systemctl reload apache2
    fi
    prune_kept
    step "Installée : $(git describe --tags --always), en $((SECONDS / 60)) min"
}

# Les sauvegardes d'avant une mise à jour : les trois dernières, que rien d'autre ne retire (le 15 décembre 2026,
# seize avaient rempli le disque). Seules celles que vm-update nomme ainsi : celle d'avant la fusion d'OTHU, le point
# zéro, ou une sauvegarde renommée pour la garder, restent.
prune_kept() {
    local old
    mapfile -t old < <(ls -1t "$kept/$NOM"-avant-v*.dump 2> /dev/null | tail -n +4)
    if (( ${#old[@]} )); then
        step "Sauvegardes d'avant mise à jour retirées (les trois dernières restent) :"
        rm -v -- "${old[@]}"
    fi
}

# La fusion d'OTHU dans la production (dev/plans/2026-11-13_othu-merge.md) : le dump brut d'OTHU restauré dans une
# base temporaire, son schéma renommé othu et chargé à part dans la base de production, puis dev/merge-othu/merge.sql,
# en une seule transaction. Site et file arrêtés pendant ce temps, pour que rien d'autre n'écrive dans la base ; base
# sauvegardée avant, dans un dossier que la sauvegarde de la nuit ne vide pas. Aucune chronique de la production ne doit
# changer. Une heure environ : à lancer dans tmux, une coupure du VPN arrêtant sinon tout en route.
cmd_merge_othu() {
    instance
    [[ -f ${DUMP:-} ]] || die "Préciser DUMP= : le dump brut d'OTHU, dans $sources"
    local worker=bdoh-job-worker@$NOM was_active=no tmp=bdoh_othu_fusion free
    [[ -z $(pg -Atc "SELECT 1 FROM pg_database WHERE datname = '$tmp'") ]] \
        || die "La base $tmp reste d'une fusion inachevée : sudo -u postgres dropdb $tmp, puis relancer"
    [[ -z $(pg -d "$base" -Atc "SELECT 1 FROM pg_namespace WHERE nspname = 'othu'") ]] \
        || die "Le schéma othu reste d'une fusion inachevée : sudo -u postgres psql -d $base -c 'DROP SCHEMA othu CASCADE', puis relancer"
    [[ -z $(pg -d "$base" -Atc "SELECT 1 FROM pg_namespace WHERE nspname = 'fusion_othu'") ]] \
        || die "OTHU est déjà fondu dans $base (schéma fusion_othu)"
    # Au plus fort : la base temporaire, OTHU à part dans la production, ses mesures ajoutées, leur journal et la sauvegarde
    free=$(df --output=avail -BG /var/lib/postgresql | tail -1 | tr -dc 0-9)
    (( free >= 60 )) || die "Moins de 60 Go libres pour PostgreSQL ($free Go) : la fusion en demande autant au plus fort"
    systemctl is-active -q "$worker" && was_active=yes
    step "Site et file de tâches arrêtés jusqu'à la fin (le site rouvre même en cas d'échec ; la file, seulement en cas de succès)"
    trap 'rm -f /var/lib/postgresql/othu.dump; systemctl start apache2' EXIT
    systemctl stop apache2 "$worker"
    step "Sauvegarde de la base $base dans $kept (quelques minutes)"
    install -d -m 750 -o postgres -g postgres "$kept"
    runuser -u postgres -- pg_dump -Fc -f "$kept/$NOM-avant-fusion-othu-$(date +%F-%H%M).dump" "$base"
    step "Contrôle de la base avant la fusion (quelques minutes)"
    controle avant
    step "Restauration de $(basename "$DUMP") dans une base temporaire"
    runuser -u postgres -- createdb -T template0 -E UTF8 --locale=en_US.UTF-8 "$tmp"
    install -o postgres -m 600 "$DUMP" /var/lib/postgresql/othu.dump
    # Sans index ni contraintes (post-data) : la fusion ne fait que lire ces tables
    runuser -u postgres -- pg_restore -d "$tmp" --no-owner --no-privileges --section=pre-data --section=data \
        -j 4 /var/lib/postgresql/othu.dump
    pg -d "$tmp" -qc 'ALTER SCHEMA bdoh RENAME TO othu'
    step "Chargement d'OTHU dans $base, à part (schéma othu)"
    runuser -u postgres -- pg_dump -n othu --section=pre-data --section=data "$tmp" | pg -d "$base" -q
    runuser -u postgres -- dropdb "$tmp"
    step "Fusion (une seule transaction : une erreur, et aucune donnée n'a changé)"
    if ! pg -d "$base" < dev/merge-othu/merge.sql; then
        if [[ -n $(pg -d "$base" -Atc "SELECT 1 FROM pg_namespace WHERE nspname = 'fusion_othu'") ]]; then
            die "La fusion est validée (schéma fusion_othu), seule sa fin a échoué : lire l'erreur. La file reste arrêtée."
        fi
        pg -d "$base" -qc 'DROP SCHEMA IF EXISTS othu CASCADE'
        die "Fusion arrêtée : aucune donnée n'a changé dans $base (les compteurs d'identifiants ont avancé, sans effet). La file reste arrêtée."
    fi
    step "Contrôle de la base après la fusion (quelques minutes)"
    controle apres
    echo "--- inspect.sql, avant et après (les lignes d'OTHU s'ajoutent aux comptes) :"
    diff "/root/inspect-$NOM-avant.txt" "/root/inspect-$NOM-apres.txt" || true
    local changed
    # Le même ordre pour sort et comm, celui des octets : selon la langue du système, ils ne rangeaient pas pareil, et
    # comm s'arrêtait sur une erreur (fusion du 13 novembre sur la VM)
    changed=$(LC_ALL=C comm -23 <(LC_ALL=C sort "/root/fingerprint-$NOM-avant.txt") <(LC_ALL=C sort "/root/fingerprint-$NOM-apres.txt") | cut -d'|' -f1-2)
    echo "--- empreinte des mesures, chroniques de la production changées (attendu : aucune) :"
    echo "${changed:-aucune}"
    console cache:clear
    [[ $was_active == yes ]] && systemctl start "$worker"
    step "OTHU est un observatoire de la production, en $((SECONDS / 60)) min ; le site rouvre"
}

# Le retour arrière de la fusion, tant que personne n'a écrit sur OTHU (un export n'y écrit rien) et que rien dans la
# production ne cite ce qu'elle a ajouté ; sinon il le dit sans rien changer, et le retour se fait par la sauvegarde
# d'avant la fusion, dans $kept. Une sauvegarde d'abord, là aussi.
cmd_unmerge_othu() {
    instance
    local worker=bdoh-job-worker@$NOM was_active=no
    systemctl is-active -q "$worker" && was_active=yes
    trap 'systemctl start apache2' EXIT
    systemctl stop apache2 "$worker"
    step "Sauvegarde de la base $base dans $kept (quelques minutes)"
    install -d -m 750 -o postgres -g postgres "$kept"
    runuser -u postgres -- pg_dump -Fc -f "$kept/$NOM-avant-retrait-othu-$(date +%F-%H%M).dump" "$base"
    step "Retrait d'OTHU (une seule transaction)"
    pg -d "$base" < dev/merge-othu/unmerge.sql || die "Retour arrière arrêté : rien n'a changé. La file reste arrêtée."
    console cache:clear
    [[ $was_active == yes ]] && systemctl start "$worker"
    step "OTHU est retiré de la production ; le site rouvre"
}

# Les observatoires masqués à tous sauf à leurs membres (HIDDEN_OBSERVATORIES, Security/HiddenObservatoires.php) :
# OTHU, le temps de sa décision (Lou, 2026-12-12). OBS= les démasque tous. Le site
# lit .env à chaque requête : rien à relancer.
cmd_hidden() {
    instance
    [[ -v OBS ]] || die "Préciser OBS= : les slugs des observatoires à masquer, séparés par des virgules (OBS= pour aucun)"
    [[ $OBS =~ ^[A-Z0-9_,-]*$ ]] || die "OBS= : des slugs en majuscules, séparés par des virgules, comme OTHU"
    grep -q '^HIDDEN_OBSERVATORIES=' .env || echo 'HIDDEN_OBSERVATORIES=' >> .env
    printf '%s' "$OBS" | env_set HIDDEN_OBSERVATORIES
    echo "Observatoires masqués : ${OBS:-aucun}"
}

# L'ouverture au public, une fois, la 1.0.0 installée et vm-apache passé, qui retire le mot de passe d'accès : les
# courriels partent à leurs vrais destinataires (MAILER_DIVERT_TO et MAILER_ALLOWED_RECIPIENTS vidés, la file relancée
# pour relire .env), et le compteur des consultations, qui a compté les essais, repart de zéro : la page d'une chronique
# dit "depuis" sa première date. Un renvoi déjà vide veut dire que c'est fait : rien n'est refait, et surtout pas le
# compteur.
cmd_open() {
    instance
    grep -q '<Location />' "/etc/apache2/sites-available/bdoh-$NOM.conf" \
        && die "Le site demande encore le mot de passe des essais : sudo make vm-apache d'abord, avec la 1.0.0"
    grep -q '^MAILER_DIVERT_TO=.' .env \
        || die "MAILER_DIVERT_TO est déjà vide : l'ouverture est faite, rien n'est refait"
    printf '' | env_set MAILER_ALLOWED_RECIPIENTS
    printf '' | env_set MAILER_DIVERT_TO
    systemctl try-restart "bdoh-job-worker@$NOM"
    runuser -u postgres -- psql -d "$base" -qc 'TRUNCATE bdoh.series_views'
    rm -f "/etc/apache2/bdoh-$NOM.htpasswd"
    step "BDOH ouvert au public : les courriels partent à leurs destinataires, le compteur des consultations part de zéro"
}

cmd_status() {
    instance
    echo "Version : $(git describe --tags --always)"
    systemctl is-active postgresql@18-main apache2 "anubis@bdoh-$NOM" "bdoh-job-worker@$NOM" || true
    curl -sk -o /dev/null -w "Accueil : %{http_code} (200 : en ligne)\n" "https://127.0.0.1:$port/"
    echo "Place libre sur /var : $(df --output=avail -BG /var | tail -1 | tr -dc 0-9) Go, sauvegardes d'avant mise à jour : $(du -s -BG "$kept" 2> /dev/null | cut -f1 | tr -dc 0-9) Go"
    # La sauvegarde de la nuit : une qui échoue ne prévient personne d'autre
    local last
    last=$(ls -1t "$backups/$NOM"-*.dump 2> /dev/null | head -1 || true)
    if [[ -n $last ]]; then
        echo "Dernière sauvegarde de la nuit : $(basename "$last") ($(du -h "$last" | cut -f1))"
    else
        echo "Dernière sauvegarde de la nuit : aucune"
    fi
    if systemctl is-failed -q "bdoh-backup@$NOM.service"; then
        echo "La dernière sauvegarde de la nuit a échoué : journalctl -u bdoh-backup@$NOM"
    fi
    if [[ -f /var/run/reboot-required ]]; then
        echo "Redémarrage demandé par Ubuntu, pour : $(sort -u /var/run/reboot-required.pkgs 2> /dev/null | tr '\n' ' ')"
    else
        echo "Redémarrage : aucun demandé"
    fi
}

# L'activité du site sur quinze jours, lue dans les journaux d'Apache : rien n'est écrit, aucune adresse IP ne
# s'affiche (dev/plans/2026-12-18_activity.md). WATCH=1 la rafraîchit toutes les 30 s. -B : pas de cache Python
# laissé dans le clone.
cmd_activity() {
    instance
    python3 -B dev/activity/activity.py --logs "/var/log/apache2/bdoh-$NOM" --host "$(site_name)" \
        --bots src/Irstea/BdohConsultBundle/Resources/counter-bots/counter_bots.txt ${WATCH:+--watch}
}

[[ $(id -u) == 0 ]] || die "En root : sudo make vm-…"
[[ $# -eq 1 && $(type -t "cmd_${1//-/_}") == function ]] || die "Étapes : deps env build db anubis apache certificate mail mail-test worker backup update merge-othu unmerge-othu hidden open status activity"
"cmd_${1//-/_}"; exit
