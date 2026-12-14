"""Des parcours de bout en bout, comme les ferait quelqu'un : chaque étape clique, puis vérifie ce que l'écran montre,
et, quand c'est là que la vérité se trouve, ce que la base ou le courriel en ont gardé. check.py les joue."""

import re
import time
import zipfile

import compare as c


def visible(page, selector, timeout=20000):
    page.locator(selector).first.wait_for(state='visible', timeout=timeout)


# Le menu du compte, sous son nom (Lou, 2026-11-13) : son ouverture, puis la déconnexion qu'il porte
ACCOUNT = '#userbar .account > .dropdown-toggle'


def log_out(page):
    page.locator(ACCOUNT).click()
    with page.expect_navigation(wait_until='networkidle'):
        page.locator('#userbar .account a[href*="/logout"]').click()


def submit(page, scope='form', wait='networkidle'):
    """Envoie un formulaire et attend la page qui suit. Une page qui attend un code interroge le serveur toutes les
    2,5 secondes : l'attendre jusqu'à « load », pas « networkidle »."""
    with page.expect_navigation(wait_until=wait, timeout=120000):
        page.locator(f'{scope} input[type=submit], {scope} button[type=submit]').first.click()


def notice(page):
    """Les messages affichés par toastr, ou le texte des alertes."""
    page.wait_for_timeout(300)
    toasts = page.locator('#toast-container').all_inner_texts()
    return ' '.join(toasts + page.locator('.alert').all_inner_texts())


class Trip:
    """Ce dont les parcours ont besoin : la base, la file de tâches, les courriels et de quoi ouvrir une session."""

    def __init__(self, base, site, slug, console, new_session, one, out):
        self.base, self.site, self.slug, self.console = base, site, slug, console
        self.new_session, self.one, self.out = new_session, one, out

    def rows(self, sql):
        return c.query(self.base, sql, c.NEW_SERVER)

    def drain(self):
        c.drain(self.console, 'bdoh:jobs:run', self.base)

    def follow_mailed_link(self, page, email):
        """Le lien du dernier courriel reçu par une adresse, ouvert dans le navigateur qui a demandé la connexion, le seul
        où il vaut (Security/EmailLogin.php), puis « Continuer ici », vers la page où revenir."""
        link = re.sub(r'^https?://[^/]+', self.site, c.mailed_link(email))
        page.goto(link, wait_until='load')
        assert 'Connexion réussie' in page.locator('h1').inner_text(), f"le lien n'a pas connecté : {page.locator('h1').inner_text()}"
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('.account-box a.btn-primary').click()


def waiting_for_code(page, email):
    """La page qui attend le code d'une demande : le champ du code, et l'adresse où sont partis le lien et le code."""
    assert page.locator('[data-login-wait] [name=code]').is_visible(), f'la page n’attend pas de code : {page.url}'
    text = page.locator('[data-login-wait]').inner_text().lower()
    assert email.lower() in text, f'l’adresse n’est pas dite : {text[:200]}'


def type_mailed_code(page, email):
    """Le code du dernier courriel reçu par une adresse, tapé dans la page qui l'attend."""
    page.locator('[data-login-wait] [name=code]').fill(c.mailed_code(email))
    with page.expect_navigation(wait_until='networkidle'):
        page.locator('.login-code-form button[type=submit]').click()


# --- Un nouveau compte -----------------------------------------------------------------------------------

