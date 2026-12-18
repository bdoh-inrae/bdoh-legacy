# Commandes du projet ; `make` seul les liste.
# SERVER choisit le serveur de base : reference (PostgreSQL 11, comme la production, par défaut) ou
# new (PostgreSQL 18, les paquets d'Ubuntu 26.04, celui du nouveau BDOH).

OUT ?= ../bdoh_reference
DUMP ?= $(OUT)/bdoh-205-2026-10-21-anon.dump
BASE ?= bdoh
export SERVER ?= reference

# Lus par les fichiers compose et les scripts de dev/reference/.
export REFERENCE_DIR := $(abspath $(OUT))
export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)
REFERENCE = docker compose -f dev/reference/compose.yaml
NEW = docker compose -f compose.yaml
# Composer a besoin du réseau : il tourne dans un conteneur jetable, hors du réseau interne.
COMPOSER = docker run --rm --user $(HOST_UID):$(HOST_GID) -e HOME=/tmp -v $(CURDIR):/var/www/bdoh bdoh-app composer
NPM = docker run --rm --user $(HOST_UID):$(HOST_GID) -e HOME=/tmp -v $(CURDIR):/var/www/bdoh bdoh-app npm
# Encore 0.15 (webpack 3) de l'ancien BDOH, sous le Node 22 d'Ubuntu 26.04 : il lui faut les algorithmes
# de hachage qu'OpenSSL 3 range à part (dev/decisions.md, « JavaScript compilé comme l'ancien »).
ENCORE = docker run --rm --network none --user $(HOST_UID):$(HOST_GID) -e HOME=/tmp -e NODE_OPTIONS=--openssl-legacy-provider \
	-v $(CURDIR):/var/www/bdoh bdoh-app node_modules/.bin/encore
DB_CONTAINER = $(if $(filter new,$(SERVER)),bdoh-db,bdoh-reference-db)

.PHONY: help app-install assets start stop composer phpstan browser-check anonymize db db-small inspect fingerprint migrate reference-app reference-start reference-stop reference-base reference-17-start mail-start worker-start test-kit test-contacts vm-deps vm-env vm-build vm-db vm-anubis vm-apache vm-certificate vm-mail vm-mail-test vm-worker vm-backup vm-update vm-merge-othu vm-unmerge-othu vm-hidden vm-open vm-status merge-othu release

help: ## Liste les commandes
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-19s %s\n", $$1, $$2}'

app-install: ## Installe le nouveau BDOH : image, dépendances, .env copié de .env.example
	$(NEW) build app
	test -f .env || cp .env.example .env
	$(COMPOSER) install --no-interaction
	mkdir -p public/css/themes public/uploads
	$(MAKE) assets

assets: ## Compile le JavaScript et les feuilles de style dans public/assets
	$(NPM) ci --no-audit --no-fund
	mkdir -p public/assets
	$(ENCORE) production

start: ## Lance le nouveau BDOH : http://172.30.26.10/
	$(NEW) up -d --wait db app

stop: ## Arrête le nouveau BDOH
	$(NEW) --profile worker --profile mail --profile pg17 stop

worker-start: ## Lance la file de tâches du nouveau BDOH, sur la base qu'il lit
	$(NEW) --profile worker up -d worker

composer: ## Lance Composer pour le nouveau BDOH : make composer ARGS="require un/paquet"
	$(COMPOSER) $(ARGS)

phpstan: ## Analyse statique du nouveau BDOH
	docker exec bdoh-app php -d memory_limit=-1 vendor/bin/phpstan analyse --no-progress

browser-check: mail-start ## Essaie l'interface dans un navigateur (.python_env, dev/browser/README.md) : make browser-check [ARGS="--only TEXTE"]
	.python_env/bin/python dev/browser/check.py $(ARGS)

test-kit: ## Prépare les tableurs et les messages des essais, par observatoire : make test-kit [ARGS="--site … --deadline …"]
	.python_env/bin/python dev/test-kit/kit.py $(ARGS)

