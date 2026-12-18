#!/usr/bin/env python3
"""L'activité de BDOH, lue dans les journaux d'Apache de la VM (dev/plans/2026-12-18_activity.md).

  sudo python3 activity.py             l'écran, plus fin quand la fenêtre est plus large (100, 130, 190 colonnes)
  sudo python3 activity.py --watch     rafraîchi toutes les 30 s (Ctrl-C pour sortir)
  dev/activity/demo.py                 le même écran, sur des visiteurs inventés

Ne lit que les journaux, n'écrit rien. Les adresses IP ne vivent qu'en mémoire : seuls des comptes s'affichent.
Deux journaux : celui de devant (tout ce qui arrive) et celui de BDOH (ce qu'Anubis laisse entrer). Un visiteur : une
adresse et un navigateur, dans la journée, qui a ouvert une page de BDOH, robots de la liste de COUNTER écartés.
"""
import argparse, glob, gzip, math, re, shutil, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
from panels import bars, beside, gauge, heatmap, number, paint, panel, scatter, spark

LINE = re.compile(r'(\S+) \S+ .*?\[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3}) \S+ "((?:[^"\\]|\\.)*)" "((?:[^"\\]|\\.)*)"')
# Ce qu'une page charge d'elle-même, ou l'attente d'un export, n'est pas une page ouverte
NOT_A_PAGE = re.compile(r'/(assets|bundles|css|documents|fonts|images|uploads|translations|\.well-known|\.within\.website)/'
                        r'|/[^/]+\.(txt|ico|png|php)$|/(measures|overview|viewer/load)$|/select_lang/|/mesure/export/.')
OBS = re.compile(r'/([A-Z0-9_-]+)(?:/|$)')
SERIES = re.compile(r'/[A-Z0-9_-]+/[A-Z0-9_-]+/[A-Z0-9_-]+/?$')
EXPORT = re.compile(r'/[A-Z0-9_-]+/mesure/export$')
SECRET = re.compile(r'/[^/]*(?:@|%40)[^/]*|/[A-Za-z0-9_-]{24,}(?=/|$)')   # une adresse e-mail, un jeton d'export
DAYS = 15                 # les jours que gardent les journaux, aujourd'hui compris
WEEK = 'lun mar mer jeu ven sam dim'.split()
LONG = 'lundi mardi mercredi jeudi vendredi samedi dimanche'.split()
MONTHS = 'janvier février mars avril mai juin juillet août septembre octobre novembre décembre'.split()


@lru_cache(4096)
def minute(text, zone):
    return datetime.strptime(text + zone, '%d/%b/%Y:%H:%M%z').astimezone()


def read(path):
    for name in glob.glob(path + '*'):
        with (gzip.open if name.endswith('.gz') else open)(name, 'rt', errors='replace') as f:
            for line in f:
                if m := LINE.match(line):
                    ip, when, method, target, status, referer, agent = m.groups()
                    yield ip, minute(when[:17], when[-5:]), method, target.split('?')[0], int(status), referer, agent


def short(text, width):
    return text if len(text) < width else text[:width - 2] + '»'


def change(now, before):
    return f'{(now / before - 1) * 100:+.0f} %' if before else ''


def hour(h):
    return f'{int(h)} h' + (' 30' if h % 1 else '')


def period(a, b):
    day = lambda d: '1er' if d.day == 1 else d.day
    return f'du {day(a)} {MONTHS[a.month - 1] + " " if a.month != b.month else ""}au {day(b)} {MONTHS[b.month - 1]}'