def new_account(trip):
    """S'inscrire, se tromper, recevoir son lien, se connecter, se reconnecter, demander un accès."""
    s = trip.new_session('nouveau compte')
    slug = trip.slug
    email = f'parcours-{int(time.time())}@example.invalid'
    field = lambda page, name: page.locator(f'[name$="[{name}]"]').first

    # Ni téléphone ni adresse depuis le 19 novembre (dev/plans/2026-11-16_reopening.md, point 4) : le refus vient d'une
    # adresse déjà prise, que le serveur seul peut voir
    def fill_form(page, address):
        field(page, 'email').fill(address)
        field(page, 'prenom').fill('Camille')
        field(page, 'nom').fill('Parcours')
        field(page, 'organisme').fill('INRAE')
        field(page, 'categorie').select_option(index=1)

    def refused_then_created(page):
        fill_form(page, trip.one('SELECT email FROM utilisateur ORDER BY id LIMIT 1'))
        submit(page)
        assert 'user/new' in page.url and page.locator('.has-error, .help-block, .form-error').count() > 0, "l'adresse déjà prise passe"
        fill_form(page, email)
        submit(page, wait='load')
        assert '/login' in page.url, f'pas de renvoi à la connexion : {page.url}'
        waiting_for_code(page, email)
        assert trip.one(f"SELECT count(*) FROM utilisateur WHERE email = '{email}'") == '1', 'compte absent de la base'

    s.step('inscription : refusée, corrigée, créée', f'/{slug}/user/new', refused_then_created)

    def first_link(page):
        trip.follow_mailed_link(page, email)
        visible(page, ACCOUNT)
        assert trip.one(f"SELECT derniereconnection IS NOT NULL FROM utilisateur WHERE email = '{email}'") == 't', 'dernière connexion non notée'
        assert trip.one(f"SELECT confirmationtoken IS NULL OR confirmationtoken = '' FROM utilisateur WHERE email = '{email}'") == 't', 'adresse non confirmée'

    s.step('le lien du courriel connecte', None, first_link)

    # Le lien déjà servi, ouvert dans un autre navigateur : il ne vaut que dans celui de la demande, et une seule fois
    def link_only_once(page):
        link = re.sub(r'^https?://[^/]+', trip.site, c.mailed_link(email))
        other = trip.new_session('nouveau compte, autre navigateur')
        other.page.goto(link, wait_until='networkidle')
        assert "ne s'ouvre pas ici" in other.page.locator('h1').inner_text(), 'le lien ne dit pas qu’il ne vaut pas ici'
        assert other.page.locator('a[href*="/logout"]').count() == 0, 'le lien a servi deux fois'
        other.context.close()

    s.step('le même lien ne sert ni deux fois ni ailleurs', None, link_only_once)

    def edit_account(page):
        field(page, 'organisme').fill('INRAE, RiverLy')
        submit(page)
        assert trip.one(f"SELECT organisme FROM utilisateur WHERE email = '{email}'") == 'INRAE, RiverLy', 'organisme non enregistré'

    s.step('modifier son compte', f'/{slug}/user/edit', edit_account)

    def change_address(page):
        """Une nouvelle adresse ne s'écrit qu'une fois son code tapé, sans déconnecter : une faute de frappe ne ferme plus
        le compte (Lou, 2026-12-14). Puis le retour à la première, pour les étapes suivantes."""
        stored = lambda: trip.one(f"SELECT email FROM utilisateur WHERE email IN ('{email}', '{changed}')")
        changed = email.replace('@', '-nouvelle@')
        for old, new in ((email, changed), (changed, email)):
            field(page, 'email').fill(new)
            submit(page, wait='load')
            waiting_for_code(page, new)
            assert stored() == old, f'adresse changée avant sa confirmation : {stored()}'
            type_mailed_code(page, new)
            assert stored() == new, f'adresse non changée par le code : {stored()}'
            assert page.locator(ACCOUNT).count() == 1, 'le changement d’adresse a déconnecté'

    s.step('changer d’adresse, confirmée par son code', f'/{slug}/user/edit', change_address)

    def ask_access(page):
        before = trip.one(f"""SELECT count(*) FROM besoin b JOIN utilisateur u ON u.id = b.utilisateur_id WHERE u.email = '{email}'""")
        form = page.locator('form[action*="besoin"]')
        for name in ('parametres', 'stations'):
            form.locator(f'select[name*="[{name}]"]').first.select_option(index=0)
        form.locator('input[name$="[duree]"]').fill('12')
        form.locator('textarea[name$="[details]"]').fill('Parcours d’essai')
        page.locator('#checkboxbesoinid').check()
        submit(page, 'form[action*="besoin"]')
        after = trip.one(f"""SELECT count(*) FROM besoin b JOIN utilisateur u ON u.id = b.utilisateur_id WHERE u.email = '{email}'""")
        assert int(after) == int(before) + 1, f'demande non enregistrée : {notice(page)[:200]}'

    s.step('demander un accès aux données fermées', f'/{slug}/besoin/new', ask_access)

    def out_and_back(page):
        log_out(page)
        assert page.locator('a[href*="/logout"]').count() == 0, 'toujours connecté'
        page.goto(f'{trip.site}/{slug}/login', wait_until='networkidle')
        page.locator('#email').fill(email.upper())  # une adresse saisie autrement retrouve son compte
        submit(page, wait='load')
        waiting_for_code(page, email)
        type_mailed_code(page, email)
        visible(page, ACCOUNT)

    s.step('se déconnecter, se reconnecter par le code', None, out_and_back)
    return email, s


# --- Le droit sur une chronique cachée -------------------------------------------------------------------