test-contacts: ## Trie les contacts des observatoires, sur un dump brut (Lou) : make test-contacts SOURCE=chemin/du.dump
	@test -n "$(SOURCE)" || { echo "Indiquer le dump : make test-contacts SOURCE=chemin/du.dump"; exit 1; }
	python3 -B dev/test-kit/contacts.py "$(SOURCE)"

anonymize: ## Anonymise un dump de production : make anonymize SOURCE=chemin/du.dump [OUT=dossier]
	@test -n "$(SOURCE)" || { echo "Indiquer le dump : make anonymize SOURCE=chemin/du.dump"; exit 1; }
	dev/anonymize/anonymize.sh "$(SOURCE)" "$(OUT)"

db: ## Restaure un dump anonymisé : make db [DUMP=… BASE=… SERVER=…]
	dev/reference/restore-db.sh "$(DUMP)" "$(BASE)"

migrate: ## Applique les migrations du nouveau BDOH à une base de son serveur : make migrate BASE=…
	docker exec -e DATABASE_URL="postgresql://bdoh@db:5432/$(BASE)?serverVersion=18&charset=utf8" bdoh-app php bin/console doctrine:migrations:migrate --no-interaction --env=prod

db-small: ## Tire de la base bdoh la base de travail réduite bdoh_small (mesures de 2024) [SERVER=…]
	dev/reference/small-db.sh

inspect: ## Contrôles d'intégrité d'une base, en comptes : make inspect [BASE=… SERVER=…]
	@docker exec -i $(DB_CONTAINER) psql -U postgres -d "$(BASE)" -v ON_ERROR_STOP=1 -At -F '|' -q < dev/reference/inspect.sql | grep '|' | column -t -s '|'

merge-othu: ## Fond OTHU dans une base du nouveau serveur, pour éprouver la fusion : make merge-othu BASE=… [OTHU=base ou dump anonymisé]
	dev/merge-othu/merge.sh "$(BASE)" "$(or $(OTHU),$(OUT)/bdoh-othu-2026-10-21-anon.dump)"

fingerprint: ## Empreinte au bit près d'une base, sans aucune valeur : make fingerprint [BASE=… SERVER=…] > fichier
	@docker exec -i $(DB_CONTAINER) psql -U postgres -d "$(BASE)" -v ON_ERROR_STOP=1 -At -F ';' -q < dev/reference/fingerprint.sql

reference-app: ## Installe l'ancien BDOH, au commit en production, à côté des dumps (app/)
	dev/reference/install-app.sh

reference-start: ## Lance la référence (base, pages, file de tâches) : http://172.30.25.10/
	$(REFERENCE) up -d --wait

reference-stop: ## Arrête la référence
	$(REFERENCE) stop

reference-base: ## Branche la référence sur une autre base : make reference-base BASE=bdoh_small
	dev/reference/use-base.sh "$(BASE)"

reference-17-start: ## L'ancien code sur le serveur du nouveau BDOH : http://172.30.26.17/
	test -d $(REFERENCE_DIR)/app-17 || cp -a $(REFERENCE_DIR)/app $(REFERENCE_DIR)/app-17
	$(NEW) --profile pg17 up -d reference-app-17

mail-start: ## Retient les courriels du développement, ancien et nouveau : http://172.30.26.25:8025/
	$(NEW) --profile mail up -d mailpit

# La page GitHub d'une version, une fois son tag poussé : sans elle, l'accueil du dépôt montre une version ancienne.
release: ## Page GitHub d'une version taguée et poussée, notes tirées de CHANGELOG.md : make release V=vX.Y.Z
	@test -n "$(V)" || { echo 'make release V=vX.Y.Z'; exit 1; }
	@v='$(patsubst v%,%,$(V))'; \
	notes=$$(awk -v v="$$v" '/^## /{p = index($$0, "## " v " ") == 1; next} p' CHANGELOG.md); \
	test -n "$$notes" || { echo "Aucune section $$v dans CHANGELOG.md"; exit 1; }; \
	printf '%s\n' "$$notes" | gh release create "v$$v" --verify-tag --title "$$v" --notes-file - --latest