def tile(v, inside):
    """Un mini-graphique : quatorze jours pleins, un trait entre les deux semaines."""
    k = max(1, (inside - 1) // 14)
    last, before, curve, total = sum(v[7:14]), sum(v[:7]), spark(v[:14], k), f'{number(sum(v[7:14]))} 7j'
    return [total + change(last, before).rjust(14 * k + 1 - len(total)), curve[:7 * k] + '│' + curve[7 * k:]]


def facts(visits, slots, size, days, now, inside):
    """Le grand graphique en une ligne, ou deux si la place manque."""
    if not visits:
        return ['Aucun visiteur']
    per_day = Counter(who[0] for who in visits)
    best = max(slots, key=lambda s: len(slots[s]))
    d, h = days[int(best * size // 24)], best * size % 24
    mean = lambda weekend: [per_day[x] for x in days[:-1] if (x.weekday() > 4) == weekend]
    week, end, last, today = mean(False), mean(True), days[-8], per_day[days[-1]]
    then = sum(who[0] == last and v[0].time() <= now.time() for who, v in visits.items())
    parts = [f'Pic {len(slots[best])}, {WEEK[d.weekday()]}. {d.day} à {hour(h)}', f'Semaine {sum(week) / len(week):.0f}/j', f'Week-end {sum(end) / len(end):.0f}/j',
             f"Aujourd'hui {today}" + (f', {change(today, then)} vs {WEEK[last.weekday()]}. dernier' if then else '')]
    longer = parts[:3] + [parts[3] + (' même heure' if then else '')]
    for texts in (longer, parts):
        gap = (inside - sum(map(len, texts))) // 3
        if gap >= 4:
            return [(' ' * min(gap, 8)).join(texts)]
    return ['    '.join(parts[:3]), parts[3]]


def screen(a, bots):
    now = datetime.now().astimezone()
    days = [(now - timedelta(n)).date() for n in range(DAYS - 1, -1, -1)]
    rank = {d: n for n, d in enumerate(days)}
    # Le grand graphique montre toujours les quinze jours : la fenêtre fixe la durée d'une barre, un jour en ayant un
    # nombre entier
    room = shutil.get_terminal_size((190, 50)).columns - 10
    size = min((s for s in (4, 3, 2, 1.5, 1, .5) if DAYS * 24 / s <= room), default=4)
    cell = int(24 / size)
    W = DAYS * cell + 10
    k, step = (2, 3) if W >= 174 else (1, 2)
    wing = 24 * step + 9
    is_bot = lru_cache(None)(lambda agent: bool(bots.search(agent)))

    visits, slots, hours = {}, defaultdict(set), defaultdict(set)   # visits : [première, dernière, pages, exports, étapes]
    obs, series, exports = defaultdict(lambda: defaultdict(set)), Counter(), Counter()
    kinds, broken = defaultdict(Counter), Counter()                # kinds : sorte -> jour -> nombre
    entered, stopped, origins = set(), defaultdict(set), defaultdict(set)
    for ip, when, method, path, status, _, agent in read(a.logs + '-app-access.log'):
        day = when.date()
        if day not in rank:
            continue
        entered.add((day, ip))
        page = status < 400 and not NOT_A_PAGE.search(path)
        if is_bot(agent):
            kinds['engines'][day] += page
            continue
        if status in (403, 429) or status >= 500:
            kinds[min(status, 500)][day] += 1
            if status >= 500:
                broken[SECRET.sub('/*', path)] += 1
        if not page:
            continue
        who = (day, ip, agent)
        v = visits.setdefault(who, [when, when, 0, 0, set()])
        v[0], v[1], v[2] = min(v[0], when), max(v[1], when), v[2] + 1
        slots[int((rank[day] * 24 + when.hour + when.minute / 60) // size)].add(who)
        if rank[day]:                                              # quatorze jours : chaque jour de la semaine, deux fois
            hours[when.weekday(), when.hour].add(who)
        if m := OBS.match(path):
            obs[m[1]][day].add(who)
            v[4].add('obs')
            if SERIES.match(path):
                series[m[1]] += 1
                kinds['series'][day] += 1
                v[4].add('series')
            elif method == 'POST' and EXPORT.match(path):
                exports[m[1]] += 1
                kinds['exports'][day] += 1
                v[3] += 1
    for ip, when, _, _, _, referer, _ in read(a.logs + '-access.log'):
        day = when.date()
        if day in rank:
            if (day, ip) not in entered:
                stopped[day].add(ip)
            elif (m := re.match(r'https?://(?:www\.)?([^/:]+)', referer)) and m[1] != a.host:
                origins[m[1]].add((day, ip))
    kinds['visitors'] = Counter(w[0] for w in visits)
    kinds['stopped'] = Counter({d: len(s) for d, s in stopped.items()})

    tiles = []
    for title, kind in (('VISITEURS', 'visitors'), ('CHRONIQUES', 'series'), ('EXPORTS', 'exports'), ('ROBOTS ARRÊTÉS', 'stopped'), ('ERREURS 500', 500)):
        each = (W - 4) // 5 + (len(tiles) < (W - 4) % 5)
        tiles.append(panel(title, tile([kinds[kind][d] for d in days], each - 4), each))
    out = beside(*tiles)

    top, rows = bars([len(slots[s]) for s in range(int(((DAYS - 1) * 24 + now.hour + now.minute / 60) // size) + 1)], 8)
    split = lambda row, sign: row[:7 * cell] + sign + row[7 * cell:]   # entre les deux semaines, comme les petits graphiques
    chart = [f'{top if not n else round(top / 2) if n == 4 and top > 3 else "":>4}┤{split(r, "│" if n == 7 else " ")}' for n, r in enumerate(rows)]
    chart += ['   0└' + split(('┬' + '─' * (cell - 1)) * DAYS, '┴'),
              '     ' + split(''.join(f'{WEEK[d.weekday()][0]}{d:%d}'.ljust(cell) for d in days), ' ')]
    out += panel('VISITEURS ACTIFS', chart + [''] + facts(visits, slots, size, days, now, W - 4), W, f'{period(days[0], days[-1])}, une barre = {hour(size)}')

    right = W - wing - 1
    heat = heatmap([[len(hours[d, h]) for h in range(24)] for d in range(7)], WEEK, step) + ['    ' + ''.join(f'{h} h'.ljust(3 * step) for h in range(0, 24, 3))]
    points = [((v[1] - v[0]).total_seconds() / 60, v[2], '×' if v[3] else '') for v in visits.values()]
    cloud = scatter(points, right - 10, 7, (0, 1, 5, 20, 60, 240), (1, 5, 25, 100, 400))
    out += beside(panel('QUAND', heat, wing, 'jour et heure', len(cloud)), panel('VISITES', cloud, right, 'pages / minutes, × export'))

    name = wing - 23 - DAYS * k
    rows = [f'{"":<{name}}{"visit.":>6} {"":<{DAYS * k}}{"chron.":>7}{"exp.":>5}']
    for o in sorted(obs, key=lambda o: -sum(map(len, obs[o].values())))[:8]:
        daily = [len(obs[o][d]) for d in days]
        rows.append(f'{short(o, name):<{name}}{number(sum(daily)):>6} {spark(daily, k)}{number(series[o]):>7}{exports[o]:>5}')
    reach = [('entrés', len(visits)), ('observatoire', sum('obs' in v[4] for v in visits.values())),
             ('chronique', sum('series' in v[4] for v in visits.values())), ('export', sum(v[3] > 0 for v in visits.values()))]
    side = [f'{n:<13}{number(v):>5} {gauge(v, len(visits), right - 24)}' for n, v in reach] + ['']
    best = sorted(((len(w), o) for o, w in origins.items()), reverse=True)[:4] or [(0, 'aucun lien')]
    side += [f'{short(o, 14):<13}{number(n):>5} {gauge(n, best[0][0], right - 24)}' for n, o in best]
    tall = max(len(rows), len(side))
    out += beside(panel('OBSERVATOIRES', rows, wing, '', tall), panel('PARCOURS ET ORIGINE', side, right, '', tall))

    watch = []
    for label, kind in (('500 erreur de BDOH', 500), ('403 accès réservé', 403), ('429 limite atteinte', 429), ('pages lues, moteurs', 'engines')):
        daily = [kinds[kind][d] for d in days]
        worst = '▲ {1} × {0}'.format(*broken.most_common(1)[0]) if kind == 500 and broken else ''
        watch.append(f'{label:<20}{number(sum(daily)):>6}  {spark(daily, k)}  {worst}')
    out += panel('À SURVEILLER', watch, W)
    active = sum(now - v[1] < timedelta(minutes=15) for v in visits.values())
    seen = max((v[1] for v in visits.values()), default=None)
    ago = int((now - seen).total_seconds() // 60) if seen else 0
    site = f' BDOH, {a.host}'
    date = f'{LONG[now.weekday()]} {now.day} {MONTHS[now.month - 1]} {now.year}, {now.hour} h {now:%M} '
    live = f' {active} visiteur{"s" * (active > 1)} en ce moment' + (f', le dernier il y a {ago} min' if seen and ago < 60 else f', le dernier il y a {ago // 60} h {ago % 60:02}' if seen else '')
    weeks = f' En haut : semaine {period(days[0], days[6])} │ semaine {period(days[7], days[13])}'
    weeks += ', son total et son évolution' if len(weeks) + 28 <= W else ''
    return '\n'.join([site + date.rjust(W - len(site)), live, weeks, ''] + out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--logs', default='/var/log/apache2/bdoh-prod')
    p.add_argument('--bots', default='/var/www/bdoh-prod/src/Irstea/BdohConsultBundle/Resources/counter-bots/counter_bots.txt')
    p.add_argument('--host', default='bdoh.inrae.fr')
    p.add_argument('--watch', action='store_true')
    a = p.parse_args()
    bots = re.compile('|'.join(l.strip() for l in open(a.bots) if l.strip() and l[0] != '#'), re.I)
    color = paint if sys.stdout.isatty() else str
    while True:
        text = color(screen(a, bots))
        print(('\x1b[2J\x1b[H' if a.watch else '') + text, flush=True)
        if not a.watch:
            return
        time.sleep(30)


try:
    main()
except KeyboardInterrupt:
    pass