def closed_series(trip, email, user):
    """Un gestionnaire donne un droit sur une chronique cachée, le compte l'exporte, le droit est retiré."""
    row = trip.rows("""SELECT o.slug, st.code, ch.code, ch.id FROM chronique ch JOIN station st ON st.id = ch.station_id
        JOIN stations_sites ss ON ss.station_id = st.id JOIN siteexperimental si ON si.id = ss.site_id
        JOIN observatoire o ON o.id = si.observatoire_id
        WHERE NOT ch.estvisible AND ch.dtype = 'continue' AND ch.nbmesures BETWEEN 1 AND 20000
        ORDER BY ch.nbmesures DESC, ch.id LIMIT 1""")
    if not row:
        return
    slug, station, code, cid = row[0]
    page_path = f'/{slug}/{station}/{code}'
    manager = trip.one(f"""SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
        WHERE o.slug = '{slug}' AND r.valeur = 'gestionnaire' AND u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""")
    boss = trip.new_session('gestionnaire de la chronique cachée')
    boss.step('connexion', None, lambda page: trip.follow_console_link(page, manager, slug))

    def refused(page):
        response = page.goto(trip.site + page_path, wait_until='networkidle')
        assert response.status == 403, f'statut {response.status}'
        user.problems.clear()

    user.step('sans droit, chronique cachée refusée', None, refused)

    def set_right(page, granted):
        select = page.locator('#form_utilisateurChronique')
        select.evaluate("""(e, a) => { for (const o of e.options) { if (o.value === a.id) { o.selected = a.granted } }
                                       e.dispatchEvent(new Event('change', {bubbles: true})) }""", {'id': cid, 'granted': granted})
        submit(page, 'form[action*="/right/"]')

    right_page = f'/{slug}/user/right/{email}'
    boss.step('donner le droit sur la chronique', right_page, lambda page: set_right(page, True))

    def export_with_terms(page):
        page.goto(trip.site + page_path, wait_until='networkidle')
        page.locator('[data-target^="#export-"]').first.click()
        visible(page, '.modal.in [name=exportFormat]')
        terms = page.locator('.modal.in [name=termsOfUses]')
        assert terms.count() == 1, 'pas de conditions à cocher'
        before = len(c.mail_messages())
        terms.check()
        page.locator('.modal.in .set-min').first.click()
        page.locator('.modal.in .set-max').nth(1).click()
        with page.expect_navigation(wait_until='networkidle', timeout=120000):
            page.locator('.modal.in input[type=submit]').click()
        trip.drain()
        found = None
        for _ in range(40):
            for summary in c.mail_messages():
                if any(to['Address'] == email for to in summary['To']) and 'xport' in summary['Subject']:
                    found = summary
                    break
            if found:
                break
            time.sleep(0.25)
        assert found, f'pas de courriel d’export ({before} avant)'
        message = c.last_mail(email)
        link = re.search(r'https?://[^\s"<]+/mesure/export/\d+/\w+/file', message['HTML'] or message['Text'])
        assert link, 'pas de lien dans le courriel'
        link = re.sub(r'^https?://[^/]+', trip.site, link[0])
        saved = trip.out / 'export-chronique-cachee.zip'
        # Le navigateur note un téléchargement comme une navigation abandonnée : seules les erreurs qu'il ajoute s'effacent
        known = len(user.problems)
        with page.expect_download() as download:
            page.evaluate('url => { window.location = url }', link)
        download.value.save_as(saved)
        del user.problems[known:]
        names = zipfile.ZipFile(saved).namelist()
        assert any('ConditionsGeneralesUtilisation' in n for n in names), f'pas de conditions : {names}'
        assert not any('Licence-Ouverte' in n for n in names), f'licence ouverte sur une chronique cachée : {names}'
        user.link = link

    user.step('avec le droit : la voir, cocher, exporter, recevoir le fichier', None, export_with_terms)
    boss.step('retirer le droit', right_page, lambda page: set_right(page, False))

    def refused_again(page):
        response = page.goto(trip.site + page_path, wait_until='networkidle')
        assert response.status == 403, f'statut {response.status}'
        assert user.link, 'le lien de l’archive n’a pas été reçu'
        response = page.request.get(user.link)
        assert response.status == 403, f'le lien de l’archive répond {response.status}'
        user.problems.clear()

    user.step('droit retiré : la chronique et le lien refusés', None, refused_again)
    boss.context.close()


# --- Les favoris d'un compte ------------------------------------------------------------------------------

def favorites(trip, email, user):
    """Un compte met deux chroniques en favori, l'une sur sa page, l'autre dans la liste de sa station ; les retrouve
    dans « Mes favoris », pose une étiquette qui coche son groupe, exporte les deux d'un coup, puis les retire
    (dev/plans/2026-11-12_favorites.md)."""
    rows = trip.rows(f"""SELECT st.code, ch.code, ch.id FROM chronique ch JOIN station st ON st.id = ch.station_id
        JOIN stations_sites ss ON ss.station_id = st.id JOIN siteexperimental si ON si.id = ss.site_id
        JOIN observatoire o ON o.id = si.observatoire_id
        WHERE o.slug = '{trip.slug}' AND ch.estvisible AND ch.dtype = 'continue' AND ch.nbmesures BETWEEN 1 AND 20000
          AND st.id IN (SELECT station_id FROM chronique WHERE estvisible AND dtype = 'continue' AND nbmesures BETWEEN 1 AND 20000
                         GROUP BY station_id HAVING count(*) >= 2)
        ORDER BY st.id, ch.id LIMIT 2""")
    if len(rows) < 2:
        return
    (station, first, first_id), (_, second, second_id) = rows
    slug = trip.slug
    starred = lambda: {int(r[0]) for r in trip.rows(f"""SELECT f.chronique_id FROM favorite f
        JOIN utilisateur u ON u.id = f.utilisateur_id WHERE u.email = '{email}'""")}

    def star_twice(page):
        page.goto(f'{trip.site}/{slug}/{station}/{first}', wait_until='networkidle')
        page.locator(f'button[data-favorite$="/favorites/{first_id}"]').first.click()
        visible(page, f'button.favorite-star.on[data-favorite$="/favorites/{first_id}"]')
        page.goto(f'{trip.site}/{slug}/station/{station}', wait_until='networkidle')
        page.locator(f'button[data-favorite$="/favorites/{second_id}"]').first.click()
        visible(page, f'button.favorite-star.on[data-favorite$="/favorites/{second_id}"]')
        assert starred() == {int(first_id), int(second_id)}, f'favoris en base : {starred()}'

    user.step('favoris : une étoile sur la page d’une chronique, une dans la liste de sa station', None, star_twice)

    def label_group(page):
        boxes = page.locator('#favorites-form input[name="favorites[]"]')
        assert boxes.count() == 2, f'{boxes.count()} favoris sur la page'
        page.locator(f'#favorites-form input[data-chronique="{first_id}"]').check()
        page.locator('#favorites-label-name').fill('parcours')
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('#favorites-form button[value=addLabel]').click()
        page.locator('[data-favorite-label="parcours"]').click()
        checked = page.locator('#favorites-form input[name="favorites[]"]:checked')
        assert checked.count() == 1 and checked.get_attribute('data-chronique') == first_id, 'l’étiquette ne coche pas son groupe'

    user.step('favoris : la page, une étiquette qui coche son groupe', '/favorites', label_group)

    def export_both(page):
        page.locator('[data-favorite-check-all]').first.click()
        page.locator('[data-favorites-export]').first.click()
        visible(page, '.modal.in [name=exportFormat]')
        chosen = page.locator('.modal.in select[name="chroniques[]"] option:checked')
        assert chosen.count() == 2, f'{chosen.count()} chroniques dans la fenêtre'
        page.locator('.modal.in .set-min').first.click()
        page.locator('.modal.in .set-max').nth(1).click()
        with page.expect_navigation(wait_until='networkidle', timeout=120000):
            page.locator('.modal.in input[type=submit]').click()
        assert page.url.endswith('/favorites'), f'retour à {page.url}'
        trip.drain()
        message = None
        for _ in range(40):
            message = next((m for m in c.mail_messages() if any(to['Address'] == email for to in m['To'])
                            and 'xport' in m['Subject']), None)
            if message:
                break
            time.sleep(0.25)
        assert message, 'pas de courriel d’export'
        full = c.last_mail(email)
        link = re.search(r'https?://[^\s"<]+/mesure/export/\d+/\w+/file', full['HTML'] or full['Text'])
        assert link, 'pas de lien dans le courriel'
        saved = trip.out / 'export-favoris.zip'
        # Le navigateur note un téléchargement comme une navigation abandonnée : seules les erreurs qu'il ajoute s'effacent
        known = len(user.problems)
        with page.expect_download() as download:
            page.evaluate('url => { window.location = url }', re.sub(r'^https?://[^/]+', trip.site, link[0]))
        download.value.save_as(saved)
        del user.problems[known:]
        # Le CSV est le format par défaut de la fenêtre (Lou, 2026-11-16) : un fichier par chronique
        names = [n for n in zipfile.ZipFile(saved).namelist() if n.endswith('.csv') and station in n]
        assert len(names) == 2, f'fichiers de mesures : {names}'

    user.step('favoris : exporter les deux d’un coup, recevoir le fichier', None, export_both)

    def remove_all(page):
        page.locator('[data-favorite-check-all]').first.click()
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('#favorites-form button[value=remove]').click()
        assert not starred(), f'favoris restés : {starred()}'
        assert page.locator('#favorites-form').count() == 0, 'la page montre encore des favoris'

    user.step('favoris : les retirer', '/favorites', remove_all)