# --- Sur la VM, en root, dans le dossier de l'instance (/var/www/bdoh-prod, un clone
# du dépôt) : sudo make vm-…. L'ordre et ce qu'il faut regarder entre deux : dev/deploy/README.md.
VM = config/deploy/vm.sh

vm-deps: ## VM, une fois : paquets d'Ubuntu 26.04, réglages de PostgreSQL et d'Apache, services
	$(VM) deps

vm-env: ## VM : .env et rôle PostgreSQL d'une instance : sudo make vm-env ADRESSE=…
	NOM=$(NOM) ADRESSE=$(ADRESSE) $(VM) env

vm-build: ## VM : bibliothèques PHP et JavaScript compilé : sudo make vm-build
	NOM=$(NOM) $(VM) build

vm-db: ## VM : restaure le dump brut, migrations et contrôles : sudo make vm-db DUMP=…
	NOM=$(NOM) DUMP=$(DUMP) $(VM) db

vm-anubis: ## VM : Anubis devant le site, qui écarte les robots d'IA, avant vm-apache : sudo make vm-anubis
	NOM=$(NOM) $(VM) anubis

vm-apache: ## VM : le site, derrière Anubis et le mot de passe des essais : sudo make vm-apache
	NOM=$(NOM) $(VM) apache

vm-certificate: ## VM : le certificat du nom public (Let's Encrypt, mod_md), une fois le port 443 ouvert à Internet : sudo make vm-certificate
	NOM=$(NOM) $(VM) certificate

vm-mail: ## VM : le relais des courriels (RENVOI= pour une instance d'essai) : sudo make vm-mail RELAIS=hôte:port
	NOM=$(NOM) RELAIS=$(RELAIS) RENVOI=$(RENVOI) $(VM) mail

vm-mail-test: ## VM : un courriel d'essai, par le relais : sudo make vm-mail-test TO=…
	NOM=$(NOM) TO=$(TO) $(VM) mail-test

vm-worker: ## VM : lance la file de tâches : sudo make vm-worker
	NOM=$(NOM) $(VM) worker

vm-backup: ## VM : la sauvegarde quotidienne : sudo make vm-backup
	NOM=$(NOM) $(VM) backup

vm-update: ## VM : installe une version, base sauvegardée avant : sudo make vm-update V=vX.Y.Z
	NOM=$(NOM) V=$(V) $(VM) update

vm-merge-othu: ## VM : fond OTHU dans la production, base sauvegardée avant : sudo make vm-merge-othu DUMP=…
	NOM=$(NOM) DUMP=$(DUMP) $(VM) merge-othu

vm-unmerge-othu: ## VM : retire OTHU de la production, tant que personne n'y a écrit : sudo make vm-unmerge-othu
	NOM=$(NOM) $(VM) unmerge-othu

vm-hidden: ## VM : masque des observatoires à qui n'en est pas membre : sudo make vm-hidden OBS=OTHU (OBS= pour aucun)
	# OBS= donné vide démasque tout ; OBS absent est refusé, pour ne rien démasquer par oubli
	NOM=$(NOM) $(if $(filter undefined,$(origin OBS)),,OBS=$(OBS)) $(VM) hidden

vm-open: ## VM, une fois, à l'ouverture au public (1.0.0) : courriels à leurs destinataires, compteur des consultations vidé : sudo make vm-open
	NOM=$(NOM) $(VM) open

vm-status: ## VM : version installée, services, réponse du site : sudo make vm-status
	NOM=$(NOM) $(VM) status

vm-activity: ## VM : l'activité du site, lue dans les journaux d'Apache : sudo make vm-activity (WATCH=1 : toutes les 30 s)
	NOM=$(NOM) WATCH=$(WATCH) $(VM) activity
