#!/usr/bin/env python3
"""Essaie l'interface du nouveau BDOH dans un vrai navigateur (Playwright, Chromium sans fenêtre).

    make browser-check [ARGS="--only TEXTE"]

Chaque étape ouvre une page ou manipule un formulaire, vérifie ce qu'elle doit montrer, et relève les erreurs
JavaScript et les requêtes en échec. Les captures vont hors du dépôt, dans ../bdoh_reference/browser/.

Tout se joue sur une copie de la base réduite.
"""

import argparse
import datetime
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'compare'))
import compare as c  # noqa: E402
import journeys as j  # noqa: E402

TEMPLATE, BASE = 'bdoh_small', 'bdoh_browser'
SLUG = 'REAL-COLLOBRIER'
SITE = c.SIDES['new'].url
OUT = c.OUT.parent / 'browser' / datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')

# Ce que le développement n'a pas : sans rapport avec le code (dev/browser/README.md)
# (les fichiers joints des bases anonymisées ne sont pas copiés : logos et photos répondent 404)
IGNORED = re.compile(r'livereload|favicon|/uploads/|the server responded with a status of 404|net::ERR_(CONNECTION|NAME|INTERNET|ADDRESS|TIMED|TUNNEL|SOCKET)')


def one(sql):
    rows = c.query(BASE, sql, c.NEW_SERVER)
    return rows[0][0] if rows else None


def login_with_console(page, console, email, slug):
    """Une connexion sans passer par le courriel : le lien que donne la console."""
    link = subprocess.run([*console, 'security:users:login-link', email, slug, '--env=prod'],
                          capture_output=True, text=True, check=True).stdout.strip()
    page.goto(re.sub(r'^https?://[^/]+', SITE, link.replace('&amp;', '&')))
    page.locator('form button, form [type=submit]').first.click()
    page.wait_for_load_state('networkidle')


class Session:
    """Un navigateur, connecté ou non, et le relevé de ses étapes."""

    def __init__(self, browser, label, only, results):
        self.context = browser.new_context(viewport={'width': 1400, 'height': 1000}, locale='fr-FR')
        # Le fond de carte vient du plan de l'IGN, à l'extérieur : une image blanche le remplace. Les essais jugent les
        # points de la carte, pas ce service, qui refuse parfois une tuile et retarde la fin du chargement des pages.
        blank = c.png_pixel()
        self.context.route('https://data.geopf.fr/**', lambda route: route.fulfill(status=200, content_type='image/png', body=blank))
        self.page = self.context.new_page()
        self.label, self.only, self.results, self.problems = label, only, results, []
        self.link = None
        self.page.on('console', lambda m: self.problem(f'console : {m.text}') if m.type == 'error' else None)
        self.page.on('pageerror', lambda e: self.problem(f'JavaScript : {e}'))
        self.page.on('response', lambda r: self.problem(f'{r.status} {r.url}') if r.status >= 400 else None)
        self.page.on('requestfailed', lambda r: self.problem(f'échec {r.url} {r.failure}'))

    def problem(self, text):
        if not IGNORED.search(text):
            self.problems.append(text)

    def step(self, name, path, check=None):
        """Ouvre path s'il est donné, joue check(page), garde une capture et le relevé."""
        title = f'{self.label} : {name}'
        if self.only not in title:
            return
        self.problems = []
        failure = None
        try:
            if path:
                self.page.goto(SITE + path, wait_until='networkidle', timeout=120000)
            if check:
                check(self.page)
        except (PlaywrightError, AssertionError, RuntimeError, IndexError, ValueError) as e:
            failure = str(e).split('\n')[0]
        number = len(self.results) + 1
        self.page.screenshot(path=OUT / f"{number:02d}-{re.sub(r'[^a-zA-Z0-9]+', '-', title)[:70]}.png", full_page=True)
        self.results.append((title, failure, list(self.problems)))
        state = 'échec' if failure else 'erreurs' if self.problems else 'ok'
        print(f'{number:3d} {state:8s} {title}')
        for line in ([failure] if failure else []) + self.problems[:6]:
            print(f'      {line[:170]}')


def visible(page, selector, timeout=20000):
    page.locator(selector).first.wait_for(state='visible', timeout=timeout)


def chart_step(page):
    visible(page, '#fillingRates')
    page.locator('.set-min').first.click()
    page.locator('.set-max').nth(1).click()
    page.locator('a.submit.validated').first.click()
    visible(page, 'canvas', timeout=60000)
    page.wait_for_load_state('networkidle')


# Les lacunes du graphique, en bandes pâles sur toute la hauteur (gap-band-renderer.js, gris à 7 % d'opacité) :
# les colonnes des canevas des séries dont le haut et le bas ont cette teinte, en suites contiguës ; et les pixels
# rouges opaques, l'ancien trait des lacunes, qui ne doivent plus paraître.
GAP_BANDS = """() => {
  let runs = 0, columns = 0, red = 0;
  const band = (d, i) => Math.abs(d[i] - 110) < 8 && Math.abs(d[i + 1] - 120) < 8 && Math.abs(d[i + 2] - 130) < 8
      && d[i + 3] > 8 && d[i + 3] < 80;
  for (const c of document.querySelectorAll('.graph canvas.jqplot-series-canvas')) {
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let inside = false;
    for (let x = 0; x < c.width; x++) {
      const on = band(d, (1 * c.width + x) * 4) && band(d, ((c.height - 2) * c.width + x) * 4);
      if (on) { columns++; if (!inside) runs++; }
      inside = on;
    }
    // le rouge pur de l'ancien trait ; une qualité rouge se dessine désormais en rouge adouci (214, 39, 40)
    for (let i = 0; i < d.length; i += 4) if (d[i] > 245 && d[i + 1] < 20 && d[i + 2] < 20 && d[i + 3] > 200) red++;
  }
  return {runs, columns, red};
}"""


def gap_bands_step(periods):
    """Les lacunes se dessinent en bandes pâles sur toute la hauteur du graphique, à chaque période affichée l'une après
    l'autre, et plus en trait rouge (dev/differences.md, « Graphique d'une chronique ») : pour chaque période où le
    serveur envoie des lacunes, au moins une bande, et pas plus que de morceaux de lacunes."""
    def check(page):
        visible(page, '#fillingRates')
        sent = []

        def keep(response):
            if 'json' not in (response.headers.get('content-type') or ''):
                return
            try:
                data = response.json()
            except (PlaywrightError, ValueError):
                return
            if isinstance(data, dict) and 'chronicles' in data:
                # Les morceaux de lacunes : une série du serveur en porte plusieurs, séparés par des points vides
                pieces = 0
                for chronicle in data['chronicles']:
                    for serie in chronicle['series']:
                        if serie['seriesFlag'] != 'gap':
                            continue
                        inside = False
                        for value in serie['values']:
                            if value[0] is None:
                                inside = False
                            elif not inside:
                                pieces += 1
                                inside = True
                sent.append(pieces)

        page.on('response', keep)
        try:
            for start, end in periods:
                fields = page.locator('input[placeholder="JJ/MM/AAAA HH:MM:SS"]')
                for index, value in ((0, start), (1, end)):
                    fields.nth(index).fill(value)
                    fields.nth(index).press('Tab')
                page.locator('a.submit.validated').first.click()
                page.wait_for_load_state('networkidle')
                page.wait_for_timeout(1500)
                drawn = page.evaluate(GAP_BANDS)
                assert sent and sent[-1], f'{start} au {end} : pas de lacune à comparer'
                assert drawn['runs'] >= 1, f'{start[:10]} au {end[:10]} : {sent[-1]} morceaux de lacunes, aucune bande'
                assert drawn['runs'] <= sent[-1], (f'{start[:10]} au {end[:10]} : {drawn["runs"]} bandes pour'
                                                   f' {sent[-1]} morceaux de lacunes')
                assert not drawn['red'], f'{start[:10]} au {end[:10]} : un trait rouge, l’ancien dessin des lacunes'
        finally:
            page.remove_listener('response', keep)
    return check