# --- Ce que fait un gestionnaire --------------------------------------------------------------------------

def manager_work(trip, manager_session, station, code, cid, unit, quality):
    """Un import jusqu'au bout, avec une erreur d'abord ; puis vider une période ; une station créée puis retirée."""
    s, slug, base = manager_session, trip.slug, f'/{trip.slug}/admin'
    header = f'Station;Fuseau;Chronique;Unite\n{station};UTC+01;{code};{unit}\nDateHeure;Valeur;Qualite\n'
    bad = trip.out / 'import-faux.txt'
    bad.write_text(header + f'01/03/2019 12:00:00;abc;{quality}\n')
    good = trip.out / 'import-bon.txt'
    good.write_text(header + ''.join(f'{day:02d}/03/2019 12:00:00;{day}.5;{quality}\n' for day in range(1, 6)))
    count = lambda: int(trip.one(f"SELECT count(*) FROM mesure WHERE chronique_id = {cid} AND date >= '2019-03-01' AND date < '2019-04-01'"))

    def upload(page, path):
        """Étapes 1 et 2 : le fichier et son format, puis la station et le fuseau qu'il annonce."""
        page.locator('select[name="file-format"]').select_option('Bdoh')
        page.locator('input[type=file]').first.set_input_files(str(path))
        page.locator('form[name=main] input[type=submit]').click()
        visible(page, 'form[action*="step3"] input[type=submit]', 60000)
        page.locator('form[action*="step3"] input[type=submit]').click()

    def refused_file(page):
        upload(page, bad)
        page.locator('text=abc').first.wait_for(state='visible', timeout=60000)
        assert count() == 0, 'des mesures écrites malgré l’erreur'

    s.step('import : un fichier faux dit sa ligne, et rien n’est écrit', f'{base}/mesure/import', refused_file)

    def full_import(page):
        upload(page, good)
        visible(page, 'form[action*="step4"] input[type=submit]', 120000)
        page.locator(f'input[type=radio][value=keepExisting][name="importTypes[{cid}]"]').first.check()
        page.locator('form[action*="step4"] input[type=submit]').first.click()
        visible(page, 'table.table.well', 120000)
        cells = page.locator('table.table.well tbody tr').first.locator('td').all_inner_texts()
        assert cells[1].strip() == '5', f'mesures insérées : {cells}'
        assert count() == 5, f'{count()} mesures en base'
        trip.drain()

    s.step('import : jusqu’au bout, cinq mesures écrites', f'{base}/mesure/import', full_import)

    def in_history(page):
        visible(page, '.nav-tabs')
        assert re.search(r'[Ii]mport', page.inner_text('body')), 'import absent de l’historique'

    s.step('l’import est dans l’historique', f'/{slug}/historique/recent', in_history)

    def empty_period(page):
        page.locator('[data-target^="#empty-"]').first.click()
        visible(page, '.modal.in .start, .modal.in form', 20000)
        page.locator('.modal.in .set-min').first.click()  # une borne de la chronique : ses mesures sont supprimées
        page.locator('.modal.in .end').fill('01/04/2019 00:00:00')
        page.locator('.modal.in .end').press('Tab')
        with page.expect_navigation(wait_until='networkidle', timeout=120000):
            page.locator('.modal.in input[type=submit]').click()
        trip.drain()
        assert int(trip.one(f"""SELECT count(*) FROM mesure WHERE chronique_id = {cid} AND date >= '2019-03-01' AND date < '2019-04-01'
                                AND valeur IS NOT NULL""")) == 0, 'les mesures sont toujours là'

    s.step('vider la période importée', f'/{slug}/{station}/{code}', empty_period)

    station_code = f'PARCOURS{int(time.time()) % 100000}'

    def create_station(page):
        page.locator('[name$="[code]"]').first.fill(station_code)
        page.locator('[name$="[nom]"]').first.fill('Station du parcours')
        page.locator('select[name$="[sites][]"]').first.evaluate(
            "e => { e.options[0].selected = true; e.dispatchEvent(new Event('change', {bubbles: true})) }")
        with page.expect_navigation(wait_until='networkidle', timeout=120000):
            page.locator('button[name=btn_create_and_list]').click()
        assert trip.one(f"SELECT count(*) FROM station WHERE code = '{station_code}'") == '1', f'station non créée : {notice(page)[:300]}'

    s.step('créer une station', f'{base}/station/create', create_station)

    def delete_station(page):
        station_id = trip.one(f"SELECT id FROM station WHERE code = '{station_code}'")
        page.goto(f'{trip.site}{base}/station/{station_id}/delete', wait_until='networkidle')
        with page.expect_navigation(wait_until='networkidle', timeout=120000):
            page.locator('form[action*="/delete"] button[type=submit], form[action*="/delete"] input[type=submit]').first.click()
        assert trip.one(f"SELECT count(*) FROM station WHERE code = '{station_code}'") == '0', f'station toujours là : {notice(page)[:300]}'
        assert page.url.split('?')[0].endswith('/station/list'), f'pas de retour à la liste : {page.url}'

    s.step('supprimer cette station', None, delete_station)


