#!/usr/bin/env python3
"""L'écran de l'activité sur des visiteurs inventés : quinze jours de journaux, refaits à chaque lancement.

  dev/activity/demo.py [--watch]

De quoi retoucher l'écran sans la VM ni aucune vraie adresse. Un robot qui a passé Anubis s'y cache : 380 pages en deux
minutes, en haut à gauche du nuage des visites.
"""
import gzip, random, subprocess, sys, tempfile
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOTS = HERE.parents[1] / 'src/Irstea/BdohConsultBundle/Resources/counter-bots/counter_bots.txt'
BROWSERS = ['Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36']
ROBOTS = ['Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)', 'Mozilla/5.0 (Windows NT 10.0) Chrome/118.0.0.0 Safari/537.36']
GOOGLE = 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'
OBSERVATORIES = {'YZERON': 5, 'DRAIX-BLEONE': 4, 'REAL-COLLOBRIER': 3, 'ORACLE': 2, 'OHM-CV': 2, 'OBSERVATOIRE-DES-SEDIMENTS-DU-RHONE': 2}
REFERERS = {'-': 9, 'https://www.google.com/': 6, 'https://in-situ.theia-land.fr/': 3, 'https://doi.org/': 2, 'https://www.inrae.fr/': 1}
SITE = 'https://bdoh.inrae.fr/'

random.seed(7)
now = datetime.now().astimezone()
front, app = [], []          # le journal de devant, et celui de BDOH


def pick(weights):
    return random.choices(list(weights), weights.values())[0]


def address():
    return '.'.join(str(random.randint(1, 254)) for _ in range(4))


def log(logs, when, ip, request, status, agent, referer='-'):
    if when <= now:
        for one in logs:
            one.append((when, f'{ip} - - [{when:%d/%b/%Y:%H:%M:%S %z}] "{request} HTTP/1.1" {status} 1234 "{referer}" "{agent}"'))


def visitor(start):
    ip, agent, both = address(), random.choice(BROWSERS), (front, app)
    visit = lambda after, request, status=200: log(both, start + timedelta(seconds=after), ip, request, status, agent, SITE)
    log((front,), start, ip, 'GET /', 200, agent, pick(REFERERS))       # la page de défi d'Anubis
    visit(3, 'GET /')
    visit(3, 'GET /assets/bdoh.js')
    if random.random() < .75:
        name = pick(OBSERVATORIES)
        visit(30, f'GET /{name}/')
        if random.random() < .65:
            after = 60
            for n in range(int(random.lognormvariate(1, .9)) + 1):
                after += random.randint(15, 160)
                visit(after, f'GET /{name}/STATION/H{n}', 200 if random.random() > .06 else 403)
                visit(after + 1, f'GET /{name}/chronique/{n}/measures')
            if random.random() < .3:
                visit(after + 60, f'POST /{name}/mesure/export', 302)
    if random.random() < .01:
        visit(500, 'POST /YZERON/admin/measure/import/2', 500)


for ago in range(14, -1, -1):
    day = (now - timedelta(ago)).replace(hour=0, minute=0, second=0)
    at_random = lambda: day + timedelta(seconds=random.randint(0, 86399))
    for _ in range(2600 if ago == 5 else random.randint(250, 900)):
        log((front,), at_random(), address(), f'GET /YZERON/station/S{random.randint(1, 60)}', 200, random.choice(ROBOTS))
    for _ in range(random.randint(4, 10) if day.weekday() > 4 else random.randint(22, 55)):
        visitor(day + timedelta(hours=min(23.5, max(0, random.gauss(13, 3.2)))))
    for _ in range(random.randint(20, 60)):
        log((front, app), at_random(), '66.249.66.1', 'GET /ORACLE/', 200, GOOGLE)
ip = address()
for n in range(380):
    log((front, app), now - timedelta(days=2, hours=3) + timedelta(seconds=n / 3), ip, f'GET /YZERON/STATION/H{n}', 200, BROWSERS[1])

with tempfile.TemporaryDirectory() as folder:
    for name, rows in (('access', front), ('app-access', app)):
        lines = [line + '\n' for _, line in sorted(rows)]
        half = len(lines) // 2                                         # un journal en cours et un journal compressé
        with gzip.open(f'{folder}/demo-{name}.log.2.gz', 'wt') as f:
            f.writelines(lines[:half])
        Path(f'{folder}/demo-{name}.log').write_text(''.join(lines[half:]))
    try:
        sys.exit(subprocess.call([sys.executable, HERE / 'activity.py', '--logs', f'{folder}/demo', '--bots', BOTS, *sys.argv[1:]]))
    except KeyboardInterrupt:
        pass