def overview_step(page):
    """Le graphique s'affiche dès l'ouverture, avec dessous la bande de toute la chronique ; glisser sa fenêtre change
    la période du graphique (dev/differences.md, « Graphique d'une chronique »)."""
    visible(page, '.graph canvas', timeout=60000)
    visible(page, '.graph-overview canvas')
    page.wait_for_load_state('networkidle')
    fields = page.locator('input[placeholder="JJ/MM/AAAA HH:MM:SS"]')
    before = (fields.nth(0).input_value(), page.locator('.graph-overview-range').inner_text())
    assert before[0], 'le graphique ne s’ouvre pas sur une période'
    area = page.locator('.graph-overview-area').bounding_box()
    page.locator('.graph-overview-handle.left').hover()
    page.mouse.down()
    page.mouse.move(area['x'] + area['width'] * 0.6, area['y'] + area['height'] / 2, steps=8)
    page.mouse.up()
    page.wait_for_load_state('networkidle')
    page.wait_for_timeout(1000)
    after = (fields.nth(0).input_value(), page.locator('.graph-overview-range').inner_text())
    assert after[0] != before[0] and after[1] != before[1], f'la fenêtre tirée ne change pas la période : {before} → {after}'
    visible(page, '.graph canvas')


def late_measures_step(page):
    """Une période demandée pendant que la précédente se charge : la réponse en retard de la première ne doit ni lever
    d'erreur, ni figer le graphique (relevé par OTHU le 3 décembre : "this._disposables is null", repositories/measure.js).
    La file du visualiseur ne lance qu'une requête à la fois (services/ajax-queue.js) : la première requête de mesures,
    celle de l'ouverture, est retenue ; une présélection de la bande en demande une autre, qui attend derrière elle ;
    puis la première est relâchée. Le graphique doit montrer la semaine demandée, et suivre encore une troisième période."""
    held, released = [], []

    def hold_first(route):
        if held:
            route.continue_()
        else:
            held.append(route)

    def release():
        if held and not released:
            released.append(True)
            held[0].continue_()

    pattern = '**/chronique/*/measures*'
    page.route(pattern, hold_first)
    try:
        page.goto(page.url, wait_until='load', timeout=120000)
        for _ in range(100):
            if held:
                break
            page.wait_for_timeout(100)
        assert held, 'la page ne demande pas de mesures à l’ouverture'
        visible(page, 'button.graph-overview-preset')
        page.locator('button.graph-overview-preset', has_text='1 sem.').click()
        page.wait_for_timeout(500)
        release()
        page.wait_for_load_state('networkidle')
        visible(page, '.graph canvas.jqplot-series-canvas', timeout=60000)

        # Les dates de l'axe, écrites à la verticale, sont des canevas : leurs images disent la période tracée
        def dates(preset=None):
            if preset:
                page.locator('button.graph-overview-preset', has_text=preset).click()
            page.wait_for_load_state('networkidle')
            page.wait_for_timeout(1500)
            return page.locator('.graph canvas.jqplot-xaxis-tick').evaluate_all('els => els.map(e => e.toDataURL())')

        raced, month, week = dates(), dates('1 mois'), dates('1 sem.')
        assert raced, 'le graphique n’a pas de dates'
        assert raced == week, 'après la réponse en retard, le graphique ne montre pas la semaine demandée'
        assert month != week, 'le graphique ne suit plus la période'
    finally:
        release()
        page.unroute(pattern)