def calculations(trip, session_for):
    """Enregistrer une transformation recalcule la chronique ; une conversion se lance depuis sa page."""
    row = trip.rows("""SELECT o.slug, ch.id FROM chronique ch JOIN transformation t ON t.sortie_id = ch.id
        JOIN station st ON st.id = ch.station_id JOIN stations_sites ss ON ss.station_id = st.id
        JOIN siteexperimental si ON si.id = ss.site_id JOIN observatoire o ON o.id = si.observatoire_id
        WHERE ch.dtype = 'calculee' AND ch.estvisible AND ch.nbmesures BETWEEN 1 AND 20000 ORDER BY ch.nbmesures DESC, ch.id LIMIT 1""")
    if row:
        slug, cid = row[0]
        s = session_for(slug)

        def save_transformation(page):
            page.locator('#chroniqueCalculee').select_option(cid)
            visible(page, '#coefficient', 30000)
            page.wait_for_load_state('networkidle')
            page.locator('#coefficient').fill('2')
            page.locator('input[type=submit][value*="Sauvegarder"]').first.click()
            page.wait_for_load_state('networkidle')
            page.wait_for_timeout(1500)
            trip.drain()
            coefficient, computed = trip.rows(f"SELECT facteurmultiplicatif, nbmesures > 0 FROM chronique WHERE id = {cid}")[0]
            assert float(coefficient) == 2, f'coefficient {coefficient}, {notice(page)[:300]}'
            assert computed == 't', 'chronique vide après le calcul'
            assert trip.one(f"""SELECT count(*) FROM jms_jobs WHERE state = 'failed' AND command LIKE '%compute%' AND args::text LIKE '%{cid}%'""") == '0', 'calcul en échec'

        s.step('transformation : changer le coefficient, recalculer', f'/{slug}/admin/transformation', save_transformation)

    row = trip.rows("""SELECT o.slug, ch.id, ch.conversion_id FROM chronique ch JOIN station st ON st.id = ch.station_id
        JOIN stations_sites ss ON ss.station_id = st.id JOIN siteexperimental si ON si.id = ss.site_id
        JOIN observatoire o ON o.id = si.observatoire_id
        WHERE ch.dtype = 'convertie' AND ch.conversion_id IS NOT NULL ORDER BY ch.nbmesures, ch.id LIMIT 1""")
    if row:
        slug, cid, _ = row[0]
        s = session_for(slug)

        def show_conversion(page):
            page.locator('#chroniqueConvertieId').select_option(cid)
            page.wait_for_load_state('networkidle')
            visible(page, '#genealogieId', 30000)
            assert page.locator('#paramConversionId').input_value() != '', 'paramètre de conversion vide'

        s.step('conversion : choisir une chronique, voir son paramètre', f'/{slug}/admin/conversion', show_conversion)


def scale_import(trip, session_for):
    """Importer un barème depuis la page des transformations, puis le chercher dans la liste (pré-essai, 30 novembre ;
    dev/differences.md, « Barèmes proposés selon leurs unités ») : proposé s'il a les unités de la chronique, caché
    sinon, et la fin de l'import nomme ces unités. Chaque barème technique n'y paraît qu'une fois (la fusion d'OTHU
    les avait doublés)."""
    row = trip.rows("""SELECT o.slug, ch.id, um.libelle, uc.libelle,
            (SELECT u.libelle FROM unite u WHERE u.id NOT IN (um.id, uc.id) AND u.libelle !~ '[;#]' ORDER BY u.id LIMIT 1),
            (SELECT q.code FROM qualite q WHERE q.jeu_id = o.jeu_id AND q.code <> 'gap' ORDER BY q.id LIMIT 1)
          FROM chronique ch JOIN transformation t ON t.sortie_id = ch.id JOIN chronique m ON m.id = t.entree_id
          JOIN unite um ON um.id = m.unite_id JOIN unite uc ON uc.id = ch.unite_id
          JOIN station st ON st.id = ch.station_id JOIN stations_sites ss ON ss.station_id = st.id
          JOIN siteexperimental si ON si.id = ss.site_id JOIN observatoire o ON o.id = si.observatoire_id
         WHERE ch.dtype = 'calculee' AND (SELECT count(*) FROM transformation t2 WHERE t2.sortie_id = ch.id) = 1
           AND um.libelle !~ '[;#]' AND uc.libelle !~ '[;#]' ORDER BY ch.id LIMIT 1""")
    if not row:
        return
    slug, cid, unit_in, unit_out, other_unit, quality = row[0]
    s = session_for(slug)
    offered, hidden = 'Essai bareme propose', 'Essai bareme autre unite'

    def open_series(page):
        page.locator('#chroniqueCalculee').select_option(cid)
        visible(page, '.listeBaremesPrincipale select[name=bareme]', 30000)
        page.wait_for_load_state('networkidle')

    def options(page):
        """Les barèmes de la première liste de la chronique mère : libellé, et s'il est proposé."""
        return page.evaluate("""() => [...document.querySelector('.listeBaremesPrincipale select[name=bareme]').options]
            .map(o => [o.textContent.trim().replace(/\\s*\\[.*\\]$/, ''), o.style.display !== 'none'])""")

    def import_scale(page, name, unit):
        path = trip.out / f'{name}.txt'
        path.write_text('\n'.join(['Nom ; Unite entree ; Unite sortie ; Commentaire', f'{name} ; {unit} ; {unit_out} ; Essai',
                                   'X ; Y ; Qualite ; Min (optionnel) ; Max (optionnel)',
                                   f'0 ; 0 ; {quality}', f'10 ; 20 ; {quality}']) + '\n')
        modal = page.locator('#bareme-import')
        page.locator('.baremePrincipale [data-target="#bareme-import"]').first.click()
        modal.locator('input[name=file]').set_input_files(str(path))
        modal.locator('[type=submit]').first.click()
        modal.get_by_text('lignes de données').wait_for(timeout=30000)
        modal.locator('[type=submit]').first.click()
        modal.get_by_text('avec succès').wait_for(timeout=30000)
        said = modal.inner_text()
        modal.locator('[data-dismiss=modal]').last.click()
        modal.wait_for(state='hidden')
        return said

    def check(page):
        open_series(page)
        said = import_scale(page, offered, unit_in)
        assert f'chronique mère en {unit_in}' in said and f'chronique calculée en {unit_out}' in said, \
            f'unités non dites à la fin de l\'import : {said[-300:]}'
        import_scale(page, hidden, other_unit)
        for when in ('après l\'import', 'après rechargement'):
            listed = options(page)
            shown = [name for name, on in listed if on]
            assert offered in shown, f'{offered} non proposé {when}'
            assert hidden in [name for name, _ in listed] and hidden not in shown, f'{hidden} proposé {when}'
            for technical in ('Identité', 'Lacune', 'Manuel'):
                assert [name for name, _ in listed].count(technical) == 1, f'{technical} pas une seule fois {when}'
            page.reload(wait_until='networkidle')
            open_series(page)

    s.step('transformation : importer un barème, le retrouver dans la liste', f'/{slug}/admin/transformation', check)


def control_points(trip, manager_session, station, code, cid, unit, quality):
    """Des points de contrôle se déposent par la page d'import."""
    s, slug = manager_session, trip.slug
    file = trip.out / 'points.txt'
    file.write_text(f'Station;Fuseau;Chronique;Unite\n{station};UTC+01;{code};{unit}\nDateHeure;Valeur;Qualite\n01/03/2018 12:00:00;1.5;{quality}\n')

    def import_points(page):
        before = int(trip.one(f'SELECT count(*) FROM pointcontrole WHERE chronique_id = {cid}'))
        page.locator('input[type=file]').first.set_input_files(str(file))
        page.locator('form[action*="controle/import"] input[type=submit], form[name=main] input[type=submit]').first.click()
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(1500)
        for _ in range(2):  # l'étape suivante, si la page la propose
            button = page.locator('form[action*="step3"] input[type=submit]')
            if button.count() and button.first.is_visible():
                radio = page.locator('input[type=radio][value=import]')
                if radio.count():
                    radio.first.check()
                button.first.click()
                page.wait_for_load_state('networkidle')
                page.wait_for_timeout(1500)
        after = int(trip.one(f'SELECT count(*) FROM pointcontrole WHERE chronique_id = {cid}'))
        assert after > before, f'{before} points avant, {after} après : {page.inner_text("body")[:400]}'

    s.step('points de contrôle : importés', f'/{slug}/admin/controle/import', import_points)