def axis_step(page):
    """À la semaine, les dates portent l'heure, plus longues à la verticale : l'axe reste dans le graphique, et les
    boutons de la bande, qu'il couvrait, se cliquent (2026-11-26, simple.js, gridPadding). Sur toute la chronique,
    allégée, la bulle dit le seuil que donne la page (GRAPH_MAX_POINTS), et non un nombre écrit dans sa traduction."""
    visible(page, '.graph canvas', timeout=60000)
    visible(page, '.graph-overview-preset')
    presets = page.locator('.graph-overview-preset')
    presets.first.click(timeout=5000)
    page.wait_for_load_state('networkidle')
    page.wait_for_timeout(1000)
    chart, axis = page.locator('.graph > div').bounding_box(), page.locator('.graph .jqplot-xaxis').bounding_box()
    beyond = axis['y'] + axis['height'] - chart['y'] - chart['height']
    assert beyond < 1, f'l’axe des dates déborde du graphique de {beyond:.0f} px'
    presets.last.click(timeout=5000)  # « Tout » : un clic que l'axe interceptait
    page.wait_for_load_state('networkidle')
    visible(page, '.divNoticeSubsampled')
    limit = int(page.get_attribute('#viewer', 'data-max-points'))
    bubble = page.get_attribute('.divNoticeSubsampled .graph-info', 'title')
    wanted = [f'{n:,}'.replace(',', ' ') for n in (limit, limit // 2)]
    assert all(n in bubble for n in wanted), f'la bulle ne dit pas le seuil de la page ({limit}) : {bubble}'


# Une chronique visible dont les lacunes de 2024 tombent dans deux mois au moins, et dont le mois de la première a des
# valeurs bien au-dessus du minimum de l'année : le serveur y demande ses lacunes à deux hauteurs différentes
GAPS_CHRONIQUE = """
    WITH m AS (SELECT m.chronique_id, m.date, m.valeur, q.ordre FROM mesure m JOIN qualite q ON q.id = m.qualite_id
                WHERE m.date >= '2024-01-01' AND m.date < '2025-01-01'),
         g AS (SELECT chronique_id, min(date) AS first, max(date) AS last FROM m WHERE ordre = 100 GROUP BY 1
                HAVING count(DISTINCT date_trunc('month', date)) >= 2)
    SELECT o.slug, st.code, ch.code, to_char(g.first, 'MM'), to_char(g.last, 'MM')
      FROM g JOIN chronique ch ON ch.id = g.chronique_id JOIN station st ON st.id = ch.station_id
      JOIN stations_sites ss ON ss.station_id = st.id JOIN siteexperimental si ON si.id = ss.site_id
      JOIN observatoire o ON o.id = si.observatoire_id
     WHERE ch.estvisible AND ch.dtype = 'continue'
       AND (SELECT min(valeur) FROM m WHERE m.chronique_id = g.chronique_id AND ordre > 200) >= 0
       AND (SELECT min(valeur) FROM m WHERE m.chronique_id = g.chronique_id AND ordre > 200
              AND date_trunc('month', date) = date_trunc('month', g.first))
         >= 10 + (SELECT min(valeur) FROM m WHERE m.chronique_id = g.chronique_id AND ordre > 200)
     ORDER BY ch.id LIMIT 1"""


def month(number, last=False):
    """Le premier ou le dernier jour d'un mois de 2024, sous la forme des champs de la période."""
    day = (datetime.date(2024 + number // 12, number % 12 + 1, 1) - datetime.timedelta(days=1)).day if last else 1
    return f'{day:02d}/{number:02d}/2024 00:00:00'


def public_steps(s, station, chronique):
    def footer(page):
        # La ligne des liens de tout BDOH, au pied de chaque page, et l'aide au bout de la barre (Lou, 2026-11-16)
        links = page.locator('#footer .footer-links a')
        hrefs = [links.nth(i).get_attribute('href') for i in range(links.count())]
        assert hrefs == ['/help', '/terms_of_use', '/legal', '/legal#accessibilite',
                         'https://github.com/bdoh-inrae/bdoh-legacy'], f'liens du pied de page : {hrefs}'
        assert 'AGPL-3.0' in page.inner_text('#footer'), 'licence absente'
        assert page.locator('a.help-link').get_attribute('href') == '/help', 'le « ? » ne mène pas à la page d’aide'

    s.step('accueil, liens du pied de page et aide', f'/{SLUG}/', footer)

    def managers(page):
        # L'ancienne page de contact ouvre l'onglet des gestionnaires de l'accueil ; l'adresse suit l'onglet ouvert
        assert page.url.endswith(f'/{SLUG}/#managers'), f'adresse : {page.url}'
        visible(page, '#managers .manager-name')
        assert page.locator('#description').is_hidden(), 'la présentation reste ouverte'
        assert page.locator('.observatory-head').bounding_box()['y'] < 200, 'la vue ne revient pas au nom'
        page.locator('a[href="#description"]').click()
        visible(page, '#description')
        assert page.url.endswith(f'/{SLUG}/'), f'adresse après « Présentation » : {page.url}'
        page.locator('a[href="#managers"]').click()
        assert page.url.endswith(f'/{SLUG}/#managers'), f'adresse après « Gestionnaires » : {page.url}'

    s.step('onglet des gestionnaires, depuis la page de contact', f'/{SLUG}/contact', managers)

    def our_data(page):
        visible(page, '#main-table tbody tr')
        info = page.locator('.dataTables_info').first
        before = info.inner_text()
        page.locator('#main-table_filter input, .dataTables_filter input').first.fill(chronique)
        page.wait_for_timeout(800)
        assert info.inner_text() != before, f'la recherche ne filtre pas : {before}'
        page.locator('#main-table_filter input, .dataTables_filter input').first.fill('')

    s.step('nos données, recherche dans le tableau', f'/{SLUG}/nos-donnees', our_data)
    s.step('page de la station', f'/{SLUG}/station/{station}', lambda p: visible(p, 'text=Caractéristiques'))

    def export_defaults(page):
        # La fenêtre d'export d'une chronique : le CSV et toute la période, de la première à la dernière mesure, par
        # défaut (Lou, 2026-11-16) ; puis le bouton « Exporter » du graphique, qui pose la période du graphique
        open_export(page)
        modal = page.locator('.modal.in')
        first, last = modal.get_attribute('data-min-date'), modal.get_attribute('data-max-date')
        fmt = modal.locator('[name=exportFormat]').input_value()
        start, end = modal.locator('.start').input_value(), modal.locator('.end').input_value()
        assert fmt == 'Csv', f'format par défaut : {fmt}'
        assert start and end, f'période vide ({start!r}, {end!r})'
        day = lambda iso: '/'.join(reversed(iso[:10].split('-')))
        assert start.startswith(day(first)) and end.startswith(day(last)), f'période {start} - {end}, mesures {first} - {last}'
        modal.locator('.modal-header [data-dismiss=modal]').click()
        page.wait_for_timeout(600)
        page.locator('.graph-export-button').click()
        visible(page, '.modal.in [name=exportFormat]')
        page.wait_for_timeout(400)
        # (sur la base réduite, le graphique montre déjà toute la chronique : la période ne se distingue pas)
        graph = page.locator('.modal.in .start').input_value()
        assert graph, 'le bouton du graphique laisse la période vide'
        assert page.locator('.modal.in input[type=submit]').is_enabled(), 'la fenêtre du graphique ne s’envoie pas'

    s.step('chronique, fenêtre d’export : CSV et toute la période par défaut', f'/{SLUG}/{station}/{chronique}', export_defaults)

    s.step('chronique, taux de remplissage et graphique', f'/{SLUG}/{station}/{chronique}', chart_step)

    # La boîte « Métriques » : ce que comptent ses chiffres, dans une bulle derrière un « ? », au clavier comme au survol
    # (Lou, 2026-11-23)
    def metrics_help(page):
        page.locator('#series-usage .series-usage-help').focus()
        visible(page, '.popover')
        assert 'consultation' in page.locator('.popover').inner_text(), page.locator('.popover').inner_text()

    s.step('chronique, boîte Métriques : la bulle du « ? »', f'/{SLUG}/{station}/{chronique}', metrics_help)
    s.step('chronique, graphique dès l’ouverture et bande de toute la chronique', f'/{SLUG}/{station}/{chronique}', overview_step)
    s.step('chronique, une période demandée pendant que la précédente se charge', f'/{SLUG}/{station}/{chronique}', late_measures_step)

    def stations_map(page):
        visible(page, '.stations-map')
        page.locator('.stations-map').first.scroll_into_view_if_needed()
        page.wait_for_timeout(1000)
        expected = len(json.loads(page.locator('.stations-map').first.get_attribute('data-stations')))
        markers = page.locator('.stations-map path.leaflet-interactive')
        assert expected and markers.count() == expected, f'{markers.count()} points dessinés pour {expected} stations'
        # Le survol d'un point montre le nom de ses stations (Lou, 2026-12-15) ; la bulle du clic ferme l'infobulle
        names = [station['nom'] for station in json.loads(page.locator('.stations-map').first.get_attribute('data-stations'))]
        markers.first.hover(force=True)
        visible(page, '.leaflet-tooltip')
        tip = page.locator('.leaflet-tooltip').inner_text()
        assert any(name in tip for name in names), f'infobulle sans nom de station : {tip!r}'
        markers.first.click(force=True)
        visible(page, '.leaflet-popup-content a')
        # Leaflet retire une infobulle fermée après un fondu de 200 ms
        try:
            page.wait_for_selector('.leaflet-tooltip', state='detached', timeout=2000)
        except PlaywrightError:  # dont TimeoutError
            raise AssertionError("l'infobulle reste ouverte avec la bulle") from None
        page.keyboard.press('Escape')

    def map_legend(page, legend, belongs):
        """Survoler un élément de la légende (le premier qui a des stations) allume ses stations, et elles seules ; le
        quitter les rend toutes égales."""
        stations = json.loads(page.locator('.stations-map').first.get_attribute('data-stations'))
        markers = page.locator('.stations-map path.leaflet-interactive')
        items = page.locator(legend)
        item, wanted = next(((items.nth(i), n) for i in range(items.count())
                             if (n := sum(belongs(items.nth(i), s) for s in stations))), (None, 0))
        assert item is not None, f'{legend} : aucun élément qui ait des stations à allumer'
        item.hover()
        page.wait_for_timeout(200)
        lit = page.locator('.stations-map path.leaflet-interactive[fill-opacity="1"]').count()
        assert lit == wanted, f'{legend} : {lit} stations allumées pour {wanted}'
        assert markers.count() - lit == page.locator('.stations-map path.leaflet-interactive[fill-opacity="0.35"]').count()
        page.mouse.move(2, 2)
        page.wait_for_timeout(200)
        assert page.locator('.stations-map path.leaflet-interactive[fill-opacity="0.9"]').count() == markers.count(), \
            'les stations restent allumées une fois la légende quittée'

    def map_zoom(page, legend, belongs, closer=True):
        """Un clic sur une pastille (la première qui a deux stations à des places différentes) la garde allumée et
        cadre la carte sur ses stations, qui s'écartent ; un second clic la décoche, et la carte revient à sa vue de
        départ (Lou, 2026-11-16). Un site peut couvrir tout son observatoire, que la carte montre déjà : closer=False
        n'attend pas que ses stations s'écartent."""
        stations = json.loads(page.locator('.stations-map').first.get_attribute('data-stations'))
        # Les points, mesurés dans la carte : la page peut défiler quand on survole une pastille sous la carte
        centres = """(lit) => { const m = document.querySelector('.stations-map').getBoundingClientRect();
            return Array.from(document.querySelectorAll('.stations-map path.leaflet-interactive'
            + (lit ? '[fill-opacity="1"]' : ''))).map((p) => { const r = p.getBoundingClientRect();
            return [Math.round(r.x + r.width / 2 - m.x), Math.round(r.y + r.height / 2 - m.y)]; }).sort(); }"""
        spread = lambda points: max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a in points for b in points)
        items = page.locator(legend)
        item = next((items.nth(i) for i in range(items.count())
                     if len({(s['lat'], s['lon']) for s in stations if belongs(items.nth(i), s)}) > 1), None)
        assert item is not None, f'{legend} : aucune pastille qui ait deux stations à des places différentes'
        start = page.evaluate(centres, False)
        item.hover()
        page.wait_for_timeout(200)
        before = spread(page.evaluate(centres, True))
        item.click()
        page.wait_for_timeout(1500)
        assert item.get_attribute('aria-pressed') == 'true', 'la pastille cliquée ne reste pas cochée'
        after = spread(page.evaluate(centres, True))
        assert not closer or after > before * 1.5, f'{legend} : la carte ne cadre pas les stations cliquées ({before} px, puis {after})'
        item.click()
        page.wait_for_timeout(1500)
        assert item.get_attribute('aria-pressed') == 'false', 'la pastille reste cochée au second clic'
        back = page.evaluate(centres, False)
        assert len(back) == len(start) and all(abs(a[0] - b[0]) <= 2 and abs(a[1] - b[1]) <= 2 for a, b in zip(back, start)), \
            'la carte ne revient pas à sa vue de départ au second clic'

    def observatory_home(page):
        # Le site de l'observatoire et ceux de ses partenaires s'ouvrent dans un nouvel onglet (Lou, 2026-11-15)
        outward = page.locator('.observatory-head a.external-link, .partner-list a')
        for i in range(outward.count()):
            link = outward.nth(i)
            assert link.get_attribute('target') == '_blank' and 'noopener' in (link.get_attribute('rel') or ''), \
                f'{link.get_attribute("href")} ne s’ouvre pas dans un nouvel onglet'
        stations_map(page)
        map_legend(page, '.stations-map-site:not([disabled])',
                   lambda item, s: int(item.get_attribute('data-map-site')) in s['sites'])
        map_zoom(page, '.stations-map-site:not([disabled])',
                 lambda item, s: int(item.get_attribute('data-map-site')) in s['sites'], closer=False)
        toggle = page.locator('.read-more-toggle').first
        if toggle.count():
            text = page.locator('.read-more:not(.read-more-short)').first
            before = text.bounding_box()['height']
            toggle.click()
            assert text.bounding_box()['height'] > before, 'une description repliée ne se déplie pas'
        # Le chevron d'un site qui a des chroniques mène à la recherche de ses données (Lou, 2026-11-25)
        arrow = page.locator('.stations-map-pill a.stations-map-page').first
        assert arrow.count(), 'aucun site avec son chevron sous la carte'
        assert arrow.get_attribute('aria-label'), 'le chevron d’un site n’a pas de nom'
        href = arrow.get_attribute('href')
        assert 'nos-donnees?site=' in href, href
        arrow.scroll_into_view_if_needed()
        with page.expect_navigation():
            arrow.click()
        assert '/nos-donnees' in page.url, f'le chevron d’un site mène à {page.url}'

    def portal_home(page):
        stations_map(page)
        map_legend(page, '.observatory-card',
                   lambda item, s: s['observatoire'] == item.get_attribute('data-map-observatoire'))
        map_zoom(page, 'button.stations-map-site[data-map-observatoire]:not([disabled])',
                 lambda item, s: s['observatoire'] == item.get_attribute('data-map-observatoire'))
        # La flèche de chaque pastille mène à la page de l'observatoire (Lou, 2026-11-25) : un nom pour les lecteurs
        # d'écran, une cible d'au moins 24 pixels de côté (WCAG 2.2, 2.5.8)
        pills = page.locator('.stations-map-pill')
        assert pills.count() == page.locator('button.stations-map-site[data-map-observatoire]').count(), \
            'une pastille d’observatoire sans sa flèche'
        # Survoler le chevron garde allumées les stations de sa pastille (Lou, 2026-11-25)
        stations = json.loads(page.locator('.stations-map').first.get_attribute('data-stations'))
        pill = pills.filter(has=page.locator('button:not([disabled])')).first
        name = pill.locator('button').get_attribute('data-map-observatoire')
        page.mouse.move(2, 2)  # arriver de l'extérieur : l'étape d'avant laisse la souris sur une pastille
        page.wait_for_timeout(200)
        pill.locator('a.stations-map-page').hover()
        page.wait_for_timeout(200)
        lit = page.locator('.stations-map path.leaflet-interactive[fill-opacity="1"]').count()
        wanted = sum(s['observatoire'] == name for s in stations)
        assert lit == wanted, f'chevron de {name} survolé : {lit} stations allumées pour {wanted}'
        arrow = pills.first.locator('a.stations-map-page')
        assert arrow.get_attribute('aria-label'), 'la flèche d’une pastille n’a pas de nom'
        box = arrow.bounding_box()
        assert box['width'] >= 24 and box['height'] >= 24, f'flèche de {box["width"]:.0f} × {box["height"]:.0f} pixels'
        href = arrow.get_attribute('href')
        with page.expect_navigation():
            arrow.click()
        # /X/home, l'adresse des fiches, renvoie vers /X/
        assert page.url.endswith(href.removesuffix('home')), f'la flèche mène à {page.url}, et non à {href}'

    s.step('carte des stations de l’observatoire', f'/{SLUG}/', observatory_home)

    # Sur un téléphone, les deux barres de l'en-tête se replient sous un bouton de menu (Lou, 2026-11-23). Un téléphone
    # émulé, dans un contexte à lui qui reprend les cookies de la session : une fenêtre rétrécie ne lit pas la balise
    # viewport, et la page passerait alors qu'un vrai téléphone la rend sur 980 pixels (dev/browser/README.md)
    def phone_menu(page):
        phone = page.context.browser.new_context(viewport={'width': 390, 'height': 800}, is_mobile=True, has_touch=True,
                                                 device_scale_factor=3, locale='fr-FR')
        try:
            phone.add_cookies(page.context.cookies())
            blank = c.png_pixel()
            phone.route('https://data.geopf.fr/**', lambda route: route.fulfill(status=200, content_type='image/png', body=blank))
            mobile = phone.new_page()
            mobile.goto(page.url, wait_until='networkidle')
            assert mobile.evaluate('window.innerWidth') == 390, \
                f"rendue sur {mobile.evaluate('window.innerWidth')} pixels, et non à la largeur de l'écran"
            toggle = mobile.locator('#header .navbar-toggle')
            assert toggle.is_visible(), 'pas de bouton de menu'
            assert not mobile.locator('#navbar').is_visible(), 'les barres sont ouvertes avant le bouton'
            toggle.tap()
            visible(mobile, '#navbar')
            assert mobile.locator('#userbar').is_visible(), 'la barre du compte reste fermée'
            assert toggle.get_attribute('aria-expanded') == 'true', 'aria-expanded ne suit pas'
            assert mobile.evaluate('document.documentElement.scrollWidth') <= 390, 'la page déborde en largeur'
        finally:
            phone.close()
        # Sur un écran large, plus de bouton, les barres ouvertes
        page.reload(wait_until='networkidle')
        assert not page.locator('#header .navbar-toggle').is_visible(), 'bouton de menu sur un écran large'
        assert page.locator('#navbar').is_visible() and page.locator('#userbar').is_visible(), 'barres fermées sur un écran large'

    s.step('en-tête sur un téléphone : le menu replié, puis ouvert', f'/{SLUG}/', phone_menu)
    s.step('carte des stations du portail', '/', portal_home)

    def complex_viewer(page):
        page.locator('.set-min').first.click()
        page.locator('.set-max').nth(1).click()
        page.locator('a.submit.validated').first.click()
        visible(page, 'button.add-pane', timeout=60000)
        page.locator('button.add-pane').click()
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(1000)

    s.step('visualiseur, ajout d’un panneau', f'/{SLUG}/viewer', complex_viewer)

    def language(page):
        # « FR EN » dans la barre, la langue de la page en gras, l'autre en lien (Lou, 2026-11-15)
        visible(page, '.lang-switch .lang-current:text-is("FR")')
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('.lang-switch a[href*="select_lang/en"]').click()
        visible(page, 'text=Specifications')
        page.goto(f'{SITE}/{SLUG}/station/{station}', wait_until='networkidle')
        visible(page, 'text=Specifications')

    s.step('passage en anglais depuis une page, qui tient à la suivante', f'/{SLUG}/station/{station}', language)
    s.step('retour en français', '/select_lang/fr', lambda p: visible(p, 'body'))


def open_export(page):
    """Ouvre la fenêtre d'export d'une chronique, dates comprises."""
    page.locator('[data-target^="#export-"], a[href^="#export-"]').first.click()
    visible(page, '.modal.in [name=exportFormat]')


def open_data_steps(s, station, chronique, console, hidden):
    """L'ouverture des données, vue sans compte : un export jusqu'au fichier, et une chronique cachée refusée."""
    chronique_page = f'/{SLUG}/{station}/{chronique}'

    def export_to_file(page, fmt='Bdoh'):
        open_export(page)
        page.locator('.modal.in [name=exportFormat]').select_option(fmt)
        assert page.locator('.modal.in .export-licence').is_visible(), 'la licence n’est pas dite'
        assert page.locator('.modal.in [name=termsOfUses]').count() == 0, 'conditions à cocher sur une chronique visible'
        page.locator('.modal.in .start').fill('01/01/2024 00:00')
        page.locator('.modal.in .end').fill('01/02/2024 00:00')
        page.locator('.modal.in .end').press('Tab')
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('.modal.in input[type=submit]').click()
        assert re.search(r'/mesure/export/\d+/\w+$', page.url), f'pas de page de suivi : {page.url}'
        c.drain(console, 'bdoh:jobs:run', BASE)
        page.reload(wait_until='networkidle')
        # Le navigateur note un téléchargement comme une navigation abandonnée : seules les erreurs qu'il ajoute s'effacent
        known = len(s.problems)
        with page.expect_download() as download:
            page.locator('#export-card a[href$="/file"]').click()
        # Le nom de l'archive dit ce qu'elle contient (dev/plans/2026-11-13_fair-exports.md)
        name = download.value.suggested_filename
        safe = lambda text: re.sub(r'[^A-Za-z0-9-]+', '-', text).strip('-')
        assert re.fullmatch(rf'BDOH-export_obs-{SLUG}_sta-{re.escape(safe(station))}_chr-{re.escape(safe(chronique))}_type-identical'
                            rf'_format-{fmt.lower()}_period-20240101-20240201_on-\d{{8}}\.zip', name), f'nom {name}'
        saved = OUT / f'export-sans-compte-{fmt.lower()}.zip'
        download.value.save_as(saved)
        del s.problems[known:]
        archive = zipfile.ZipFile(saved)
        names = archive.namelist()
        assert any('Licence-Ouverte' in name for name in names), f'pas de licence dans le zip : {names}'
        # Deux README, en français et en anglais, quelle que soit la langue de l'export (Lou, 2026-11-19)
        assert {'README_fr.txt', 'README_en.txt'} <= set(names) and 'Report.txt' not in names, f'pas de README : {names}'
        if fmt == 'Csv':
            wanted = {f'{station}_{chronique}.csv', 'meta_series.csv', 'meta_station.csv', 'meta_quality.csv', 'csv-metadata.json'}
            assert wanted <= set(names), f'il manque {wanted - set(names)}'
            header = archive.read(f'{station}_{chronique}.csv').decode().splitlines()[0]
            assert header == 'station,series,parameter,time,time_end,value,unit,quality,value_min,value_max', f'en-tête {header}'
        else:
            assert any(name.endswith('.txt') and not name.startswith('README_') for name in names), f'pas de données dans le zip : {names}'

    s.step('export sans compte, jusqu’au fichier', chronique_page, export_to_file)
    s.step('export CSV sans compte, jusqu’au fichier', chronique_page, lambda page: export_to_file(page, 'Csv'))

    def signup(page, address):
        field = lambda name: page.locator(f'form.signup-form [name$="[{name}]"]')
        field('email').fill(address)
        field('prenom').fill('Camille')
        field('nom').fill('Attente')
        if not field('organisme').input_value():
            field('organisme').fill('Organisme essai')
        field('categorie').select_option(index=1)
        with page.expect_navigation(wait_until='load'):
            page.locator('form.signup-form button[type=submit]').click()
        assert page.locator('[data-login-wait] [name=code]').is_visible(), 'la page n’attend pas le code'

    def exported_by(address):
        return c.query(BASE, f"""SELECT count(*) FROM historique h JOIN utilisateur u ON u.id = h.auteur_id
                                  WHERE u.email = '{address}' AND h.dtype = 'donneesExport'""", c.NEW_SERVER)[0][0]

    def create_and_export(page):
        """« Créer un compte et exporter », en deux étapes (Lou, 2026-12-12) : la création du compte, puis le
        téléchargement. Le lien du courriel, ouvert dans un autre onglet, connecte ce navigateur, et la page de
        l'étape 1 passe d'elle-même à l'étape 2 (dev/plans/2026-12-14_export-path.md)."""
        open_export(page)
        with page.expect_navigation(wait_until='load'):
            page.locator('.modal.in button[name=account]').click()
        assert page.url.endswith('/signup'), f'pas d’étape de création du compte : {page.url}'
        address = f"creer-{datetime.datetime.now():%Y%m%d%H%M%S}@example.invalid"
        signup(page, address)
        tab = page.context.new_page()
        tab.goto(SITE + c.link_path(c.mailed_link(address)), wait_until='load')
        assert 'Connexion réussie' in tab.locator('h1').inner_text(), 'le lien n’a pas connecté ce navigateur'
        tab.close()
        page.wait_for_url(re.compile(r'\?step=2$'), timeout=15000)
        c.drain(console, 'bdoh:jobs:run', BASE)
        page.wait_for_selector('#export-card[data-state="finished"]', timeout=30000)
        side = page.locator('.export-side').inner_text()
        assert 'Exporté avec votre compte' in side, f'pas d’export du compte : {side[:200]}'
        assert exported_by(address) != '0', 'l’export n’a pas rejoint le compte'

    # Les deux chemins connectent le navigateur au compte créé : la session « sans compte » oublie ses cookies après
    # chacun, même en échec, pour que les étapes suivantes restent sans compte. La page reste celle de la fin de l'étape,
    # pour sa capture.
    def logged_out(check):
        def run(page):
            try:
                check(page)
            finally:
                page.context.clear_cookies()
        return run

    s.step('« Créer un compte et exporter », le lien dans un autre onglet', chronique_page, logged_out(create_and_export))

    def export_then_account(page):
        """« Exporter », puis le compte sur la page de téléchargement : le formulaire garde sa saisie pendant que la
        page se met à jour, le code tapé sur place connecte, et l'export rejoint le compte."""
        open_export(page)
        page.locator('.modal.in .start').fill('01/01/2024 00:00')
        page.locator('.modal.in .end').fill('01/02/2024 00:00')
        page.locator('.modal.in .end').press('Tab')
        with page.expect_navigation(wait_until='networkidle'):
            page.locator('.modal.in .export-submit').click()
        page.locator('[data-signup-open]').click()
        field = lambda name: page.locator(f'[data-signup-form] [name$="[{name}]"]')
        assert field('email').is_visible(), 'le formulaire d’inscription ne s’ouvre pas'
        field('organisme').fill('Organisme essai')
        c.drain(console, 'bdoh:jobs:run', BASE)
        page.wait_for_selector('#export-card[data-state="finished"]', timeout=30000)
        assert field('organisme').input_value() == 'Organisme essai', 'la mise à jour de la page a effacé la saisie'
        address = f"attente-{datetime.datetime.now():%Y%m%d%H%M%S}@example.invalid"
        signup(page, address)
        page.locator('[data-login-wait] [name=code]').fill(c.mailed_code(address))
        with page.expect_navigation(wait_until='load'):
            page.locator('.login-code-form button[type=submit]').click()
        side = page.locator('.export-side').inner_text()
        assert 'Exporté avec votre compte' in side, f'pas d’export du compte : {side[:200]}'
        assert exported_by(address) != '0', 'l’export n’a pas rejoint le compte'
        # « Mes téléchargements » retrouve l'export rattaché, avec son lien, et « Relancer » le refait (Lou, 2026-12-14)
        page.goto(f'{SITE}/{SLUG}/mesure/exports', wait_until='load')
        rows = page.locator('table.export-history tbody tr')
        assert rows.count() == 1 and rows.first.get_attribute('data-state') == 'finished' \
            and rows.first.locator('a[href$="/file"]').count() == 1, f'Mes téléchargements : {rows.count()} ligne(s)'
        with page.expect_navigation(wait_until='load'):
            rows.first.locator('.export-history-again button').click()
        assert rows.count() == 2 and rows.first.get_attribute('data-state') == 'waiting', 'Relancer n’a pas refait l’export'

    s.step('« Exporter », puis le compte et son code sur la page de téléchargement', chronique_page, logged_out(export_then_account))

    if hidden:
        def refused(page):
            response = page.goto(f'{SITE}/{hidden[0]}/{hidden[1]}/{hidden[2]}', wait_until='networkidle')
            assert response.status == 403, f'statut {response.status}'
            s.problems.clear()  # ce refus est celui qu'on attend, pas une erreur de la page

        s.step('chronique cachée refusée', None, refused)


def hidden_export_step(s, hidden):
    """Un compte qui a le droit : la fenêtre d'export d'une chronique cachée garde ses conditions à cocher."""
    def terms(page):
        open_export(page)
        assert page.locator('.modal.in [name=termsOfUses]').count() == 1, 'pas de conditions à cocher'
        assert page.locator('.modal.in .export-licence').count() == 0, 'la licence ouverte sur une chronique cachée'

    s.step('chronique cachée, fenêtre d’export', f'/{hidden[0]}/{hidden[1]}/{hidden[2]}', terms)


def field_group(page, name):
    """Le bloc d'un champ de formulaire Sonata, par la fin de son identifiant."""
    return page.locator(f'[id^="sonata-ba-field-container-"][id$="_{name}"]')


def open_select(page, name, typed=None):
    """Ouvre la liste select2 d'un champ et rend le nombre de choix proposés."""
    field_group(page, name).locator('.select2-container').first.click()
    if typed:
        page.locator('.select2-container--open input.select2-search__field').first.fill(typed)
        page.wait_for_timeout(1500)  # la recherche de communes passe par le serveur
    results = page.locator('.select2-container--open .select2-results__option')
    results.first.wait_for(state='visible', timeout=20000)
    if 'select2-results__message' in (results.first.get_attribute('class') or ''):
        page.keyboard.press('Escape')
        return 0
    count = results.count()
    page.keyboard.press('Escape')
    return count


def manager_steps(s, oid, station, chronique_id, chronique_page, dataset, import_file):
    base = f'/{SLUG}/admin'

    def export_modal(page):
        page.locator('[data-target^="#export-"], a[href^="#export-"]').first.click()
        visible(page, 'select[name=exportFormat], [name=exportFormat]')
        formats = page.locator('[name=exportFormat]').first.evaluate('e => [...(e.options || [])].map(o => o.value)')
        assert 'Vigilance' not in formats, f'formats : {formats}'
        visible(page, '[name=timezone]')

    s.step('fenêtre d’export', chronique_page, export_modal)
    s.step('tableau de bord', f'{base}/dashboard', lambda p: visible(p, '.content'))
    s.step('liste des stations', f'{base}/station/list', lambda p: visible(p, 'table tbody tr'))

    def station_form(page):
        assert open_select(page, 'sites') > 0, 'aucun site proposé'
        assert open_select(page, 'commune', 'Coll') > 0, 'aucune commune trouvée'

    s.step('station : sites et recherche de commune', f'{base}/station/{station}/edit', station_form)

    def station_save(page):
        page.locator('button[name=btn_update_and_edit]').click()
        page.wait_for_load_state('networkidle')
        visible(page, '.alert-success, .toast-success, #toast-container')

    s.step('station : enregistrée', f'{base}/station/{station}/edit', station_save)
    s.step('station : création', f'{base}/station/create', lambda p: visible(p, 'form'))

    def chronique_form(page):
        assert open_select(page, 'parametre') > 0, 'aucun paramètre proposé'
        assert open_select(page, 'milieu') > 0, 'aucun milieu proposé'
        visible(page, 'text=Période couverte')

    s.step('chronique : listes de choix', f'{base}/chroniquecontinue/{chronique_id}/edit', chronique_form)

    def add_producer(page):
        group = field_group(page, 'producteur')
        group.locator('a.sonata-ba-action:has-text("Créer")').first.click()
        visible(page, '.modal.in form')
        page.wait_for_load_state('networkidle')

    s.step('chronique : créer un producteur (fenêtre)', f'{base}/chroniquecontinue/{chronique_id}/edit', add_producer)

    def pick_doi(page):
        group = field_group(page, 'doi')
        group.locator('a.sonata-ba-action[title="Liste"]').first.click()
        visible(page, '.modal.in table tbody tr')
        page.locator('.modal.in table tbody tr a').first.click()
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(800)
        assert group.locator('.inner-field-short-description').first.inner_text().strip(), 'description vide'

    s.step('jeu de données : choisir un DOI par sa liste', f'{base}/dataset/{dataset}/edit', pick_doi)
    s.step('observatoire : éditeur de texte', f'{base}/observatoire/{oid}/edit', lambda p: visible(p, '.trumbowyg-box'))

    def measure_import(page):
        page.locator('select[name="file-format"]').select_option('Bdoh')
        page.locator('input[type=file]').first.set_input_files(import_file)
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(1500)

    s.step('import de mesures : choix du fichier', f'{base}/mesure/import', measure_import)
    s.step('import de points de contrôle', f'{base}/controle/import', lambda p: visible(p, 'form'))
    s.step('import de shapefiles', f'{base}/shape/import', lambda p: visible(p, 'form'))
    s.step('transformations', f'{base}/transformation', lambda p: visible(p, 'select'))
    s.step('conversion', f'{base}/conversion', lambda p: visible(p, 'form'))

    def history(page):
        visible(page, '.nav-tabs')
        page.locator('.nav-tabs a.dropdown-toggle').first.click()
        page.locator('.nav-tabs a[href="#adminStation"]').click()
        page.wait_for_timeout(500)
        visible(page, '#adminStation.active')

    s.step('historique : onglets', f'/{SLUG}/historique/recent', history)


def partner_order_steps(s, slug):
    """Le rang d'un partenaire, donné dans la liste de l'administration, fait sa place sur l'accueil (Lou, 2026-12-13) :
    le dernier, au rang 1, passe en tête, et les autres, sans rang, gardent leur ordre."""
    names = []

    def home_order(page):
        return [t.strip() for t in page.locator('.partner-list li').all_text_contents()]

    def before(page):
        names.extend(home_order(page))
        assert len(names) >= 2, f'partenaires de l’accueil : {names}'

    s.step('partenaires : l’ordre de l’accueil', f'/{slug}/', before)

    def give_rank(page):
        row = page.locator('table tbody tr').filter(has=page.get_by_role('link', name=names[-1], exact=True))
        assert row.count() == 1, f'{row.count()} lignes pour {names[-1]}'
        assert row.locator('.x-editable').count() == 1, 'rang non modifiable dans la liste'
        # Sonata ne montre le crayon d'une case vide qu'au survol de sa ligne
        row.hover()
        row.locator('.x-editable').first.click()
        page.locator('.editable-input input').first.fill('1')
        with page.expect_response(lambda r: 'set-object-field-value' in r.url) as response:
            page.locator('.editable-submit').first.click()
        assert response.value.ok, f'{response.value.status} {response.value.url}'
        name = names[-1].replace("'", "''")
        rank = one(f"""SELECT p.display_order FROM partenaire p JOIN observatoire o ON o.id = p.observatoire_id
                       WHERE o.slug = '{slug}' AND p.nom = '{name}'""")
        assert str(rank) == '1', f'rang en base : {rank}'

    s.step('partenaires : un rang donné dans la liste de l’administration', f'/{slug}/admin/partenaire/list', give_rank)

    def after(page):
        order = home_order(page)
        assert order == [names[-1], *names[:-1]], f'ordre de l’accueil : {order}, attendu {[names[-1], *names[:-1]]}'

    s.step('partenaires : l’accueil suit le rang', f'/{slug}/', after)


def admin_steps(s, hidden):
    s.step('couleurs (sélecteurs)', f'/{SLUG}/admin/colors', lambda p: visible(p, 'form'))
    if hidden:
        hidden_export_step(s, hidden)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--only', default='', help='ne garder que les étapes qui contiennent ce texte')
    args = parser.parse_args()

    OUT.mkdir(parents=True)
    c.copy_base(TEMPLATE, BASE)
    results = []
    with c.new_on(BASE, TEMPLATE, 'MAILER_DSN=smtp://mailpit:1025') as console, sync_playwright() as playwright:
        # Les limites de fréquence comptent d'une passe à l'autre : compare.py accounts les épuise
        subprocess.run([*console, 'cache:pool:clear', 'cache.rate_limiter', '--env=prod'], check=True, capture_output=True)
        oid = one(f"SELECT id FROM observatoire WHERE slug = '{SLUG}'")
        visible_chronique = f"""SELECT st.code, ch.code, ch.id FROM chronique ch JOIN station st ON st.id = ch.station_id
            JOIN stations_sites ss ON ss.station_id = st.id JOIN siteexperimental si ON si.id = ss.site_id
            WHERE si.observatoire_id = {oid} AND ch.estvisible AND ch.dtype = 'continue' AND ch.nbmesures > 0
            ORDER BY ch.nbmesures DESC LIMIT 1"""
        station_code, chronique_code, chronique_id = c.query(BASE, visible_chronique, c.NEW_SERVER)[0]
        station_id = one(f"SELECT id FROM station WHERE code = '{station_code}'")
        dataset = one(f'SELECT id FROM dataset WHERE observatoire_id = {oid} ORDER BY id LIMIT 1')
        manager = one(f"""SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
            WHERE r.observatoire_id = {oid} AND r.valeur = 'gestionnaire' AND u.roleadmin IS NULL
              AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""")

        def signed_in(label, email):
            session = Session(browser, label, args.only, results)
            login_with_console(session.page, console, email, SLUG)
            return session

        # Un fichier d'import au format BDOH, pour une période sans mesures (2020)
        unite = one(f'SELECT u.libelle FROM unite u JOIN chronique ch ON ch.unite_id = u.id WHERE ch.id = {chronique_id}')
        quality = one(f"""SELECT q.code FROM mesure m JOIN qualite q ON q.id = m.qualite_id
                           WHERE m.chronique_id = {chronique_id} LIMIT 1""")
        import_file = OUT / 'import.txt'
        import_file.write_text('Station;Fuseau;Chronique;Unite\n' + f'{station_code};UTC+01;{chronique_code};{unite}\n'
                               + 'DateHeure;Valeur;Qualite\n' + ''.join(f'2020-03-0{d} 12:00:00;1.5;{quality}\n' for d in range(1, 6)))

        # Une chronique d'une autre sorte, pour son graphique : (observatoire, station, chronique) ; et une cachée
        other_kind = lambda where: (c.query(BASE, f"""SELECT o.slug, st.code, ch.code FROM chronique ch JOIN station st ON st.id = ch.station_id
            JOIN stations_sites ss ON ss.station_id = st.id JOIN siteexperimental si ON si.id = ss.site_id
            JOIN observatoire o ON o.id = si.observatoire_id
            WHERE {where} AND ch.nbmesures > 0 ORDER BY ch.nbmesures DESC, ch.id LIMIT 1""", c.NEW_SERVER) or [None])[0]
        hidden = other_kind('NOT ch.estvisible')

        browser = playwright.chromium.launch()
        anonymous = Session(browser, 'sans compte', args.only, results)
        public_steps(anonymous, station_code, chronique_code)
        open_data_steps(anonymous, station_code, chronique_code, console, hidden)
        for label, where in (('discontinue', "ch.estvisible AND ch.dtype = 'discontinue'"), ('calculée', "ch.estvisible AND ch.dtype = 'calculee'")):
            found = other_kind(where)
            if found:
                anonymous.step(f'chronique {label}, graphique', f'/{found[0]}/{found[1]}/{found[2]}', chart_step)
        # La plus fournie des continues visibles : allégée sur toute sa durée
        found = other_kind("ch.estvisible AND ch.dtype = 'continue'")
        if found:
            anonymous.step('graphique à la semaine, axe dans le graphique, et seuil de la bulle de l’allègement',
                           f'/{found[0]}/{found[1]}/{found[2]}', axis_step)
        gaps = c.query(BASE, GAPS_CHRONIQUE, c.NEW_SERVER)
        if gaps:
            slug, station, code, first, last = gaps[0]
            periods = [(month(int(first)), month(int(first), last=True)), (month(1), month(12, last=True)),
                       (month(int(last)), month(int(last), last=True))]
            anonymous.step('graphique, lacunes en bandes d’une période à l’autre', f'/{slug}/{station}/{code}',
                           gap_bands_step(periods))
        managing = signed_in('gestionnaire', manager)
        chronique_page = f'/{SLUG}/{station_code}/{chronique_code}'
        public_steps(managing, station_code, chronique_code)
        manager_steps(managing, oid, station_id, chronique_id, chronique_page, dataset, str(import_file))
        admin = one("""SELECT email FROM utilisateur WHERE roleadmin = 'FCT'
                        AND (finacces IS NULL OR finacces > now()) ORDER BY id LIMIT 1""")
        admin_session = signed_in('administrateur', admin)
        admin_steps(admin_session, hidden)
        # L'ordre des partenaires : un observatoire qui en a au moins deux, et l'un de ses gestionnaires
        ranked = c.query(BASE, """SELECT o.slug, u.email FROM observatoire o
            JOIN role r ON r.observatoire_id = o.id AND r.valeur = 'gestionnaire' JOIN utilisateur u ON u.id = r.utilisateur_id
            WHERE u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now())
              AND (SELECT count(*) FROM partenaire p WHERE p.observatoire_id = o.id) >= 2
            ORDER BY o.slug, u.id LIMIT 1""", c.NEW_SERVER)
        if ranked:
            partner_order_steps(signed_in('gestionnaire des partenaires', ranked[0][1]), ranked[0][0])

        # Les parcours : de bout en bout, comme les ferait quelqu'un (journeys.py)
        trip = j.Trip(BASE, SITE, SLUG, console, lambda label: Session(browser, label, args.only, results), one, OUT)
        trip.follow_console_link = lambda page, email, slug: login_with_console(page, console, email, slug)
        email, newcomer = j.new_account(trip)
        j.closed_series(trip, email, newcomer)
        j.favorites(trip, email, newcomer)
        j.return_after_login(trip, chronique_page)
        j.hidden_observatory(trip)
        j.manager_work(trip, managing, station_code, chronique_code, chronique_id, unite, quality)
        j.control_points(trip, managing, station_code, chronique_code, chronique_id, unite, quality)

        sessions = {SLUG: managing}

        def session_for(slug):
            if slug not in sessions:
                boss = one(f"""SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
                    WHERE o.slug = '{slug}' AND r.valeur = 'gestionnaire' AND u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""")
                sessions[slug] = Session(browser, f'gestionnaire de {slug}', args.only, results)
                login_with_console(sessions[slug].page, console, boss, slug)
            return sessions[slug]

        j.calculations(trip, session_for)
        j.scale_import(trip, session_for)
        j.jobs_page(trip, admin_session)

        # Tout parcourir, comme quelqu'un de curieux, et chaque formulaire de l'administration
        for session in (managing, admin_session, anonymous):
            session.site, session.out = SITE, OUT
        j.crawl(anonymous, SITE, f'/{SLUG}/', 'sans compte', 250)
        j.crawl(managing, SITE, f'/{SLUG}/', 'gestionnaire', 250)
        j.every_admin_form(managing, SLUG)
        j.every_admin_form(admin_session, SLUG)

        # Le visualiseur construit en HTML la liste des stations de sa fenêtre de choix, et la bulle du titre d'une
        # chronique (pour le saut de ligne de sa traduction) : le nom de la station s'y échappe (selector/index.js,
        # y-axis/index.js ; dev/local/security.md). Il ne lit pas son adresse (son état est en commentaire depuis
        # l'ancien, « marche trop mal ») : la chronique s'y choisit comme le ferait quelqu'un. En dernier, la base
        # étant changée.
        one(f"UPDATE station SET nom = nom || ' <i>essai</i>' WHERE code = '{station_code}' RETURNING id")

        def escaped_title(page):
            page.locator('.set-min').first.click()
            page.locator('.set-max').nth(1).click()
            page.locator('a.submit.validated').first.click()
            visible(page, 'button.select', timeout=60000)
            page.locator('button.select').first.click()
            dialog = '.selector.modal.in'
            station = page.locator(f'{dialog} .stations li.station.has-measures', has_text=f' - {station_code}').first
            station.wait_for(timeout=60000)
            assert '<i>essai</i>' in station.inner_text(), f'liste des stations : {station.inner_text()}'
            assert page.locator(f'{dialog} .stations li.station i').count() == 0, 'le nom rendu en HTML dans la liste'
            station.click()
            series = page.locator(f'{dialog} .chroniques li.chronique.has-measures').first
            series.wait_for()
            # Glisser la chronique dans la sélection, par petits pas : jQuery UI suit les mouvements de la souris
            series.hover()
            page.mouse.down()
            target = page.locator(f'{dialog} .selection .list').bounding_box()
            page.mouse.move(target['x'] + target['width'] / 2, target['y'] + 10, steps=20)
            page.mouse.up()
            page.locator(f'{dialog} button.confirm').click()
            visible(page, '.chronique .title', timeout=60000)
            page.wait_for_load_state('networkidle')
            titles = page.locator('.chronique .title').evaluate_all(
                'els => els.map(e => e.getAttribute("data-original-title") || e.getAttribute("title") || "")')
            assert any('&lt;i&gt;essai&lt;/i&gt;' in title for title in titles), f'bulle : {titles}'
            assert not any('<i>essai' in title for title in titles), f'bulle en HTML : {titles}'
            assert page.locator('.tooltip i:text-is("essai")').count() == 0, 'le nom rendu en HTML'

        anonymous.step('visualiseur, nom de station échappé dans la liste et dans la bulle du titre',
                       f'/{SLUG}/viewer', escaped_title)
        browser.close()

    failed = [r for r in results if r[1]]
    noisy = [r for r in results if r[2] and not r[1]]
    summary = (f'{len(results)} étapes : {len(results) - len(failed) - len(noisy)} sans problème, '
               f'{len(noisy)} avec des erreurs relevées, {len(failed)} en échec.')
    print(f'\n{summary} Captures : {OUT}')
    # Le bilan reste à côté des captures, comme rapport.txt de compare.py : celui du 19 novembre au soir, qui ne
    # s'écrivait qu'à l'écran, s'était perdu avec ses deux étapes en échec
    lines = [summary, '']
    for number, (title, failure, problems) in enumerate(results, 1):
        lines.append(f"{number:3d} {'échec' if failure else 'erreurs' if problems else 'ok':8s} {title}")
        lines += [f'      {line}' for line in ([failure] if failure else []) + problems]
    (OUT / 'rapport.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return 1 if failed or noisy else 0


if __name__ == '__main__':
    sys.exit(main())