# --- Revenir à la page où l'on était (Lou, 2026-12-12) ------------------------------------------------------

def ask_link(page, email):
    """La page de connexion : l'adresse, puis la page qui attend le lien ou le code du courriel."""
    page.locator('#email').fill(email)
    submit(page, wait='load')
    waiting_for_code(page, email)


def return_after_login(trip, chronique_page):
    """« Se connecter » depuis la fenêtre d'export ramène à la chronique, la fenêtre rouverte ; « Créer un compte »
    depuis une page y ramène, et le lien du courriel de bienvenue aussi (ReturnPath)."""
    s = trip.new_session('retour après connexion')
    email = trip.one("""SELECT email FROM utilisateur WHERE roleadmin IS NULL AND (finacces IS NULL OR finacces > now())
                         ORDER BY id DESC LIMIT 1""")

    def from_export(page):
        page.locator('[data-target^="#export-"]').first.click()
        visible(page, '.modal.in .export-login a')
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('.modal.in .export-login a').click()
        assert '_target_path=' in page.url, f'la page n’est pas portée : {page.url}'
        ask_link(page, email)
        trip.follow_mailed_link(page, email)
        assert page.url == trip.site + chronique_page, f'pas revenu à la chronique : {page.url}'
        visible(page, '.modal.in [name=exportFormat]')
        visible(page, ACCOUNT)

    s.step('depuis la fenêtre d’export, la chronique et sa fenêtre', chronique_page, from_export)

    other = trip.new_session('retour après inscription')
    address = f'retour-{int(time.time())}@example.invalid'

    def signup(page):
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('#userbar a[href*="/user/new"]').first.click()
        field = lambda name: page.locator(f'[name$="[{name}]"]').first
        field('email').fill(address)
        field('prenom').fill('Camille')
        field('nom').fill('Retour')
        field('organisme').fill('INRAE')
        field('categorie').select_option(index=1)
        submit(page, '.signup-form', wait='load')
        waiting_for_code(page, address)
        trip.follow_mailed_link(page, address)
        assert page.url == trip.site + chronique_page, f'le lien de bienvenue ne ramène pas à la chronique : {page.url}'
        visible(page, ACCOUNT)

    other.step('inscription depuis une chronique, puis son lien', chronique_page, signup)


# --- Un observatoire masqué (Lou, 2026-12-12 : OTHU) ------------------------------------------------------------

def hidden_observatory(trip):
    """Un observatoire masqué le temps du parcours (HIDDEN_OBSERVATORIES) : absent du portail pour qui n'en est pas
    membre, ses pages derrière la connexion, refusées à un compte sans rôle, ouvertes à un gestionnaire."""
    row = trip.rows(f"""SELECT o.slug, u.email FROM observatoire o JOIN role r ON r.observatoire_id = o.id
        JOIN utilisateur u ON u.id = r.utilisateur_id
        WHERE o.slug <> '{trip.slug}' AND r.valeur = 'gestionnaire' AND u.roleadmin IS NULL
          AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY o.id, u.id LIMIT 1""")
    outsider = trip.one("""SELECT email FROM utilisateur u WHERE roleadmin IS NULL AND (finacces IS NULL OR finacces > now())
        AND NOT EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id) ORDER BY id LIMIT 1""")
    if not row or not outsider:
        return
    slug, member = row[0]
    station = trip.one(f"""SELECT st.code FROM station st JOIN stations_sites ss ON ss.station_id = st.id
        JOIN siteexperimental si ON si.id = ss.site_id JOIN observatoire o ON o.id = si.observatoire_id
        WHERE o.slug = '{slug}' ORDER BY st.code LIMIT 1""")
    page_path = f'/{slug}/station/{station}'
    env = c.ENV_LOCAL.read_text()
    c.ENV_LOCAL.write_text(env + f'HIDDEN_OBSERVATORIES={slug}\n')
    try:
        s = trip.new_session(f'observatoire masqué ({slug})')

        def portal(page):
            assert page.locator(f'a.observatory-card[href*="/{slug}/"]').count() == 0, 'sa fiche est au portail'
            assert page.locator(f'a[href^="/{slug}/"]').count() == 0, 'un lien y mène depuis le portail'

        s.step('absent du portail', '/', portal)

        def login_first(page):
            assert f'/{slug}/login' in page.url, f'pas de connexion demandée : {page.url}'
            assert 'membres' in page.locator('.alert-info').inner_text(), 'la page ne dit pas pourquoi'

        s.step('ses pages demandent de se connecter', page_path, login_first)

        def outsider_refused(page):
            ask_link(page, outsider)
            trip.follow_mailed_link(page, outsider)
            response = page.goto(trip.site + page_path, wait_until='networkidle')
            assert response.status == 403, f'statut {response.status}'
            s.problems.clear()  # ce refus est celui qu'on attend

        s.step('refusées à un compte sans rôle', page_path, outsider_refused)

        m = trip.new_session(f'observatoire masqué ({slug}), gestionnaire')

        def member_back(page):
            ask_link(page, member)
            trip.follow_mailed_link(page, member)
            assert page.url == trip.site + page_path, f'pas revenu à la page demandée : {page.url}'
            page.goto(trip.site + '/', wait_until='networkidle')
            assert page.locator(f'a.observatory-card[href*="/{slug}/"]').count() == 1, 'sa fiche manque au portail'

        m.step('ouvertes à un gestionnaire, qui revient à la page demandée', page_path, member_back)
    finally:
        c.ENV_LOCAL.write_text(env)


def jobs_page(trip, admin_session):
    """Les pages de suivi des tâches se lisent, et une tâche se suit jusqu'à sa page."""
    s, slug = admin_session, trip.slug

    def read_jobs(page):
        visible(page, 'table tbody tr')
        page.locator('table tbody tr a[href*="/jobs/"]').first.click()
        page.wait_for_load_state('networkidle')
        assert re.search(r'/jobs/\d+', page.url), f'pas de page de tâche : {page.url}'

    s.step('tâches : la liste, puis une tâche', f'/{slug}/jobs/', read_jobs)


# --- Tout parcourir ---------------------------------------------------------------------------------------

# Ce qu'un parcours automatique ne doit pas suivre : ce qui déconnecte, télécharge, ou agit par un simple lien
NOT_FOLLOWED = re.compile(r'/logout|/select_lang|/fillingrate|/admin/observatoire/\d+/.*(?:send|theia)|/uploads/|/documents/|/mesure/export|'
                          r'\.(?:pdf|zip|csv|png|jpe?g|gif|txt)(?:\?|$)|/conditions|/user_manual|/translations/|/delete|/batch')


def crawl(s, site, start, label, limit):
    """Suit les liens d'un site à partir d'une page, comme quelqu'un de curieux : tout ce qui répond mal, ou fait une
    erreur JavaScript, sort avec la page où ça arrive. Une adresse se visite une fois, sans ses paramètres de liste."""
    def walk(page):
        seen, queue, bad = set(), [start], []
        while queue and len(seen) < limit:
            path = queue.pop(0)
            key = re.sub(r'[?#].*', '', path)
            if key in seen:
                continue
            seen.add(key)
            s.problems = []
            try:
                response = page.goto(site + path, wait_until='networkidle', timeout=60000)
            except Exception as error:  # noqa: BLE001 (une page qui ne répond pas est un constat)
                bad.append(f'{path} : {str(error).splitlines()[0][:120]}')
                continue
            if response and response.status >= 400 and response.status != 403:
                bad.append(f'{path} : statut {response.status}')
            elif s.problems:
                bad.append(f'{path} : {s.problems[0][:140]}')
            links = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))""")
            for link in links:
                link = re.sub(r'^' + re.escape(site), '', link)
                if link.startswith('/') and not link.startswith('//') and not NOT_FOLLOWED.search(link):
                    queue.append(link)
        s.problems = []
        (s.out / f'crawl-{label}.txt').write_text('\n'.join(sorted(seen)) + '\n')
        print(f'      {len(seen)} pages visitées, {len(queue)} liens restants')
        assert not bad, f'{len(bad)} pages en défaut : ' + ' | '.join(bad[:12])

    s.step(f'tout parcourir : {label}', None, walk)


def every_admin_form(s, slug):
    """Chaque administration du menu : sa liste, sa création, et la première fiche enregistrée telle quelle."""
    def walk(page):
        page.goto(f'{s.site}/{slug}/admin/dashboard', wait_until='networkidle')
        links = page.evaluate("""() => [...document.querySelectorAll('.sidebar-menu a[href*="/admin/"]')].map(a => a.getAttribute('href'))""")
        lists = sorted({re.sub(r'^https?://[^/]+', '', link).split('?')[0] for link in links if '/list' in link})
        bad, saved, refused = [], 0, []
        for path in lists:
            s.problems = []
            page.goto(s.site + path, wait_until='networkidle', timeout=60000)
            if s.problems:
                bad.append(f'{path} : {s.problems[0][:120]}')
            edit = page.locator('table tbody a[href*="/edit"]')
            target = edit.first.get_attribute('href') if edit.count() else None
            create = path.replace('/list', '/create')
            s.problems = []
            response = page.goto(s.site + create, wait_until='networkidle', timeout=60000)
            if response.status >= 500 or (response.status < 400 and s.problems):
                bad.append(f'{create} : statut {response.status} {" ".join(s.problems)[:120]}')
            if not target:
                continue
            s.problems = []
            page.goto(s.site + re.sub(r'^https?://[^/]+', '', target), wait_until='networkidle', timeout=60000)
            button = page.locator('button[name=btn_update_and_edit]')
            if not button.count():
                continue
            try:
                with page.expect_navigation(wait_until='networkidle', timeout=20000):
                    button.first.click()
            except Exception:  # noqa: BLE001 (le navigateur refuse d'envoyer le formulaire : il dit quel champ)
                empty = page.evaluate("""() => [...document.querySelectorAll(':invalid')].map(e => e.name).filter(Boolean)""")
                refused.append(f"{target} : {', '.join(empty) or 'sans champ invalide'}")
                continue
            saved += 1
            if s.problems or '/edit' not in page.url:
                bad.append(f'{target} enregistré : {page.url} {" ".join(s.problems)[:120]}')
        s.problems = []
        print(f'      {len(lists)} administrations, {saved} fiches enregistrées')
        # Une fiche dont un champ obligatoire est vide en base : le navigateur refuse, comme avec l'ancien
        for line in refused:
            print(f'      refusée par le navigateur : {line[:150]}')
        assert lists, 'aucune administration dans le menu'
        assert not bad, f'{len(bad)} en défaut : ' + ' | '.join(bad[:12])

    s.step('toutes les administrations : liste, création, enregistrement', None, walk)
