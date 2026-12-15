#!/usr/bin/env python3
"""Compare deux BDOH : mêmes requêtes, sorties comparées.

    dev/compare/compare.py pages   [--old SIDE] [--new SIDE] [--base BASE] [--only TEXTE]
    dev/compare/compare.py exports [--old SIDE] [--new SIDE] [--base BASE] [--only TEXTE]
    dev/compare/compare.py state   [--base BASE] [--inject-sql FICHIER]
    dev/compare/compare.py queue   [--base BASE]
    dev/compare/compare.py imports [--base BASE] [--only TEXTE]
    dev/compare/compare.py accounts [--base BASE]
    dev/compare/compare.py admin   [--base BASE] [--only TEXTE]
    dev/compare/compare.py theia   [--base BASE] [--only TEXTE]
    dev/compare/compare.py selftest [--base BASE] [--only TEXTE]
    dev/compare/compare.py fingerprints EMPREINTE_A EMPREINTE_B

SIDE nomme une instance (voir SIDES). Les cas sont tirés de la base BASE du serveur de référence,
par des règles écrites ici : le dépôt ne contient ni données ni codes de chroniques. Le rapport et
les écarts vont dans ../bdoh_reference/compare/, hors du dépôt.

« state » mène les mêmes calculs (recalcul, conversion, taux de remplissage, puis la file de tâches)
avec l'ancien code sur le nouveau serveur et avec le nouveau, chacun sur sa copie de BASE, et compare
l'état des deux copies. « queue » est l'essai de la file de tâches (audit des risques, constat 3).

Les pages se comparent par ce qu'elles montrent (texte, liens, formulaires, attributs data-*), pas
par leur balisage ; les nombres décimaux, à un arrondi près (règle « Arrondis à la limite » de
dev/differences.md), compté à part pour être relu. Un écart admis (dev/compare/expected.py) se compte à
part aussi ; un autre fait échouer le mode, de même qu'un autre ordre hors des listes que ce registre nomme.
Le rapport dit ce qui a été comparé, et le code de sortie vaut 1 s'il reste un cas différent. « selftest » éprouve l'outil : des erreurs inventées sur une
copie de base, qu'il doit toutes voir. « fingerprints » compare, en comptes, deux empreintes écrites par
make fingerprint. Bibliothèque standard seulement.
"""

import argparse
import collections
import concurrent.futures
import contextlib
import datetime
import decimal
import difflib
import email.parser
import email.policy
import hashlib
import html
import html.parser
import http.cookiejar
import io
import itertools
import json
import os
import random
import re
import socketserver
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True
import expected  # noqa: E402  (dev/compare/expected.py)
import invented  # noqa: E402  (dev/compare/invented.py)

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent.parent / 'bdoh_reference' / 'compare'
PASSWORD = 'bdoh-test'  # mot de passe de tous les comptes des bases anonymisées


@dataclass
class Side:
    url: str
    console: list  # commande qui lance la console Symfony de l'instance
    login_link: bool = False  # connexion par un lien (nouveau BDOH), et non par mot de passe


SIDES = {
    # La console tourne dans le conteneur des pages : celui de la file de tâches se relance toutes
    # les heures (--max-runtime, comme en production), ce qui couperait une commande en cours.
    'reference': Side('http://172.30.25.10',
                      ['docker', 'exec', 'bdoh-reference-app', 'php', 'app/console']),
    # Le nouveau BDOH (service app de compose.yaml), sur son serveur de base (docker/db/).
    'new': Side('http://172.30.26.10', ['docker', 'exec', 'bdoh-app', 'php', 'bin/console'], login_link=True),
    # L'ancien code sur le nouveau serveur, celui du nouveau BDOH (service reference-app-17 de compose.yaml ;
    # son nom date de PostgreSQL 17, le serveur est en PostgreSQL 18 depuis novembre 2026).
    'reference-17': Side('http://172.30.26.17',
                         ['docker', 'exec', 'bdoh-reference-app-17', 'php', 'app/console']),
}


# --- Base : tirage des cas -----------------------------------------------------------------------

CASES_SERVER = 'bdoh-reference-db'  # serveur où tirer les cas (option --server)


def query(base, sql, server=None):
    """Lignes d'une requête sur une base du serveur des cas (ou d'un autre), en listes de champs."""
    done = subprocess.run(
        ['docker', 'exec', '-i', server or CASES_SERVER, 'psql', '-U', 'bdoh', '-d', base,
         '-v', 'ON_ERROR_STOP=1', '-At', '-F', '\t', '-c', sql], capture_output=True, text=True)
    if done.returncode:
        # La première ligne de l'erreur seulement : la suite (DETAIL) peut citer une ligne de la base.
        raise RuntimeError(f"psql sur {base} : {(done.stderr.splitlines() or ['sans message'])[0]}\n{sql[:300]}")
    return [line.split('\t') for line in done.stdout.splitlines()]


# Observatoire de chaque chronique, par sa station et le premier site de la station.
CHRONIQUES = """
    SELECT DISTINCT ON (c.id) c.id, c.code, c.dtype, c.estvisible, s.code AS station, o.slug
      FROM chronique c
      JOIN station s ON s.id = c.station_id
      JOIN stations_sites ss ON ss.station_id = s.id
      JOIN siteexperimental se ON se.id = ss.site_id
      JOIN observatoire o ON o.id = se.observatoire_id
     ORDER BY c.id, se.observatoire_id"""


# Un compte qui n'a de droits que sur des chroniques, dont une cachée qui a des mesures dans la fenêtre du
# visualiseur : ce qu'il lui montre dépend de ces seuls droits (ChroniqueRepository::createSecuredQueryBuilderForView)
CHRONIQUE_IN_VIEW = """NOT c.estvisible AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id
                                                     AND m.date >= '2024-03-01' AND m.date < '2024-04-01')"""
CHRONIQUE_USER = f"""(u.finacces IS NULL OR u.finacces > now()) AND u.roleadmin IS NULL
    AND NOT EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id AND (r.chronique_id IS NULL OR r.valeur <> 'utilisateur'))
    AND EXISTS (SELECT 1 FROM role r JOIN chronique c ON c.id = r.chronique_id WHERE r.utilisateur_id = u.id AND {CHRONIQUE_IN_VIEW})"""


def profiles(base):
    """Comptes de connexion par profil : le premier compte actif de chaque sorte."""
    active = "(u.finacces IS NULL OR u.finacces > now())"
    found = {'anonyme': None}
    for name, where in [
        ('administrateur', f"u.roleadmin = 'FCT' AND {active}"),
        ('gestionnaire', f"{active} AND EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id"
                         " AND r.valeur = 'gestionnaire' AND r.observatoire_id IS NOT NULL)"),
        ('utilisateur', f"{active} AND u.roleadmin IS NULL AND NOT EXISTS (SELECT 1 FROM role r"
                        " WHERE r.utilisateur_id = u.id AND r.valeur <> 'utilisateur')"
                        " AND EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id)"),
        ('utilisateur-chronique', CHRONIQUE_USER),
    ]:
        rows = query(base, f"SELECT u.email FROM utilisateur u WHERE {where} ORDER BY u.id LIMIT 1")
        if rows:
            found[name] = rows[0][0]
    return found


def page_cases(base):
    """Les pages publiques et le visualiseur, pour chaque observatoire, quelques stations et chroniques."""
    observatoires = [r[0] for r in query(base, "SELECT slug FROM observatoire ORDER BY id")]
    paths = ['/', '/user_manual', '/select_lang/en', '/select_lang/fr', '/translations/messages.js']
    for slug in observatoires:
        paths += [f'/{slug}/{p}' for p in ['', 'home', 'nos-donnees', 'viewer', 'contact',
                                            'terms_of_use', 'conditions', 'login', 'jobs/']]
        paths.append(f'/{slug}/_STATION_CODE_/_CHRONIQUE_CODE_')
    # Des adresses qui ne mènent à rien : l'ancien répond 404
    first = observatoires[0]
    paths += ['/INCONNU/', f'/{first}/station/INCONNUE', f'/{first}/INCONNUE/INCONNUE',
              f'/{first}/dataset/00000000-0000-0000-0000-000000000000', f'/{first}/dataset/pas-un-uuid']
    stations = query(base, """
        SELECT o.slug, s.code FROM (
            SELECT s.id, s.code, se.observatoire_id,
                   row_number() OVER (PARTITION BY se.observatoire_id ORDER BY s.id) AS n
              FROM station s JOIN stations_sites ss ON ss.station_id = s.id
              JOIN siteexperimental se ON se.id = ss.site_id) s
          JOIN observatoire o ON o.id = s.observatoire_id
         WHERE s.n <= 2 ORDER BY o.id, s.id""")
    paths += [f'/{slug}/station/{code}' for slug, code in stations]
    # Une chronique inconnue sous une station connue : 404, comme sous une station inconnue (dev/differences.md)
    paths += [f'/{slug}/{code}/INCONNUE' for slug, code in stations[:1]]
    # Par observatoire, de chaque sorte, la première chronique visible et la première non visible.
    chroniques = query(base, f"""
        SELECT slug, station, code, id FROM (
            SELECT *, row_number() OVER (PARTITION BY slug, dtype, estvisible ORDER BY id) AS n
              FROM ({CHRONIQUES}) c) c
         WHERE n = 1 ORDER BY slug, id""")
    for slug, station, code, cid in chroniques:
        paths.append(f'/{slug}/{station}/{code}')
        # Trois jours : moins de valeurs que le seuil d'allègement (GRAPH_MAX_POINTS, 2 114 au plus sur bdoh_small),
        # pour comparer les valeurs exactes à celles de l'ancien ; l'allègement a son propre cas (thinned_checks)
        paths.append(f'/{slug}/chronique/{cid}/measures?beginDate=2024-03-01T00:00:00Z'
                     '&endDate=2024-03-04T00:00:00Z')
    # Le visualiseur d'une chronique visible de chaque échantillonnage et de chaque direction : une moyenne sans
    # direction se dessine « en avance », un cumul a ses propres séries (ChroniqueContinueRepository::getOneChronicleViewerData)
    for slug, station, code, cid in query(base, f"""
            SELECT DISTINCT ON (e.code, coalesce(ch.directionmesure, '')) c.slug, c.station, c.code, c.id
              FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id JOIN echantillonnage e ON e.id = ch.echantillonnage_id
             WHERE c.dtype = 'continue' AND c.estvisible
               AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id AND m.date >= '2024-03-01' AND m.date < '2024-04-01')
             ORDER BY e.code, coalesce(ch.directionmesure, ''), c.id"""):
        paths += [f'/{slug}/{station}/{code}', f'/{slug}/chronique/{cid}/measures?beginDate=2024-03-01T00:00:00Z'
                                               '&endDate=2024-03-04T00:00:00Z']
    # Les configurations incomplètes relevées par l'inspection des bases, qui doivent s'afficher : la
    # première chronique calculée sans première transformation, et la page des transformations qui
    # la décrit ; la première chronique convertie sans conversion
    for slug, station, code, cid, dtype in query(base, f"""
            SELECT DISTINCT ON (c.dtype) c.slug, c.station, c.code, c.id, c.dtype FROM ({CHRONIQUES}) c
              JOIN chronique ch ON ch.id = c.id
             WHERE (c.dtype = 'calculee' AND ch.premiereentree_id IS NULL)
                OR (c.dtype = 'convertie' AND ch.conversion_id IS NULL)
             ORDER BY c.dtype, c.id"""):
        paths.append(f'/{slug}/{station}/{code}')
        if dtype == 'calculee':
            paths.append(f'/{slug}/admin/get-chronique-calculee?id={cid}')
    datasets = query(base, """
        SELECT DISTINCT ON (d.id) o.slug, d.uuid FROM dataset d
          JOIN observatoire o ON o.id = d.observatoire_id ORDER BY d.id""")
    paths += [f'/{slug}/dataset/{uuid}' for slug, uuid in datasets]
    # Le compte qui n'a de droits que sur des chroniques : sa première chronique cachée, et le visualiseur de son
    # observatoire, qui la montre à lui seul
    for slug, station, code, cid in query(base, f"""
            SELECT c.slug, c.station, c.code, c.id FROM ({CHRONIQUES}) c
              JOIN role r ON r.chronique_id = c.id AND r.valeur = 'utilisateur'
             WHERE {CHRONIQUE_IN_VIEW} AND r.utilisateur_id = (SELECT min(u.id) FROM utilisateur u WHERE {CHRONIQUE_USER})
             ORDER BY c.id LIMIT 1"""):
        paths += [f'/{slug}/{station}/{code}', f'/{slug}/viewer/load?start=2024-03-01T00:00:00Z&end=2024-04-01T00:00:00Z',
                  f'/{slug}/chronique/{cid}/measures?beginDate=2024-03-01T00:00:00Z&endDate=2024-03-04T00:00:00Z']
    for slug in observatoires[:3]:
        paths.append(f'/{slug}/viewer/load?start=2024-03-01T00:00:00Z&end=2024-04-01T00:00:00Z')
        # Les pages des imports et des transformations (module 4)
        paths += [f'/{slug}/admin/{p}' for p in ['mesure/import', 'controle/import', 'shape/import',
                                                  'transformation']]
        # Les pages de comptes (module 5) ; les droits du premier compte qui a un rôle sur l'observatoire
        paths += [f'/{slug}/{p}' for p in ['user/new', 'user/edit', 'user/all', 'resetting/request',
                                           'resetting/check-email', 'besoin/new']]
        someone = query(base, f"""
            SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
              JOIN observatoire o ON o.id = r.observatoire_id WHERE o.slug = '{slug}' ORDER BY u.id LIMIT 1""")
        paths += [f'/{slug}/user/right/{row[0]}' for row in someone]
    # Les tâches, sous l'observatoire de leur première entité liée ; les bases anonymisées n'en ont
    # pas, celles de « state » si.
    jobs = query(base, """
        SELECT DISTINCT ON (j.id) j.id, o.slug FROM jms_jobs j
          JOIN jms_job_related_entities r ON r.job_id = j.id
          JOIN observatoire o ON r.related_class LIKE '%Observatoire' AND r.related_id::json->>'id' = o.id::text
         ORDER BY j.id""")
    paths += [f'/{slug}/jobs/{job}' for job, slug in jobs]
    return list(dict.fromkeys(paths))  # une adresse tirée deux fois ne se compare qu'une fois


# Pas de temps des exports (table pasechantillonnage) : les plus demandés d'après l'historique de la production
# (C3, 6 novembre). Instantané : un nombre de minutes ; moyenne et cumul : l'identifiant du pas.
INSTANT_STEPS = ['60', '5', '15', '1440']
MEAN_STEPS = ['5', '7', '8', '9', '10', '6']  # 1 heure, 1 jour, 1 mois, 1 an, 1 événement, 6 heures
CUMUL_STEPS = ['5', '7', '8', '9', '10', '1', '3', '4']  # et 5, 15 et 30 minutes
# Les pas fins se jouent sur le premier mois de la période : sur un an, ou cinq avant 1900, un export à 5 minutes
# compte jusqu'à 500 000 intervalles, pour les mêmes branches du code (passe du 6 novembre : 72 minutes)
FINE_STEPS = {('instantaneous', '5'), ('instantaneous', '15'), ('cumulative', '1'), ('cumulative', '3'), ('cumulative', '4')}
# Les fuseaux des demandes réelles, le plus employé d'abord ; -05:00 n'est pas employé, mais reste un cas
ZONES = ["'+00:00'", "'+01:00'", "'+02:00'", "'-03:00'", "'-04:00'", "'+06:00'", "'+10:00'"]
# Les sortes de chroniques que tire export_cases ; « moyenne » vaut pour chacune de ses directions. Une base qui
# n'en a pas (OTHU n'a que des continues) le dit dans le rapport, au lieu de jouer un cas sans chronique.
EXPORT_KINDS = ['continue', 'calculee', 'convertie', 'discontinue', 'avant 1900', 'lacunes à -9999', 'moyenne',
                'une seule mesure']


def export_cases(base, draws=0, seed=1):
    """Exports en ligne de commande : chaque sorte de chronique, chaque format, chaque pas de temps employé ;
    puis, si draws, autant d'exports tirés au hasard (graine seed) parmi les chroniques visibles.
    Rend les cas, et les sortes de EXPORT_KINDS que la base n'a pas."""
    picked = query(base, f"""
        SELECT id, dtype FROM (
            SELECT c.id, c.dtype, row_number() OVER (PARTITION BY c.dtype ORDER BY c.id) AS n
              FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
             WHERE ch.nbmesures > 0) c
         WHERE n <= 2
        UNION SELECT DISTINCT chronique_id, 'avant 1900' FROM mesure WHERE date < '1900-01-01'
        UNION (SELECT m.chronique_id, 'lacunes à -9999' FROM mesure m
                 JOIN qualite q ON q.id = m.qualite_id
                WHERE q.ordre = 100 AND m.valeur = -9999 LIMIT 1)
        -- Échantillonnées en moyenne, en avance ou non (bdoh_integrate_mean_interval) ; une seule mesure en 2024
        UNION (SELECT min(c.id), 'moyenne, ' || coalesce(c.directionmesure, 'sans direction') FROM chronique c
                 JOIN echantillonnage e ON e.id = c.echantillonnage_id
                WHERE c.dtype = 'continue' AND c.estvisible AND e.code = 'mean'
                  AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id AND m.date >= '2024-01-01' AND m.date < '2025-01-01')
                GROUP BY c.directionmesure)
        -- Un agrégat sans GROUP BY rend une ligne même sans chronique : HAVING l'écarte
        UNION (SELECT min(c.id), 'une seule mesure' FROM chronique c
                WHERE c.dtype = 'continue' AND c.estvisible
                  AND (SELECT count(*) FROM mesure m WHERE m.chronique_id = c.id AND m.date >= '2024-01-01' AND m.date < '2025-01-01') = 1
               HAVING count(*) > 0)
        ORDER BY 1""")
    missing = [k for k in EXPORT_KINDS if not any(kind == k or kind.startswith(k + ', ') for _, kind in picked)]
    cases = []
    for cid, kind in picked:
        if kind == 'avant 1900':
            period = ['1816-01-01T00:00:00+00:00', '1821-01-01T00:00:00+00:00']
        else:
            period = ['2024-01-01T00:00:00+00:00', '2025-01-01T00:00:00+00:00']
        # Le format Vigilance n'était proposé nulle part dans l'ancien et n'avait pas de classe : il échouait,
        # et le nouveau ne l'accepte plus (dev/differences.md).
        formats = ['bdoh'] if kind == 'discontinue' else ['bdoh', 'qtvar']
        for fmt in formats:
            # Le fuseau entre apostrophes, comme JobManager le passe à la commande.
            for tz in ["'+01:00'", "'+00:00'", "'-05:00'"]:
                options = ['--format', fmt, '--timezone', tz]
                cases.append(['bdoh:export:identical', *period, cid, *options])
                # Une chronique discontinue ne s'exporte qu'à l'identique (Modal/export.html.twig) ;
                # les autres sortes échouent des deux côtés. Tous les pas à l'heure de Paris ; en UTC, le fuseau
                # le plus demandé, les pas les plus demandés.
                if fmt != 'bdoh' or tz not in ("'+01:00'", "'+00:00'") or kind == 'discontinue':
                    continue
                everything = tz == "'+01:00'"
                month = [period[0], period[0][:5] + '02' + period[0][7:]]
                for kind, steps in [('instantaneous', INSTANT_STEPS if everything else INSTANT_STEPS[:1]),
                                    ('mean', MEAN_STEPS if everything else ['5', '7', '10']),
                                    ('cumulative', CUMUL_STEPS if everything else ['5', '7', '10'])]:
                    for step in steps:
                        window = month if (kind, step) in FINE_STEPS else period
                        cases.append([f'bdoh:export:{kind}', step, *window, cid, *options])
    cases += several_export_cases(base, missing)
    if draws:
        cases += drawn_export_cases(base, draws, seed)
    return list(dict.fromkeys(map(tuple, cases))), missing  # un cas tiré deux fois ne se compare qu'une fois


# Plusieurs chroniques d'un même observatoire dans un seul export, comme en demande la page des favoris
# (dev/plans/2026-11-12_favorites.md) : la fenêtre n'y propose que les rééchantillonnages que toutes permettent, et,
# avec une discontinue, que l'identique au format BDOH. L'interface de l'ancien ne le demandait plus, sa commande si.
SEVERAL_KINDS = {'deux continues': [('identical', None, 'bdoh'), ('identical', None, 'qtvar'),
                                    ('instantaneous', '60', 'bdoh'), ('mean', '7', 'bdoh'), ('cumulative', '7', 'bdoh')],
                 'une continue et une discontinue': [('identical', None, 'bdoh')]}


def several_export_cases(base, missing):
    """Les exports de deux chroniques visibles d'un même observatoire, qui ont des mesures en 2024 : deux continues,
    d'échantillonnages différents si la base en a, et une continue avec une discontinue. Ajoute à missing les sortes
    que la base n'a pas."""
    pairs = query(base, f"""
        WITH c AS (
            SELECT c.id, c.dtype, c.slug, coalesce(ch.echantillonnage_id, 0) AS ech
              FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
             WHERE c.estvisible AND c.dtype IN ('continue', 'discontinue')
               AND (EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id AND m.date >= '2024-01-01' AND m.date < '2025-01-01')
                    OR EXISTS (SELECT 1 FROM plage p WHERE p.chronique_id = c.id AND p.fin >= '2024-01-01' AND p.debut < '2025-01-01')))
        (SELECT a.id, b.id, 'deux continues' FROM c a JOIN c b ON b.slug = a.slug AND b.id > a.id
          WHERE a.dtype = 'continue' AND b.dtype = 'continue' ORDER BY a.ech = b.ech, a.id, b.id LIMIT 1)
        UNION ALL
        (SELECT a.id, b.id, 'une continue et une discontinue' FROM c a JOIN c b ON b.slug = a.slug
          WHERE a.dtype = 'continue' AND b.dtype = 'discontinue' ORDER BY a.id, b.id LIMIT 1)""")
    found = {kind: ids for *ids, kind in pairs}
    missing += [f'export de {kind}' for kind in SEVERAL_KINDS if kind not in found]
    period = ['2024-01-01T00:00:00+00:00', '2025-01-01T00:00:00+00:00']
    cases = []
    for kind, ids in found.items():
        for export, step, fmt in SEVERAL_KINDS[kind]:
            cases.append([f'bdoh:export:{export}', *([step] if step else []), *period, *ids,
                          '--format', fmt, '--timezone', "'+01:00'"])
    return cases


def drawn_export_cases(base, draws, seed):
    """Des exports tirés au hasard parmi les chroniques visibles qui ont des mesures en 2024 : sorte, pas, fuseau,
    format et fenêtre d'un à trois mois. Ce qu'on tire au hasard permet la règle de trois : aucun écart sur
    300 tirages dit moins de 1 % d'écarts, au seuil de 95 % (dev/audits/2026-11-03_validation-plan.md, 6.7)."""
    chroniques = query(base, f"""
        SELECT c.id, c.dtype FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
         WHERE c.estvisible AND c.dtype IN ('continue', 'calculee', 'convertie', 'discontinue')
           AND (EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id AND m.date >= '2024-01-01' AND m.date < '2025-01-01')
                OR EXISTS (SELECT 1 FROM plage p WHERE p.chronique_id = c.id AND p.fin >= '2024-01-01' AND p.debut < '2025-01-01'))
         ORDER BY c.id""")
    draw = random.Random(seed)
    cases = []
    for _ in range(draws):
        cid, dtype = draw.choice(chroniques)
        month, length = draw.randint(1, 12), draw.randint(1, 3)
        end_year, end_month = divmod(month - 1 + length, 12)
        period = [f'2024-{month:02d}-01T00:00:00+00:00', f'{2024 + end_year}-{end_month + 1:02d}-01T00:00:00+00:00']
        options = ['--timezone', draw.choice(ZONES)]
        kind = 'identical' if dtype == 'discontinue' else draw.choice(['identical', 'instantaneous', 'mean', 'cumulative'])
        if kind == 'identical':
            cases.append(['bdoh:export:identical', *period, cid, '--format',
                          'bdoh' if dtype == 'discontinue' else draw.choice(['bdoh', 'qtvar']), *options])
        else:
            step = draw.choice({'instantaneous': INSTANT_STEPS, 'mean': MEAN_STEPS, 'cumulative': CUMUL_STEPS}[kind])
            cases.append([f'bdoh:export:{kind}', step, *period, cid, '--format', 'bdoh', *options])
    return cases


# --- Pages : récupération et extraction ----------------------------------------------------------

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    """Un navigateur sans JavaScript, connecté ou non, qui ne suit pas les redirections."""

    linked = {}  # échéance du dernier lien de connexion servi, par compte

    def __init__(self, side, email, slug, password=PASSWORD):
        self.side = side
        self.jar = jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect)
        if email and side.login_link:
            # Un lien créé par la console, comme celui du courriel. Deux liens d'un même compte de même échéance,
            # à la seconde, sont le même lien, qui ne sert qu'une fois : on en redemande un tant que c'est le cas.
            # L'échéance se lit dans le lien : la console la calcule un peu après qu'on l'a lancée.
            while True:
                r = subprocess.run([*side.console, 'security:users:login-link', email, slug, '--env=prod'],
                                   capture_output=True, text=True)
                expires = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(r.stdout.strip())).query).get('expires')
                if r.returncode or expires != Client.linked.get(email):
                    break
                time.sleep(0.5)
            Client.linked[email] = expires
            status, headers = self.follow_login_link(r.stdout.strip()) if r.returncode == 0 else (None, {})
        elif email:
            self.get(f'/{slug}/login')
            status, headers, _ = self.get(f'/{slug}/login_check', urllib.parse.urlencode(
                {'_username': email, '_password': password}).encode())
        if email and (status != 302 or 'login' in headers.get('Location', '')):
            raise RuntimeError(f'connexion refusée pour {email} sur {side.url}')

    def follow_login_link(self, url):
        """Ouvre un lien de connexion, puis envoie le bouton de la page qu'il ouvre ; rend la réponse. Son échéance
        est notée pour son compte, qu'il vienne de la console ou d'un courriel : un lien de la console demandé dans la
        même seconde serait le même, déjà servi (vu le 2026-11-12 après le lien du courriel de bienvenue)."""
        parts = urllib.parse.urlsplit(html.unescape(url))
        params = urllib.parse.parse_qs(parts.query)
        if 'user' in params:
            Client.linked[params['user'][0]] = params.get('expires')
        path = f'{parts.path}?{parts.query}'
        form = FormFields(parts.path)
        form.feed(self.get(path)[2].decode('utf-8', 'replace'))
        status, headers, _ = self.get(parts.path, form.filled({}))
        return status, headers

    def get(self, path, data=None, headers=None):
        request = urllib.request.Request(self.side.url + path, data, headers or {})
        try:
            with self.opener.open(request, timeout=300) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()


class Extract(html.parser.HTMLParser):
    """Ce qu'une page montre, ligne à ligne : textes, liens, formulaires, attributs data-*."""

    BLOCKS = {'address', 'article', 'aside', 'blockquote', 'br', 'dd', 'div', 'dl', 'dt', 'fieldset',
              'footer', 'form', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'header', 'hr', 'label', 'legend',
              'li', 'nav', 'ol', 'option', 'p', 'pre', 'section', 'table', 'tbody', 'td', 'tfoot',
              'th', 'thead', 'title', 'tr', 'ul'}
    TOKEN = re.compile(r'(^|\[)_?(sonata_)?(csrf_)?token\]?$')
    # Le câblage du JavaScript de Sonata (Stimulus, arbre du menu d'AdminLTE 2.4, filtres des listes,
    # texte d'attente de select2, que l'option vide de la liste montre déjà), qui ne montre rien (dev/differences.md, « Administration sur Sonata 4 ») ; data-toggle vaut
    # advanced-filter dans Sonata 3, d'autres valeurs aussi dans Sonata 4
    WIRING = re.compile(r'data-(controller|action|widget|filter|placeholder|[\w-]+-(target|value|outlet|class|param))$')

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.text, self.script, self.raw = [], [], None, None

    def add(self, *fields):
        self.lines.append(' '.join(f for f in fields if f))

    def flush(self):
        text = ' '.join(''.join(self.text).split())
        if text:
            self.add('T', text)
        self.text = []

    def handle_starttag(self, tag, attrs):
        a = {k: v or '' for k, v in attrs}
        if tag in self.BLOCKS:
            self.flush()
        if tag in ('script', 'style'):
            self.flush()
            self.raw = tag
            self.script = []
            if a.get('src'):
                self.add('S', a['src'])
        elif tag == 'a' and 'href' in a:
            self.add('A', a['href'])
        elif tag == 'form':
            self.add('F', a.get('method', 'get').lower(), a.get('action', ''))
        elif tag in ('input', 'button', 'select', 'textarea'):
            value = a.get('value', '')
            if self.TOKEN.search(a.get('name', '')) or a.get('type') == 'password':
                value = '<jeton>' if value else ''
            self.add('I', tag, a.get('type', ''), a.get('name', ''), value,
                     'checked' if 'checked' in a else '', 'disabled' if 'disabled' in a else '')
        elif tag == 'option':
            self.add('O', a.get('value', ''), 'selected' if 'selected' in a else '')
        elif tag == 'img':
            self.add('G', a.get('src', ''), a.get('alt', ''))
        elif tag == 'link':
            self.add('L', a.get('rel', ''), a.get('href', ''))
        # Un jeton CSRF porté par un attribut (l'étoile des favoris) change d'une session à l'autre : sa présence compte
        data = [f'{k}=' + ('<jeton>' if k.endswith('-token') and v else v) for k, v in sorted(a.items())
                if k.startswith('data-') and not self.WIRING.match(k) and (k, v) != ('data-toggle', 'advanced-filter')]
        if data:
            self.add('D', tag, *data)

    def handle_endtag(self, tag):
        if tag == self.raw:
            code = ' '.join(''.join(self.script).split())
            if code and tag == 'script':
                self.add('J', code)
            self.raw = self.script = None
        elif tag in self.BLOCKS:
            self.flush()

    def handle_data(self, data):
        (self.script if self.raw else self.text).append(data)


QUERY = re.compile(r'(\S+?\?)([^\s#]*)')

NORMALIZE = [
    (re.compile(r'(/assets/[\w/.-]+?)\.[0-9a-f]{8,20}(\.\w+)'), r'\1\2'),  # empreintes des fichiers
    (re.compile(r'(/bundles/[\w/.-]+)\?v=\d+'), r'\1'),  # version des fichiers des bundles
    # La date des fichiers servis, que le nouveau met dans leur adresse (FileDateVersionStrategy) : toujours en dernier
    (re.compile(r'(/[\w/.%-]+(?:\?[^\s]*?)?)[?&]v=\d+(?=\s|$)'), r'\1'),
    # Les fichiers propres aux pages de l'administration : compilés dans assets/admin/ par l'ancien,
    # servis tels quels par le nouveau depuis le bundle (dev/decisions.md)
    (re.compile(r'^(S|L stylesheet) /bundles/irsteabdohadmin/crud/'), r'\1 /assets/admin/crud/'),
    # Sonata 4 nomme le bouton de suppression, que Sonata 3 ne nommait pas : son nom n'est pas lu
    (re.compile(r'^I button submit btn_delete$'), 'I button submit'),
    # Les opérateurs des filtres sur une entité liée, mal nommés par Sonata 3 (dev/differences.md,
    # « Opérateurs des filtres sur une entité liée »)
    (re.compile(r'^T Est égal à$'), 'T est égal à'),
    (re.compile(r'^T Ne contient pas$'), "T n'est pas égal à"),
    # Le bouton qui retire l'entité choisie d'un champ ModelListType : un lien vide sous Sonata 3, un
    # bouton sous Sonata 4
    (re.compile(r'^A$'), 'I button button'),
    # La page du choix du type d'une chronique à créer : Sonata 3.23 n'en traduisait pas les libellés
    # (dev/differences.md, « Administration sur Sonata 4 »)
    (re.compile(r"^T Sélectionnez le type d'objet$"), 'T title_select_subclass'),
    (re.compile(r"^T Aucun type d'objet disponible$"), 'T no_subclass_available'),
    (re.compile(r'(?<![0-9A-Za-z])s[0-9a-f]{13}(?![0-9a-f])'), 's<uniqid>'),  # identifiants de formulaires de Sonata
    (re.compile(r'data:image/[\w+]+;base64,[\w+/=]+'), '<image>'),  # captcha
    (re.compile(r'(data-target=#[a-z]+-)\d+'), r'\1<n>'),  # fenêtres numérotées au hasard
    # Le jeton CSRF des pages des couleurs et de la conversion, nom et valeur tirés au hasard
    (re.compile(r'^I input hidden CSRFToken[0-9a-f]{16} [0-9a-f]{128}$'), 'I input hidden CSRFToken<jeton>'),
    # Les barèmes d'un calcul dans l'historique, repliés sous un identifiant tiré au hasard (mt_rand)
    (re.compile(r'(?<![\w])\d+_(first|second)Bareme_CollapseId'), r'<n>_\1_CollapseId'),
]


# Les fichiers communs de Sonata, que chaque page de l'administration charge : ceux de Sonata 3,
# compilés avec ceux de BDOH par l'ancien, ceux de Sonata 4 et ceux de BDOH à part dans le nouveau
# (dev/differences.md, « Administration sur Sonata 4 »).
SONATA_PAGE = re.compile(r'^S /(assets/admin/sonata\.js|bundles/sonataadmin/app\.js)$')
SONATA_ASSETS = re.compile(r'^((L stylesheet|S) /(assets/(admin/sonata|manifest|vendor)\.(css|js)$|'
                           r'bundles/(sonataadmin|sonataform|sonatacore|irsteabdohadmin/(sonata|lib))/)'
                           r'|J window\.SONATA_CONFIG = )')


# Les scripts des champs de Sonata (complétion automatique, fenêtres d'ajout et de choix d'une entité
# liée), propres à chaque version de Sonata
SONATA_AUTOCOMPLETE = re.compile(r'^J (jQuery\(function \(\$\) \{ (// Select2 v3 does not used same input as v4|'
                                 r'var autocompleteInput = )|var field_dialog_)')


def canonical_query(query, per_page_option=False):
    """Les paramètres d'une adresse sous une forme canonique : triés (Sonata 4 ne les écrit pas dans
    l'ordre de Sonata 3), sans le mode de liste par défaut que Sonata 4 ajoute aux liens de tri, ni
    son mode de choix dans les listes d'entités liées ; dans le choix du nombre de lignes par page,
    sans le tri, que Sonata 3 y omettait quand il était celui par défaut."""
    pairs = urllib.parse.parse_qsl(query, keep_blank_values=True)
    # Le lien vers la liste d'une entité liée (champ ModelListType) : Sonata 4 y ajoute le mode de choix
    choosing = any(k == 'pcode' for k, _ in pairs)
    pairs = [(k, v) for k, v in pairs if (k, v) != ('_list_mode', 'list')
             and not (per_page_option and k == 'filter[_sort_by]') and not (choosing and (k, v) == ('select', '1'))]
    return urllib.parse.urlencode(sorted(pairs))


# Les mentions légales de l'ancien, en petit sous chaque page, passées sur leur page, /legal, que
# « nouveau seul : mentions légales » lit (dev/differences.md, « En-tête, fil d'Ariane et pied de page »)
LEGAL_NOTICE = re.compile(r"<p style='text-align: center;'>\s*(?:Institut national|INRAE).*?</p>", re.S)
# Les boutons et la fenêtre d'export suivent le droit de télécharger, que le nouveau ouvre à qui n'a pas de compte
# (dev/decisions.md, « Ouverture des données »). Là où l'ancien ne les montrait pas, ils sortent de la comparaison
# (strip_export) ; là où il les montre, le formulaire se compare, sauf les conditions d'utilisation, qui deviennent
# la licence pour une chronique visible, et le texte d'aide. open_data_checks vérifie ce que ces masques retirent.
EXPORT_WIDGETS = re.compile(r'(?:<!-- The modal for Terms Of Uses -->.*?)?<!-- Link which triggers the modal for export -->.*?'
                            r'<!-- END_The modal for export -->|<button class="graph-export-button.*?</button>', re.S)
EXPORT_TERMS = re.compile(r'<!-- Link which triggers the modal for Terms of Uses -->.*?<!-- Submit and close buttons -->', re.S)
EXPORT_HELP = re.compile(r'<div class="export-help-content">.*?</div>', re.S)
# Les étiquettes des chroniques de la fenêtre d'export (2026-12-03) répètent sa liste, cachée mais comparée
EXPORT_CHIPS = re.compile(r'<div class="export-chips">.*?</div>', re.S)
EXPORT_ARCHIVE = re.compile(r'--write-to\s+\S+\.zip\s*')  # le chemin de l'archive, dans les pages de suivi des tâches
EXPORT_MARK = b'<!-- Link which triggers the modal for export -->'
# L'onglet des gestionnaires de l'accueil d'un observatoire (Lou, 2026-11-16), que l'ancien montrait sur sa page de
# contact : il sort de la comparaison des pages, et « nouveau seul : gestionnaires » le compare à cette page
MANAGERS_TAB = re.compile(r'<!-- Managers tab -->.*?<!-- END_Managers tab -->', re.S)
# Les blocs de citation d'un observatoire et d'un jeu de données (Lou, 2026-11-16), que seul le nouveau a : ils sortent
# de la comparaison des pages, et « nouveau seul : citations » les lit
CITATION_BLOCK = re.compile(r'<!-- Citation block -->.*?<!-- END_Citation block -->', re.S)
# Les consultations et les téléchargements d'une chronique, sur sa page (Lou, 2026-11-16) : leurs chiffres changent à
# chaque visite ; ils sortent de la comparaison des pages, et « nouveau seul : statistiques » les lit
USAGE_BLOCK = re.compile(r'<!-- Usage -->.*?<!-- END_Usage -->', re.S)


def page_lines(site, status, headers, body, strip_export=False, strip_managers=True):
    """Ce que montre une réponse, en lignes ; l'adresse de l'instance devient <site>. L'onglet des gestionnaires sort,
    sauf pour `merge`, qui compare le nouveau à lui-même (MANAGERS_TAB)."""
    lines = [f'statut {status}']
    if 300 <= status < 400:
        lines.append(f"redirection {headers.get('Location', '')}")
    kind = headers.get('Content-Type', '').split(';')[0]
    lines.append(f'type {kind}')
    if kind == 'text/html':
        parser = Extract()
        text = LEGAL_NOTICE.sub('', body.decode('utf-8', 'replace'))
        text = MANAGERS_TAB.sub('', text) if strip_managers else text
        text = CITATION_BLOCK.sub('', text)
        text = USAGE_BLOCK.sub('', text)
        text = EXPORT_WIDGETS.sub('', text) if strip_export else text
        parser.feed(EXPORT_ARCHIVE.sub('', EXPORT_CHIPS.sub('', EXPORT_HELP.sub('', EXPORT_TERMS.sub('', text)))))
        parser.flush()
        # Un script et une feuille que l'administration de l'ancien chargeait pour rien (dev/differences.md)
        lines += [line for line in parser.lines if not re.match(r'(S|L stylesheet) /assets/(locales/|admin/measure-import\.css)', line)]
    elif kind == 'application/json':
        try:
            lines += json.dumps(json.loads(body), indent=1, sort_keys=True, ensure_ascii=False).splitlines()
        except ValueError:
            lines += ['JSON illisible :', *body.decode('utf-8', 'replace').splitlines()]
    elif 'javascript' in kind:
        # Les traductions pour le JavaScript (/translations/…) : l'ordre des clés suit l'ordre de
        # chargement des catalogues, qui a changé ; triées, seules leurs valeurs comptent.
        lines += sorted(body.decode('utf-8', 'replace').splitlines())
    else:
        lines += body.decode('utf-8', 'replace').splitlines()
    for pattern, repl in NORMALIZE:
        lines = [pattern.sub(repl, line) for line in lines]
    if any(SONATA_PAGE.match(line) for line in lines):
        lines = [line for line in lines if not SONATA_ASSETS.match(line) and not SONATA_AUTOCOMPLETE.match(line)]
        # Le champ à complétion automatique : Sonata 3 y ajoutait un champ de texte sans nom, pour select2 3
        lines = [line for k, line in enumerate(lines)
                 if not (line == 'I input text' and lines[k + 1:k + 3] == ['I select', 'D select data-sonata-select2=false'])]
        # Les fenêtres cachées des champs d'entités liées, que Sonata 3 écrivait même sans bouton pour les
        # ouvrir : leur bouton de fermeture ne compte pas
        closing = ['I button button', 'D button data-dismiss=modal', 'T ×']
        lines = [line for k, line in enumerate(lines)
                 if not any(lines[k - i:k - i + 3] == closing for i in range(3) if k - i >= 0)]
    # Symfony 7 ne code pas les paramètres d'adresse comme Symfony 2 (%20 ou +, %2C ou virgule…) :
    # même adresse, comparée sous une forme canonique (dev/differences.md).
    lines = [QUERY.sub(lambda m: m.group(1) + canonical_query(
                 m.group(2), line.startswith('O ') and 'filter%5B_per_page%5D' in line), line)
             if line[:2] in ('A ', 'F ', 'D ', 'S ', 'L ', 'G ', 'O ') else line
             for line in lines]
    return [line.replace(site, '<site>') for line in lines]


# --- Comparaison ---------------------------------------------------------------------------------

def recent_days():
    """Le jour où l'on est et la veille. Les dates du moment s'écrivent en UTC ou à l'heure de Paris selon
    le côté (dev/differences.md, « Deux fuseaux horaires »), et une passe peut franchir minuit. Aucune date
    d'une base anonymisée n'est aussi récente."""
    today = datetime.date.today()
    return [today, today - datetime.timedelta(days=1)]


def moment_mask():
    """Les dates du moment, en ISO (arguments d'une tâche) et en français (descriptions de l'historique)."""
    return re.compile('|'.join([*(f'{d}T[\\d:]+' for d in recent_days()),
                                *(f'{d:%d/%m/%Y} [\\d:]+' for d in recent_days())]))


def export_line(line):
    """Une ligne d'un fichier d'export, sans ce qui dit quand il a été fait : la date de son entête, et le
    jour de la ligne DEB du format Qtvar (date('Ymd')). Un autre jour que les derniers reste un écart."""
    line = re.sub(r'^(Export du|Export of) .*? (au format|in format)', r'\1 <date> \2', line)
    if line.startswith('DEB;'):
        for day in recent_days():
            line = line.replace(f'{day:%Y%m%d}', '<jour>')
    return line


# Une date ou une heure, à laisser telle quelle ; sinon un nombre, pris entier, pas au milieu d'un mot
TOKEN = re.compile(r'(?P<moment>\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?)?'
                   r'|\d\d/\d\d/\d{4}(?: \d\d:\d\d(?::\d\d)?)?|\d\d:\d\d(?::\d\d(?:\.\d+)?)?)'
                   r'|(?<![\w.])(?P<number>-?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?)(?![\w])')


def close_numbers(x, y):
    """Deux nombres écrits qui peuvent être le même, arrondi autrement (règle « Arrondis à la limite » de
    dev/differences.md). Un entier ne s'arrondit pas : c'est un compteur, un identifiant, un code."""
    if x == y:
        return True
    if ',' in x and ',' in y:  # une virgule ne se tolère que face à un point : l'ancien écrivait 3,34
        return False
    a, b = decimal.Decimal(x.replace(',', '.')), decimal.Decimal(y.replace(',', '.'))
    if a == b:  # 3,34 et 3.34 ; -0.000 et 0.000 ; 1.50 et 1.5
        return True
    if ',' in x + y or not any(c in x + y for c in '.eE'):
        return False
    exponent_x, exponent_y = a.as_tuple().exponent, b.as_tuple().exponent
    if exponent_x == exponent_y:  # mêmes décimales : une unité du dernier chiffre
        return abs(a - b) <= decimal.Decimal(1).scaleb(exponent_x)
    # Autres décimales : le même nombre, écrit à 15 chiffres par PostgreSQL 11, à 17 par PostgreSQL 12 et plus
    return abs(a - b) <= max(abs(a), abs(b)) * decimal.Decimal('1e-14')


def same_but_rounding(a, b):
    """Deux lignes qui ne diffèrent que par des nombres arrondis autrement. Les dates, les heures et les
    entiers doivent être identiques."""
    if TOKEN.sub('#', a) != TOKEN.sub('#', b):
        return False
    for x, y in zip(TOKEN.finditer(a), TOKEN.finditer(b)):
        if x.group('moment') or y.group('moment'):
            if x.group(0) != y.group(0):
                return False
        elif not close_numbers(x.group('number'), y.group('number')):
            return False
    return True


def order_key(line):
    """Une ligne sous la forme qui juge l'ordre : le type de ligne (T, A…) reste en tête, les éléments d'une liste en
    « ## » se trient."""
    return line[:2] + '##'.join(sorted(line[2:].split('##'))) if '##' in line else line


def compare(old, new, exact=False):
    """Écarts entre deux suites de lignes : (lignes de diff, paires de lignes à un arrondi près,
    ordre seul).

    Deux suites de même longueur se comparent ligne à ligne ; le diff complet, coûteux sur une
    longue page, ne sert que s'il reste un écart. « Ordre seul » : les mêmes lignes, ou les mêmes
    éléments d'une liste, dans un autre ordre (listes que l'ancien ne triait pas). exact : sans
    tolérance d'arrondi, pour ce qu'on lit en base sous un même PostgreSQL."""
    same_but_rounding = (lambda a, b: False) if exact else globals()['same_but_rounding']
    rounding = []
    original, new = list(new), list(new)
    if len(old) == len(new):
        for k, (a, b) in enumerate(zip(old, new)):
            if a != b and same_but_rounding(a, b):
                new[k] = a
                rounding.append((a, b))
        if old == new:
            return [], rounding, False
    else:
        matcher = difflib.SequenceMatcher(None, old, new)
        for op, i1, i2, j1, j2 in matcher.get_opcodes():
            if op == 'replace' and i2 - i1 == j2 - j1:
                for k in range(i2 - i1):
                    if same_but_rounding(old[i1 + k], new[j1 + k]):
                        rounding.append((old[i1 + k], new[j1 + k]))
                        new[j1 + k] = old[i1 + k]
    sorted_old, sorted_new = sorted(map(order_key, old)), sorted(map(order_key, original))
    order_only = len(old) == len(new) and all(
        a == b or same_but_rounding(a, b) for a, b in zip(sorted_old, sorted_new))
    diff = list(difflib.unified_diff(old, new, 'ancien', 'nouveau', n=2, lineterm=''))
    return diff, rounding, order_only


def classify(old, new, exact=False):
    """Le verdict sur deux suites de lignes : (catégorie du rapport, lignes de diff, paires arrondies)."""
    diff, rounding, order_only = compare(old, new, exact)
    if diff:
        return ('même contenu, autre ordre' if order_only else 'différents'), diff, rounding
    return ('à un arrondi près' if rounding else 'identiques'), diff, rounding


def admitted(rules, old, new, exact=False):
    """Les règles du registre qui expliquent l'écart entre deux suites de lignes, si elles l'expliquent tout : celles
    qui y servent, sans celles dont seul le motif couvre le nom du cas (une règle de toute page connectée n'explique
    pas un courriel) ; une liste vide sinon."""
    used, left, missing = explained(rules, old, new, exact)
    return [] if left or missing else [rule for rule in rules if rule in used]  # dans l'ordre du registre, sans doublon


def explained(rules, old, new, exact=False):
    """Ce que les règles font d'un écart : (règles qui y servent, lignes de diff qu'aucune n'admet, lignes `must`
    absentes). Les réécritures de l'ancien (`rewrite`) passent d'abord, puis les masques, puis les lignes admises.
    Le rapport d'un cas différent écrit les deux dernières en tête : c'est ce qu'il reste à comprendre."""
    used = []
    for rule in sorted(rules, key=lambda rule: rule.late):  # les réécritures `late` après les autres, l'ordre gardé
        if rule.rewrite:
            rewritten = rule.rewrite(old)
            if rewritten != old:
                used.append(rule)
            old = rewritten
    masks = [(rule, re.compile(pattern), replacement) for rule in rules for pattern, replacement in rule.masks]

    def masked(lines):
        for rule, pattern, replacement in masks:
            done = [pattern.sub(replacement, line) for line in lines]
            if done != lines:
                used.append(rule)
            lines = done
        return lines

    def found(wanted, line):
        return wanted == line if isinstance(wanted, str) else wanted.fullmatch(line) is not None

    diff = compare(masked(old), masked(new), exact)[0]
    changed = [line for line in diff[2:] if line[0] in '+-']  # ni les deux lignes de tête, ni le contexte
    unexplained = changed
    if any(rule.order for rule in rules):
        # Une liste que l'ancien ne triait pas : une ligne déplacée, ou les mêmes éléments dans un autre ordre, ne
        # compte pas ; le reste de l'écart doit être admis par ailleurs
        removed = collections.Counter(order_key(line[1:]) for line in changed if line[0] == '-')
        added = collections.Counter(order_key(line[1:]) for line in changed if line[0] == '+')
        moved, unexplained = {'-': removed & added, '+': removed & added}, []
        for line in changed:
            if moved[line[0]][order_key(line[1:])]:
                moved[line[0]][order_key(line[1:])] -= 1
            else:
                unexplained.append(line)
        if len(unexplained) < len(changed):
            used += [rule for rule in rules if rule.order]
    # Chaque ligne restante, et les règles qui l'admettent : toutes servent, pour qu'une règle que couvre une plus large
    # (l'accueil du portail admet toute ligne retirée) ne passe pas pour inutile
    explaining = [[rule for rule in rules if any(found(wanted, line) for wanted in rule.lines)] for line in unexplained]
    left = [line for line, line_rules in zip(unexplained, explaining) if not line_rules]
    missing = [wanted for rule in rules for wanted in rule.must if not any(found(wanted, line) for line in changed)]
    used += [rule for line_rules in explaining for rule in line_rules] + [rule for rule in rules if rule.must]
    return used, left, missing


def changed_values(rounding):
    """Les paires arrondies où un nombre change vraiment de valeur. Les autres ne changent que son écriture :
    3,34 et 3.34 (l'ancien écrivait parfois une virgule), -0.000 et 0.000, 1.50 et 1.5."""
    value = lambda token: decimal.Decimal(token.replace(',', '.'))
    return [(a, b) for a, b in rounding if any(
        x.group('number') and value(x.group('number')) != value(y.group('number'))
        for x, y in zip(TOKEN.finditer(a), TOKEN.finditer(b)))]


def registered(rules, name, key, old, new, exact=False, rounding=()):
    """Ce que le registre fait d'un écart : (catégorie du rapport, règles qui l'expliquent). Un autre ordre
    n'est admis que pour une liste qu'il nomme. Un nombre qui change de valeur, même au dernier chiffre, n'est
    admis par aucune règle : c'est ainsi qu'une faute d'arrondi se voit, y compris dans un cas dont un autre
    écart est admis. Aucune passe n'en a depuis que les exports passent à 15 chiffres (dev/decisions.md)."""
    if changed_values(rounding):
        return 'différents', []
    # Une réécriture qui ne reconnaît rien (un courriel, l'état d'une table) ne compte pas parmi les règles du cas ; les
    # autres viennent d'abord, pour que le rapport nomme la plus précise
    rules = [rule for rule in rules if re.fullmatch(rule.case, name) and (not rule.rewrite or rule.rewrite(old) != old)]
    rules.sort(key=lambda rule: rule.rewrite is not None)
    if key in ('identiques', 'à un arrondi près') and any(rule.rewrite for rule in rules):
        # Une réécriture a reconnu dans l'ancien ce que le nouveau ne doit plus montrer : le même contenu que l'ancien est
        # alors un écart (le courriel aux gestionnaires encore envoyé, l'en-tête de l'ancien gardé)
        return 'différents', []
    if key == 'même contenu, autre ordre':
        lists = [rule for rule in rules if rule.order]
        return (key, lists) if lists else ('différents', [])
    if key == 'différents' and rules:
        explaining = admitted(rules, old, new, exact)
        if explaining:
            return 'écarts admis', explaining
    return key, []


def run_text(*command):
    """La sortie d'une commande, ou rien si elle échoue."""
    r = subprocess.run(command, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ''


def instance_base(side):
    """La base que lit réellement une instance, d'après sa propre console."""
    console = SIDES[side].console
    command = 'dbal:run-sql' if SIDES[side].login_link else 'doctrine:query:sql'
    found = re.search(r'\bbdoh\w*', run_text(*console, command, 'SELECT current_database() AS base', '--env=prod'))
    return found.group(0) if found else 'inconnue'


def check_instances(args):
    """Les deux instances comparées lisent-elles la base dont on a tiré les cas ? Pour les copies d'un
    mode (bdoh_state_old, bdoh_state_new), chacune la sienne."""
    for side in (args.old, args.new):
        base = instance_base(side)
        if base not in (args.base, args.base.replace('_old', '_new')):
            sys.exit(f"L'instance {side} lit la base {base}, pas {args.base} : dev/compare/use-base.sh {args.base}")


def provenance():
    """Ce qui a été comparé, pour que le rapport le prouve : la commande, le code, les versions."""
    root = str(HERE.parent.parent)
    changed = run_text('git', '-C', root, 'status', '--porcelain', '--', 'src', 'config', 'migrations', 'templates',
                       'dev/compare', 'dev/reference')
    servers = [f"{name} : {run_text('docker', 'exec', name, 'psql', '-U', 'postgres', '-Atc', 'SHOW server_version') or 'arrêté'}"
               for name in ('bdoh-reference-db', NEW_SERVER)]
    return [f"Commande : {' '.join(sys.argv[1:])}",
            f"Code : {run_text('git', '-C', root, 'rev-parse', '--short', 'HEAD')}"
            + (' et des fichiers modifiés' if changed else ''),
            f"PostgreSQL : {', '.join(servers)}",
            f"Fin : {datetime.datetime.now():%Y-%m-%d %H:%M:%S}"]


# Ce que rend un cas que la base ne permet pas de jouer (une base sans chronique cachée, sans chronique calculée…) :
# il ne fait pas échouer le mode, et le rapport le nomme, à part (« sans cas dans cette base »).
NO_CASE = 'aucun cas dans la base'


class Report:
    failed = False  # un cas différent dans ce lancement : le code de sortie le dit

    def __init__(self, kind, exact=False):
        self.dir = OUT / f"{datetime.datetime.now():%Y-%m-%d_%H%M%S}_{kind}"
        self.dir.mkdir(parents=True)
        self.counts = {'identiques': 0, 'à un arrondi près': 0, 'même contenu, autre ordre': 0, 'écarts admis': 0,
                       'différents': 0, 'sans cas dans cette base': 0}
        self.summary = []
        self.exact = exact
        self.rules = [rule for rule in expected.RULES if rule.mode == kind]
        self.used = []

    def add(self, name, old, new):
        if new == [NO_CASE] and old in (['conforme'], [NO_CASE]):
            self.counts['sans cas dans cette base'] += 1
            self.summary.append(f"{'sans cas dans cette base':<26} {name}")
            return
        # L'état d'une base se compare sans tolérance : deux copies sous un même PostgreSQL n'ont aucune
        # raison de différer d'un bit (dev/decisions.md, « Nombres lus en base, réécrits en texte »)
        exact = self.exact or name.startswith('état ') or name in STATE_QUERIES or name in ACCOUNT_QUERIES \
            or name == 'autres tables'
        key, diff, rounding = classify(old, new, exact)
        key, rules = registered(self.rules, name, key, old, new, exact, rounding)
        self.used += rules
        self.counts[key] += 1
        if diff or rounding:
            # Écrits pour un système de fichiers, deux noms de cas peuvent se confondre (« +01:00 » et
            # « -01:00 ») : leur empreinte les sépare, et reste la même d'une passe à l'autre.
            slug = re.sub(r'[^\w.-]+', '_', name).strip('_')[:140]
            unique = hashlib.sha1(name.encode()).hexdigest()[:8]
            shown = [f'~ {a}\n~ {b}' for a, b in rounding[:20]]
            # Un cas encore différent après la réécriture de l'ancien (rewrite) : ce qui reste, qu'on lirait mal dans le
            # diff brut, où l'en-tête déplacé occupe tout
            rewritten = old
            for rule in self.rules:
                if rule.rewrite and re.fullmatch(rule.case, name):
                    rewritten = rule.rewrite(rewritten)
            if key == 'différents' and rewritten != old:
                shown += ['', "Après la réécriture de l'ancien (expected.py, rewrite) :", *compare(rewritten, new, exact)[0][2:]]
            # En tête, ce qu'aucune règle du cas n'admet (`explained`) : c'est ce qu'il reste à comprendre, que le diff
            # brut mêle aux écarts admis
            head = []
            if key == 'différents':
                _, left, missing = explained([rule for rule in self.rules if re.fullmatch(rule.case, name)], old, new, exact)
                head = ["Lignes qu'aucune règle n'admet :", *left,
                        *(["Lignes qu'une règle attend et qui manquent (must) :",
                           *(w if isinstance(w, str) else w.pattern for w in missing)] if missing else []), '']
            (self.dir / f'{slug}.{unique}.diff').write_text('\n'.join([name, *head, *diff, *shown, '']))
            self.summary.append(f"{key:<26} {name}" + (f'  ({len(rounding)} arrondis)' if rounding else '')
                                + (f"  [{rules[0].why}]" if rules else ''))
        print('X' if key == 'différents' else '.', end='', flush=True)

    def close(self):
        # Les comptes d'abord, puis la provenance, puis les cas qui diffèrent. Une règle sans écart n'est pas une
        # erreur (--only, ou un écart qui a disparu), mais elle se relit : elle n'a peut-être plus lieu d'être.
        unused = [f'Règle sans écart : {rule.case}  [{rule.why}]' for rule in self.rules if rule not in self.used]
        text = '\n'.join([*(f'{n:>6} {k}' for k, n in self.counts.items()), '', *provenance(), '', *self.summary, *unused, ''])
        (self.dir / 'rapport.txt').write_text(text)
        Report.failed = Report.failed or self.counts['différents'] > 0
        print('\n' + text + f'Rapport : {self.dir}')


def run_pages(args):
    check_instances(args)
    old, new = SIDES[args.old], SIDES[args.new]
    slug = query(args.base, "SELECT slug FROM observatoire ORDER BY id LIMIT 1")[0][0]
    paths = [p for p in page_cases(args.base) if args.only in p]
    report = Report('pages')
    # Le compte sur le portail, avec le nom de chaque compte connecté (expected.portal_rules)
    report.rules += expected.portal_rules({profile: ' '.join(query(args.base, f"""SELECT prenom, nom FROM utilisateur
                                                                          WHERE email = '{email}'""")[0])
                                           for profile, email in profiles(args.base).items() if email})
    # Les descriptions mises en forme, rendues comme l'ancien et comme le nouveau (expected.description_rules)
    report.rules += expected.description_rules(described(args.base))
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for profile, email in profiles(args.base).items():
            if args.profile and profile != args.profile:
                continue
            # Les données des graphiques sont limitées par adresse IP (GraphDataLimiter), et toutes les pages viennent
            # d'une seule : le compteur repart de zéro pour chaque compte
            if new.login_link:
                subprocess.run([*new.console, 'cache:pool:clear', 'cache.rate_limiter', '--env=prod'], check=True, capture_output=True)
            clients = Client(old, email, slug), Client(new, email, slug)

            def fetch(path):
                # Le choix de la langue change la session : il passe par une session à lui, sans
                # quoi les pages demandées en même temps changeraient de langue d'un côté seulement.
                pair = (Client(old, None, slug), Client(new, None, slug)) if path.startswith('/select_lang/') else clients
                responses = [client.get(path) for client in pair]
                strip = EXPORT_MARK not in responses[0][2]
                lines = [page_lines(client.side.url, *response, strip_export=strip) for client, response in zip(pair, responses)]
                # Les conditions disent INRAE et non plus Irstea (dev/differences.md, « Ouverture des données ») :
                # leur statut et leur type seulement.
                return [page[:2] for page in lines] if path.endswith(('/conditions', '/terms_of_use')) else lines

            for path, lines in zip(paths, pool.map(fetch, paths)):
                report.add(f'{profile} {path}', *lines)
    if not args.only and not args.profile:
        map_checks(args.base, new, slug, report)
        cards_checks(args.base, new, report)
        terms_checks(new, slug, report)
        help_legal_checks(args.base, new, slug, report)
        reserved_checks(args.base, new, slug, report)
        meta_checks(args.base, new, slug, report)
        managers_checks(args.base, old, new, report)
        citations_checks(args.base, new, slug, report)
        overview_checks(args.base, new, report)
        thinned_checks(args.base, new, report)
    report.close()


def described(base):
    """Les descriptions des observatoires et des sites (français et anglais), chacune en lignes de page comme
    l'ancien la rendait (chaque retour à la ligne écrit en <br>) puis comme le nouveau (telle quelle), toutes deux
    sous `spaceless`, comme le gabarit (`i18nEntityLabel`, templates/macros.html.twig). Lues en hexadécimal : une
    description a des retours à la ligne et des tabulations, que `query` prendrait pour des séparateurs."""
    texts = [bytes.fromhex(row[0]).decode() for row in query(base, """
        SELECT encode(convert_to(t, 'UTF8'), 'hex') FROM (
            SELECT description AS t FROM observatoire UNION ALL SELECT descriptionen FROM observatoire
            UNION ALL SELECT description FROM siteexperimental UNION ALL SELECT descriptionen FROM siteexperimental) d
         WHERE t <> ''""")]

    def render(text):
        return page_lines('http://description.invalid', 200, {'Content-Type': 'text/html'},
                          re.sub(r'>\s+<', '><', text).strip().encode())[2:]
    return [(render(text.replace('\n', '<br>')), render(text)) for text in texts]


def map_checks(base, side, slug, report):
    """La carte des stations, que seul le nouveau a (dev/differences.md, « Carte des stations ») : sur la page de
    chaque observatoire et sur l'accueil du portail, toutes les stations qui ont une position, et le compte de
    celles qui n'en ont pas ; sur le portail, au moins neuf sur dix en France métropolitaine, à peu près (une
    latitude et une longitude échangées n'y tomberaient pas ; le reste, ce sont des erreurs de saisie)."""
    guest = Client(side, None, slug)
    of = """FROM station s JOIN stations_sites ss ON ss.station_id = s.id JOIN siteexperimental si ON si.id = ss.site_id
              JOIN observatoire o ON o.id = si.observatoire_id"""
    for obs, path in [(None, '/'), *((row[0], f'/{row[0]}/') for row in query(base, 'SELECT slug FROM observatoire ORDER BY id'))]:
        where = f"WHERE o.slug = '{obs}'" if obs else ''
        rows = query(base, f'SELECT DISTINCT o.slug, s.code, s.point IS NOT NULL {of} {where}')
        body = guest.get(path)[2].decode('utf-8', 'replace')
        found = re.search(r'data-stations="([^"]*)"', body)
        stations = json.loads(html.unescape(found.group(1))) if found else []
        shown = sorted(re.search(r'/([^/]+)/station/([^/]+)$', s['url']).groups() for s in stations)
        missing = re.search(r'absentes de la carte : (\d+)', body)
        wanted = sorted((o, code) for o, code, placed in rows if placed == 't')
        lines = [] if [list(s) for s in shown] == [list(w) for w in wanted] else [f'{len(shown)} stations sur la carte, {len(wanted)} attendues']
        if int(missing.group(1) if missing else 0) != len(rows) - len(wanted):
            lines.append(f"sans position : {missing.group(1) if missing else 0} annoncées, {len(rows) - len(wanted)} attendues")
        if obs is None:
            inside = sum(41 <= float(s['lat']) <= 51.5 and -5.5 <= float(s['lon']) <= 10 for s in stations)
            if inside < 0.9 * len(stations):
                lines.append(f'{inside} stations sur {len(stations)} en France métropolitaine')
        else:
            lines += map_sites_checks(base, obs, stations, body)
        report.add(f'nouveau seul : carte des stations, {path}', ['conforme'], lines or ['conforme'])


def cards_checks(base, side, report):
    """L'accueil du portail, que seul le nouveau a sous cette forme (2026-11-11, dev/differences.md, « Accueils autour
    de la carte ») : la présentation reste, et chaque observatoire a sa fiche, dans l'ordre du menu, avec le lien vers
    son accueil, son nom, le début de sa description en texte simple (240 caractères au plus, coupé à la fin d'un
    mot) et le nombre de ses stations placées. Le registre admet tout ce que le portail perd : ce contrôle dit ce
    qu'il doit garder et montrer."""
    body = Client(side, None, None).get('/')[2].decode('utf-8', 'replace')
    lines = []
    if 'La Base de Données pour les Observatoires en Hydrologie (BDOH) a pour vocation' not in body:
        lines.append('la présentation manque')
    rows = query(base, r"""SELECT o.slug, o.nom, regexp_replace(coalesce(o.description, ''), '[\t\r\n]+', ' ', 'g'),
                                 count(DISTINCT s.id) FILTER (WHERE s.point IS NOT NULL)
                            FROM observatoire o LEFT JOIN siteexperimental si ON si.observatoire_id = o.id
                            LEFT JOIN stations_sites ss ON ss.site_id = si.id LEFT JOIN station s ON s.id = ss.station_id
                           GROUP BY o.id ORDER BY o.id""")
    cards = re.findall(r'<a class="observatory-card" href="/([^/"]+)/home"\s+data-map-observatoire="([^"]*)">(.*?)</a>', body, re.S)
    if sorted(c[0] for c in cards) != sorted(r[0] for r in rows):
        lines.append(f'{len(cards)} fiches pour {len(rows)} observatoires')
    # Comme strip_tags, qui retire aussi les commentaires entiers, y compris ceux d'un texte collé depuis Word
    plain = lambda text: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]*>', '', re.sub(r'<!--.*?-->', '', text, flags=re.S)))).strip()
    for slug, name, inside in cards:
        row = next((r for r in rows if r[0] == slug), None)
        if row is None:
            continue
        shown_name = re.search(r'observatory-card-name">([^<]*)<', inside)
        text = re.search(r'observatory-card-text">(.*?)</span>', inside, re.S)
        count = re.search(r'observatory-card-count">([^<]*)<', inside)
        excerpt = plain(text.group(1)) if text else ''
        description = plain(row[2].replace('<br', ' <br').replace('</p>', ' </p>').replace('</li>', ' </li>'))
        problems = []
        if html.unescape(name) != row[1] or not shown_name or html.unescape(shown_name.group(1)).strip() != row[1]:
            problems.append('nom')
        if len(excerpt) > 241 or not description.startswith(excerpt.rstrip('…').rstrip(' ,;:.')):
            problems.append('texte')
        number = re.search(r'\d+', count.group(1)) if count else None
        wanted = int(row[3])
        if not count or (int(number.group()) if number else {'Une': 1, 'One': 1}.get(count.group(1).split()[0], 0)) != wanted:
            problems.append('nombre de stations')
        if problems:
            lines.append(f'{slug} : {", ".join(problems)}')
    report.add('nouveau seul : fiches des observatoires, /', ['conforme'], lines or ['conforme'])


def terms_checks(side, slug, report):
    """La page des conditions d'utilisation, commune à tout BDOH, sans observatoire dans son adresse (Lou, 2026-11-15),
    que seul le nouveau a : en français et en anglais, la Licence Ouverte et ses textes, les conditions générales des
    chroniques en accès restreint, le README des exports pour la mention, les photographies sous la licence (Lou,
    2026-11-16), les logos et les coordonnées hors d'elle ; et son lien au pied des pages, sur le portail comme sur un
    observatoire. L'ancienne adresse de chaque observatoire y renvoie (expected.py, règle des conditions)."""
    problems = []
    wanted = {'fr': ["Licence Ouverte d'Etalab", 'documents/Licence-Ouverte-2.0-fr.pdf', 'documents/Open-Licence-2.0-en.pdf',
                     'documents/ConditionsGeneralesUtilisation.pdf', 'README_fr.txt',
                     'et les photographies des observatoires sont sous la même licence, sauf les logos et les coordonnées'],
              'en': ['Etalab Open Licence', 'documents/ConditionsGeneralesUtilisation.pdf', 'README_en.txt',
                     'and the photographs of the observatories are under the same licence, except logos and contact details']}
    for language, words in wanted.items():
        guest = Client(side, None, slug)
        if language == 'en':
            guest.get('/select_lang/en')
        status, headers, body = guest.get('/terms_of_use')
        text = re.sub(r'[ \t\r\n]+', ' ', html.unescape(body.decode('utf-8', 'replace')))
        if status != 200:
            problems.append(f'{language} : statut {status}')
            continue
        problems += [f'{language} : « {w} » absent' for w in words if w not in text]
        problems += [f'{language} : « Report.txt » cité' for _ in [1] if 'Report.txt' in text]
    for path in ('/', f'/{slug}/', f'/{slug}/nos-donnees'):
        if b'href="/terms_of_use"' not in Client(side, None, slug).get(path)[2]:
            problems.append(f'{path} : pas de lien vers /terms_of_use')
    report.add("nouveau seul : conditions d'utilisation, /terms_of_use", ['conforme'], problems or ['conforme'])


# Ce qu'aucun texte ne dit plus d'une chronique en accès restreint : qu'elle se demande (Lou, 2026-11-16)
RESERVED_GONE = {'fr': ('données fermées', 'sur demande'), 'en': ('closed data', 'on request', 'on access request', 'on accepted request')}
# Dans la liste des chroniques d'une station, la mention en clair à côté du cadenas (Lou, 2026-11-19)
RESERVED_LABEL = {'fr': "Réservée aux membres de l'observatoire", 'en': 'Reserved for the members of the observatory'}
# La page d'une chronique réservée, pour qui n'y a pas droit (Lou, 2026-11-19 ; Chronique/reserved.html.twig)
RESERVED_REFUSAL = {
    'fr': ["Chronique réservée à l'observatoire", "Cette chronique est réservée aux membres de l'observatoire, pour son travail interne.",
           "BDOH n'en assure pas la diffusion : pour l'obtenir, adressez-vous aux partenaires qui la portent.",
           'Ses métadonnées restent visibles sur la page de sa station,',
           "Pour en savoir plus sur cette chronique, vous pouvez écrire aux gestionnaires de l'observatoire."],
    'en': ['Time series reserved for the observatory', 'This time series is reserved for the members of the observatory, for its internal work.',
           'BDOH does not distribute it: to obtain it, please contact the partners who do.',
           'Its metadata stay visible on the page of its station,',
           'To learn more about this time series, you can write to the managers of the observatory.'],
}
RESERVED_MEMBER = {'fr': ("Membre de l'observatoire ? Connectez-vous, puis demandez-en l'accès depuis le menu de votre compte.",
                          "Membre de l'observatoire ? Demandez-en l'accès depuis le menu de votre compte."),
                   'en': ('A member of the observatory? Sign in, then request access from your account menu.',
                          'A member of the observatory? Request access from your account menu.')}
RESERVED_PRODUCER = {'fr': 'Son producteur : {}.', 'en': 'Its producer: {}.'}
# Le lien du menu du compte, qui ne paraît que dans un observatoire qui a des chroniques réservées
MEMBER_ACCESS = {'fr': 'Accès aux chroniques réservées', 'en': 'Access to reserved time series'}


def reserved_problems(language, path, text, words):
    """Ce qui manque à une page qui parle des chroniques en accès restreint, et ce qu'elle dit encore de trop."""
    return ([f'{language} {path} : « {w} » absent' for w in words if w not in text]
            + [f'{language} {path} : « {w} » encore écrit' for w in RESERVED_GONE[language] if w in text])


def reserved_checks(base, side, slug, report):
    """Les chroniques en accès restreint sont réservées aux membres de leur observatoire, et BDOH n'en assure pas la
    diffusion (Lou, 2026-11-16 ; dev/differences.md, "Ouverture des données"). En français et en anglais, sans compte :
    les conditions, l'aide et l'inscription le disent, l'accueil de BDOH dit qu'un compte ouvre des données
    supplémentaires (Lou, 2026-12-14, un texte proposé pendant les essais), et aucun ne parle plus de "données fermées" fournies
    "sur demande". Dans la liste des
    chroniques d'une station qui en a une, la mention en clair à côté du cadenas (Lou, 2026-11-19). La page d'une
    chronique réservée, pour qui n'y a pas droit : refusée (403), elle dit ce qu'est la chronique, son producteur s'il est
    renseigné, sa station et les gestionnaires, et propose à un membre de se connecter, ou, connecté, de demander
    l'accès ; un membre la voit (200). Le lien "Accès aux chroniques réservées" du menu du compte ne paraît que
    dans un observatoire qui a des chroniques réservées. La page de la demande d'accès se compare dans le mode
    (expected.py)."""
    wanted = {
        'fr': {'/terms_of_use': ['réservées aux membres de leur observatoire', "réservée aux membres de l'observatoire",
                                 'adressez-vous aux partenaires qui la portent', "Un membre de l'observatoire en demande l'accès"],
               '/': ['accéder à plus de fonctionnalités et des données supplémentaires'], '/help': ['réservées à ses membres'],
               f'/{slug}/user/new': ['réservées aux membres de leur observatoire', 'si vous en êtes membre']},
        'en': {'/terms_of_use': ['reserved for the members of their observatory', 'reserved for the members of the observatory',
                                 'please contact the partners who do', 'A member of the observatory requests access'],
               '/': ['User accounts give access to more features and additional data.'], '/help': ['reserved for its members'],
               f'/{slug}/user/new': ['reserved for the members of their observatory', 'if you are a member']},
    }
    hidden = query(base, f"""SELECT c.slug, c.station, c.code, coalesce(p.nom, '') FROM ({CHRONIQUES}) c
                               JOIN chronique ch ON ch.id = c.id LEFT JOIN partenaire p ON p.id = ch.producteur_id
                              WHERE NOT c.estvisible ORDER BY (p.nom IS NULL), c.id LIMIT 1""")
    problems, tips, refusals = [], [], []
    for language, pages in wanted.items():
        guest = Client(side, None, slug)
        if language == 'en':
            guest.get('/select_lang/en')
        for path, words in pages.items():
            status, _, body = guest.get(path)
            if status != 200:
                problems.append(f'{language} {path} : statut {status}')
                continue
            text = ' '.join(html.unescape(re.sub(r'<[^>]+>', '', body.decode('utf-8', 'replace'))).split())
            problems += reserved_problems(language, path, text, words)
        for hidden_slug, station, code, producer in hidden:
            status, _, body = guest.get(f'/{hidden_slug}/station/{station}')
            if status != 200 or RESERVED_LABEL[language] not in html.unescape(body.decode('utf-8', 'replace')):
                tips.append(f'{language} /{hidden_slug}/station/{station} : la liste ne dit pas à qui la chronique est réservée')
            path = f'/{hidden_slug}/{station}/{code}'
            status, _, body = guest.get(path)
            page = html.unescape(body.decode('utf-8', 'replace'))
            text = ' '.join(re.sub(r'<[^>]+>', '', page).split())
            words = RESERVED_REFUSAL[language] + [RESERVED_MEMBER[language][0]] + ([RESERVED_PRODUCER[language].format(producer)] if producer else [])
            refusals += [f'{language} {path} : statut {status}'] if status != 403 else []
            refusals += [f'{language} {path} : "{w}" absent' for w in words if w not in text]
            refusals += [f'{language} {path} : lien "{link}" absent' for link in
                         (f'href="/{hidden_slug}/station/{station}"', f'href="/{hidden_slug}/#managers"',
                          # la connexion ramène à la chronique (ReturnPath, Lou, 2026-12-12)
                          f'href="/{hidden_slug}/login?_target_path={path}"')
                         if link not in urllib.parse.unquote(page)]
    if hidden:
        # Connecté sans droit : refusé, sans "Connectez-vous" ; le lien du menu, dans cet observatoire seulement, et pas
        # dans un observatoire sans chronique réservée. Un membre (gestionnaire de l'observatoire) voit la page.
        hidden_slug, station, code, _ = hidden[0]
        path = f'/{hidden_slug}/{station}/{code}'
        stranger = query(base, """SELECT u.email FROM utilisateur u WHERE u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now())
                                    AND NOT EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id) ORDER BY u.id LIMIT 1""")
        member = query(base, f"""SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
                                  WHERE r.valeur = 'gestionnaire' AND r.dtype = 'observatoire' AND o.slug = '{hidden_slug}'
                                    AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""")
        open_only = query(base, f"""SELECT o.slug FROM observatoire o WHERE NOT EXISTS (
                                     SELECT 1 FROM ({CHRONIQUES}) c WHERE c.slug = o.slug AND NOT c.estvisible) ORDER BY o.id LIMIT 1""")
        if stranger:
            client = Client(side, stranger[0][0], hidden_slug)
            status, _, body = client.get(path)
            text = ' '.join(re.sub(r'<[^>]+>', '', html.unescape(body.decode('utf-8', 'replace'))).split())
            refusals += [f'connecté sans droit {path} : statut {status}'] if status != 403 else []
            refusals += [f'connecté sans droit {path} : "{w}" absent' for w in RESERVED_MEMBER['fr'][1:] if w not in text]
            refusals += [f'connecté sans droit {path} : "Connectez-vous" encore écrit'] if 'Connectez-vous' in text else []
            refusals += [] if MEMBER_ACCESS['fr'] in text else [f"connecté sans droit {path} : le menu n'a pas \"{MEMBER_ACCESS['fr']}\""]
            for slug_open, in open_only:
                body = Client(side, stranger[0][0], slug_open).get(f'/{slug_open}/')[2]
                if MEMBER_ACCESS['fr'] in html.unescape(body.decode('utf-8', 'replace')):
                    refusals.append(f"connecté sans droit /{slug_open}/ : le menu a \"{MEMBER_ACCESS['fr']}\" sans chronique réservée")
        if member:
            status = Client(side, member[0][0], hidden_slug).get(path)[0]
            refusals += [f'membre {path} : statut {status}'] if status != 200 else []
    report.add('nouveau seul : chroniques réservées, textes', ['conforme'], problems or ['conforme'])
    report.add('nouveau seul : chroniques réservées, liste d’une station', ['conforme'], (tips or ['conforme']) if hidden else [NO_CASE])
    report.add('nouveau seul : chroniques réservées, page de refus et menu', ['conforme'], (refusals or ['conforme']) if hidden else [NO_CASE])


META = re.compile(r'<meta (?:name|property)="([\w:-]+)" content="([^"]*)">')
META_WORDS = {'fr': ('La Base de Données des Observatoires en Hydrologie', 'station', 'de {} à {}', 'en {}', 'sur BDOH.'),
              'en': ('The Hydrology Observatory Database', 'station', 'from {} to {}', 'in {}', 'on BDOH.')}


def meta_checks(base, side, slug, report):
    """Ce qu'un moteur de recherche, un aperçu de partage et un téléphone lisent d'une page, que seul le nouveau donne
    (Lou, 2026-12-07 ; dev/differences.md, « Description des pages et aperçus de partage »), et que les lignes des
    pages ne lisent pas : sur le portail, l'accueil d'un observatoire, une station, une chronique visible et un jeu de
    données, en français et en anglais, la largeur de l'écran, une description qui dit la page, ses balises Open Graph
    (la même description, l'adresse de la page, la langue) et la couleur du thème."""
    problems = []
    station = query(base, f"""SELECT s.code, s.nom FROM station s JOIN stations_sites ss ON ss.station_id = s.id
                               JOIN siteexperimental se ON se.id = ss.site_id JOIN observatoire o ON o.id = se.observatoire_id
                              WHERE o.slug = '{slug}' ORDER BY s.id LIMIT 1""")
    series = query(base, f"""SELECT c.station, s.nom, c.code, extract(year FROM ch.datedebutmesures)::int,
                                    extract(year FROM ch.datefinmesures)::int
                               FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id JOIN station s ON s.id = ch.station_id
                              WHERE c.slug = '{slug}' AND c.estvisible AND ch.datedebutmesures IS NOT NULL ORDER BY c.id LIMIT 1""")
    dataset = query(base, f"""SELECT d.uuid FROM dataset d JOIN observatoire o ON o.id = d.observatoire_id
                               WHERE o.slug = '{slug}' ORDER BY d.id LIMIT 1""")
    for language, (portal, at, years, year, ending) in META_WORDS.items():
        guest = Client(side, None, slug)
        if language == 'en':
            guest.get('/select_lang/en')
        pages = {'/': [portal], f'/{slug}/': []}
        if station:
            pages[f'/{slug}/station/{station[0][0]}'] = [f'{at} {station[0][1]}']
        if series:
            code, name, chronique, first, last = series[0]
            pages[f'/{slug}/{code}/{chronique}'] = [f'{at} {name}.', years.format(first, last) if first != last else year.format(first), ending]
        if dataset:
            pages[f'/{slug}/dataset/{dataset[0][0]}'] = []
        for path, words in pages.items():
            status, _, body = guest.get(path)
            if status != 200:
                problems.append(f'{language} {path} : statut {status}')
                continue
            tags = {name: html.unescape(value) for name, value in META.findall(body.decode('utf-8', 'replace'))}
            description = tags.get('description', '')
            wanted = {'viewport': 'width=device-width, initial-scale=1', 'og:description': description,
                      'og:url': f'{side.url}{path}', 'og:locale': 'en_GB' if language == 'en' else 'fr_FR', 'og:site_name': 'BDOH'}
            problems += [f'{language} {path} : {name} vaut « {tags.get(name)} », attendu « {value} »'
                         for name, value in wanted.items() if tags.get(name) != value]
            if not description.strip() or len(description) > 240:
                problems.append(f'{language} {path} : description vide ou trop longue ({len(description)} caractères)')
            problems += [f'{language} {path} : « {w} » absent de la description' for w in words if w not in description]
            if not tags.get('og:title', '').strip():
                problems.append(f'{language} {path} : og:title vide')
            if not re.fullmatch(r'#[0-9a-f]{6}', tags.get('theme-color', '')):
                problems.append(f'{language} {path} : theme-color « {tags.get("theme-color")} »')
    report.add('nouveau seul : description des pages et aperçus de partage', ['conforme'], problems or ['conforme'])

def help_legal_checks(base, side, slug, report):
    """L'aide et les mentions légales, deux pages pour tout BDOH que seul le nouveau a (Lou, 2026-11-16 ;
    dev/differences.md, « En-tête, fil d'Ariane et pied de page ») : en français et en anglais, l'aide donne la
    notice, le support, et l'onglet des gestionnaires de chaque observatoire de la base ; les mentions légales, leurs
    sections, ce qu'elles disent des données personnelles et la déclaration d'accessibilité, à son ancre. Le « ? »
    de la barre et la ligne des liens du pied de page mènent à elles sur toute page, portail compris : `expected.header`
    et `expected.footer` les comparent sur les pages des modes ; ici, sur trois pages, leurs adresses exactes."""
    help_problems, legal_problems = [], []
    slugs = [r[0] for r in query(base, "SELECT slug FROM observatoire ORDER BY id")]
    wanted = {
        'fr': (["La notice d'utilisation de BDOH", 'href="/user_manual"', 'bdoh.support@listes.inrae.fr', '« Gestionnaires »'],
               ['Éditeur', 'Publication', 'Hébergement', 'Données personnelles', 'Crédits', 'id="accessibilite"', 'GNU AGPL',
                'non conforme', 'Défenseur des droits', 'cil-dpo@inrae.fr', 'effacement',
                'Les logos appartiennent à leurs titulaires. Les photographies des observatoires sont sous Licence Ouverte 2.0']),
        'en': (['The BDOH user manual', 'href="/user_manual"', 'bdoh.support@listes.inrae.fr', '“Managers”'],
               ['Publisher', 'Publication', 'Hosting', 'Personal data', 'Credits', 'id="accessibilite"', 'GNU AGPL',
                'not compliant', 'Défenseur des droits', 'cil-dpo@inrae.fr', 'erased',
                'The logos belong to their holders. The photographs of the observatories are under the Etalab Open Licence 2.0']),
    }
    for language, (help_words, legal_words) in wanted.items():
        guest = Client(side, None, slug)
        if language == 'en':
            guest.get('/select_lang/en')
        for path, words, problems in (('/help', help_words, help_problems), ('/legal', legal_words, legal_problems)):
            status, _, body = guest.get(path)
            text = re.sub(r'[ \t\r\n]+', ' ', html.unescape(body.decode('utf-8', 'replace')))
            if status != 200:
                problems.append(f'{language} {path} : statut {status}')
                continue
            problems += [f'{language} {path} : « {w} » absent' for w in words if w not in text]
            if path == '/help':
                problems += [f'{language} /help : pas de lien vers /{s}/#managers' for s in slugs
                             if f'href="/{s}/#managers"' not in text]
    links = [b'href="/help"', b'href="/terms_of_use"', b'href="/legal"', b'href="/legal#accessibilite"',
             f'href="{expected.SOURCE}"'.encode()]
    for path in ('/', f'/{slug}/', f'/{slug}/nos-donnees'):
        body = Client(side, None, slug).get(path)[2]
        legal_problems += [f'{path} : pas de lien {link.decode()}' for link in links if link not in body]
        if b'class="help-link" href="/help"' not in body:
            help_problems.append(f'{path} : le « ? » ne mène pas à /help')
    report.add('nouveau seul : aide, /help', ['conforme'], help_problems or ['conforme'])
    report.add('nouveau seul : mentions légales et accessibilité, /legal', ['conforme'], legal_problems or ['conforme'])


def managers_checks(base, old_side, new_side, report):
    """L'onglet des gestionnaires de l'accueil d'un observatoire, que seul le nouveau a (Lou, 2026-11-16), comparé à la
    page de contact de l'ancien, pour chaque observatoire de la base : les mêmes noms ; leur adresse pour un compte
    connecté, et pour lui seul ; sans compte, la phrase qui dit de se connecter, avec le lien de connexion de
    l'observatoire. Les noms se comparent sans leur ordre, que la requête ne fixe pas pour deux noms de famille égaux."""
    slugs = [r[0] for r in query(base, "SELECT slug FROM observatoire ORDER BY id")]
    old_row = re.compile(r'<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>', re.S)
    new_row = re.compile(r'<span class="manager-name">(.*?)</span>(?:\s*<a class="manager-email" href="mailto:([^"]*)")?', re.S)
    problems, users = [], profiles(base)
    for profile in ('anonyme', 'utilisateur'):
        email = users.get(profile)
        if profile != 'anonyme' and not email:
            problems.append(f'{profile} : {NO_CASE}')
            continue
        old_client, new_client = Client(old_side, email, slugs[0]), Client(new_side, email, slugs[0])
        for slug in slugs:
            # Le tableau des gestionnaires seul : le pied de page de l'ancien range ses logos dans un autre tableau
            old_page = old_client.get(f'/{slug}/contact')[2].decode('utf-8', 'replace')
            old_page = html.unescape((re.findall(r'<table style="width:50%.*?</table>', old_page, re.S) or [''])[0])
            status, _, body = new_client.get(f'/{slug}/')
            tab = MANAGERS_TAB.search(body.decode('utf-8', 'replace'))
            if status != 200 or not tab:
                problems.append(f'{profile} /{slug}/ : statut {status}, onglet {"présent" if tab else "absent"}')
                continue
            tab = html.unescape(tab.group(0))
            old_people = sorted((' '.join(f'{first.strip()} {last.strip()}'.split()), (re.findall(r'mailto:([^"]+)', mail) or [''])[0])
                                for first, last, mail in old_row.findall(old_page))
            new_people = sorted((' '.join(name.split()), mail or '') for name, mail in new_row.findall(tab))
            if [n for n, _ in old_people] != [n for n, _ in new_people]:
                problems.append(f'{profile} /{slug}/ : noms {len(new_people)} au lieu de {len(old_people)}, ou différents')
            if email and old_people != new_people:
                problems.append(f'{profile} /{slug}/ : adresses différentes de la page de contact')
            if not email and any(mail for _, mail in new_people):
                problems.append(f'{profile} /{slug}/ : une adresse montrée sans compte')
            login = f'href="/{slug}/login?_target_path=/{slug}/"'  # qui ramène à l'accueil (ReturnPath)
            if bool(email) == (login in urllib.parse.unquote(tab)) and new_people:
                problems.append(f'{profile} /{slug}/ : phrase de connexion {"montrée" if email else "absente"}')
    report.add('nouveau seul : gestionnaires, onglet de l’accueil', ['conforme'], problems or ['conforme'])


DOI_RESOLVER = HERE / 'doi-resolver.php'


def citations_checks(base, side, slug, report):
    """Les blocs de citation, que seul le nouveau a (Lou, 2026-11-16 ; dev/differences.md, « Blocs de citation »),
    sur l'accueil de chaque observatoire et la page de chaque jeu de données de la base, attendus d'après la base, sans
    le code de BDOH : l'observatoire cite son DOI principal, sinon l'adresse de son accueil et la date ; un jeu de
    données cite son propre DOI, sinon (il emprunte celui de son observatoire, ou n'en a pas) l'adresse de sa page et
    la date, puis « Fait partie de » et la citation de l'observatoire ; les autres DOI de l'observatoire, ni principal
    ni d'un jeu, sont sous son bloc. Deux fois : par le repli de BDOH, le réseau du développement n'atteignant pas
    doi.org ; puis avec un faux doi.org (doi-resolver.php), dont la citation officielle doit paraître, réduite à du
    texte et à l'italique, en français et en anglais. Le cache des citations est vidé avant et après."""
    def bare(doi):
        return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:)', '', doi.strip(), flags=re.I)

    def block(path, client):
        status, _, body = client.get(path)
        found = CITATION_BLOCK.search(body.decode('utf-8', 'replace'))
        return status, html.unescape(found.group(0)) if found else None

    console = SIDES['new'].console
    clear = lambda: subprocess.run([*console, 'cache:pool:clear', 'cache.doi', '--env=prod'], capture_output=True)
    observatoires = query(base, """SELECT o.slug, o.nom, coalesce(p.identifiant, '') FROM observatoire o
                                   LEFT JOIN doi p ON p.id = o.doiprincipal_id ORDER BY o.id""")
    dois = query(base, "SELECT o.slug, d.identifiant FROM doi d JOIN observatoire o ON o.id = d.observatoire_id ORDER BY d.id")
    datasets = query(base, """SELECT o.slug, d.uuid, coalesce(x.identifiant, ''),
                                     (x.id IS NOT NULL AND (x.id = o.doiprincipal_id OR x.identifiant ~* '^(https?://(dx\\.)?doi\\.org/)?10\\.17180/obs\\.'))
                              FROM dataset d JOIN observatoire o ON o.id = d.observatoire_id
                              LEFT JOIN doi x ON x.id = d.doi_id ORDER BY d.id""")
    taken = {(o, bare(i)) for o, _, i, _ in datasets if i} | {(o, bare(m)) for o, _, m in observatoires if m}
    others = {(o, bare(i)) for o, i in dois} - taken
    problems = []
    guest = Client(side, None, slug)
    clear()
    for o, name, main in observatoires:
        status, text = block(f'/{o}/', guest)
        if not text:
            problems.append(f'/{o}/ : statut {status}, pas de bloc')
            continue
        wanted = [f'https://doi.org/{bare(main)}'] if main else [f'/{o}/home', 'données téléchargées le [date]']
        wanted += [f'https://doi.org/{i}' for x, i in sorted(others) if x == o]
        problems += [f'/{o}/ : « {w} » absent' for w in wanted if w not in text]
        if name.split()[0] not in text:
            problems.append(f'/{o}/ : le nom de l’observatoire absent')
    for o, uuid, doi, borrowed in datasets:
        status, text = block(f'/{o}/dataset/{uuid}', guest)
        if not text:
            problems.append(f'/{o}/dataset/{uuid} : statut {status}, pas de bloc')
            continue
        own = doi and borrowed != 't'
        wanted = [f'https://doi.org/{bare(doi)}'] if own else [f'/{o}/dataset/{uuid}', 'Fait partie de']
        problems += [f'/{o}/dataset/{uuid} : « {w} » absent' for w in wanted if w not in text]
        if own and 'Fait partie de' in text:
            problems.append(f'/{o}/dataset/{uuid} : « Fait partie de » avec un DOI propre')
    report.add('nouveau seul : citations, repli de BDOH', ['conforme'], problems or ['conforme'])

    # Avec un faux doi.org : l'observatoire au DOI principal, ses jeux à DOI propre, les autres DOI ; en anglais aussi
    problems = []
    public = HERE.parent.parent / 'public'
    (public / 'doi-resolver.php').write_bytes(DOI_RESOLVER.read_bytes())
    try:
        with new_on(base, base, f'DOI_RESOLVER={side.url}/doi-resolver.php/'):
            clear()
            english = Client(side, None, slug)
            english.get('/select_lang/en')
            cases = [(f'/{o}/', bare(m)) for o, _, m in observatoires if m]
            cases += [(f'/{o}/dataset/{u}', bare(d)) for o, u, d, b in datasets if d and b != 't']
            cases += [(f'/{o}/', i) for o, i in sorted(others)]
            if not cases:
                problems.append(NO_CASE)
            for path, doi in cases:
                for client, kind in ((guest, 'Jeu de données'), (english, 'Data set')):
                    status, _, body = client.get(path)
                    found = CITATION_BLOCK.search(body.decode('utf-8', 'replace'))
                    raw = found.group(0) if found else ''
                    official = f'<i>Citation officielle {html.escape(doi, quote=False)}</i> [{kind}]. Éditeur &amp; Cie.'
                    if official not in raw:
                        problems.append(f'{path} ({kind}) : citation officielle de {doi} absente ou mal réduite')
                    if '<scp>' in raw or '&amp;amp;' in raw:
                        problems.append(f'{path} ({kind}) : balise ou entité non réduite')
            clear()
    finally:
        (public / 'doi-resolver.php').unlink(missing_ok=True)
    report.add('nouveau seul : citations officielles, faux doi.org', ['conforme'], problems or ['conforme'])


def overview_checks(base, side, report):
    """La bande de toute la chronique, que seul le nouveau a (2026-11-11, dev/differences.md, « Graphique d'une
    chronique ») : pour une chronique visible de chaque sorte, sans compte, sa route rend de la première à la dernière
    date de la chronique, en 1000 tranches au plus, et le plus petit et le plus grand de ses minimums et maximums
    sont ceux des valeurs valides de la base (ni lacune, ni invalide) ; une chronique cachée répond 403."""
    kinds = {'continue': ('mesure', 'date'), 'calculee': ('mesure', 'date'), 'discontinue': ('plage', 'debut')}
    for dtype, (table, date) in kinds.items():
        found = query(base, f"""SELECT o.slug, c.id,
                                   round(1000 * extract(epoch FROM min(t.{date})))::bigint, round(1000 * extract(epoch FROM max(t.{date})))::bigint,
                                   min(t.valeur) FILTER (WHERE q.ordre NOT IN (100, 200)), max(t.valeur) FILTER (WHERE q.ordre NOT IN (100, 200))
                              FROM chronique c JOIN {table} t ON t.chronique_id = c.id JOIN qualite q ON q.id = t.qualite_id
                              JOIN station s ON s.id = c.station_id JOIN stations_sites ss ON ss.station_id = s.id
                              JOIN siteexperimental si ON si.id = ss.site_id JOIN observatoire o ON o.id = si.observatoire_id
                             WHERE c.estvisible AND c.dtype = '{dtype}'
                             GROUP BY o.slug, c.id HAVING count(*) FILTER (WHERE q.ordre NOT IN (100, 200)) > 0
                             ORDER BY count(*) DESC, c.id LIMIT 1""")
        if not found:
            report.add(f'nouveau seul : bande de toute la chronique, {dtype}', [NO_CASE], [NO_CASE])
            continue
        slug, cid, first, last, low, high = found[0]
        status, _, body = Client(side, None, slug).get(f'/{slug}/chronique/{cid}/overview')
        problems = []
        if status != 200:
            problems.append(f'statut {status}')
        else:
            data = json.loads(body)
            buckets = data['buckets']
            if abs(data['begin'] - int(first)) > 1 or abs(data['end'] - int(last)) > 1:
                problems.append('bornes')
            if not 0 < len(buckets) <= 1000 or any(not 0 <= b[0] < 1000 for b in buckets):
                problems.append(f'{len(buckets)} tranches')
            elif (min(b[1] for b in buckets), max(b[2] for b in buckets)) != (float(low), float(high)):
                problems.append('minimum ou maximum')
        report.add(f'nouveau seul : bande de toute la chronique, {dtype}', ['conforme'],
                   [f'non conforme : {", ".join(problems)}'] if problems else ['conforme'])
    hidden = query(base, """SELECT o.slug, c.id FROM chronique c JOIN station s ON s.id = c.station_id
                              JOIN stations_sites ss ON ss.station_id = s.id JOIN siteexperimental si ON si.id = ss.site_id
                              JOIN observatoire o ON o.id = si.observatoire_id
                             WHERE NOT c.estvisible ORDER BY c.id LIMIT 1""")
    if hidden:
        status = Client(side, None, hidden[0][0]).get(f'/{hidden[0][0]}/chronique/{hidden[0][1]}/overview')[0]
        report.add('nouveau seul : bande d’une chronique cachée, sans compte', ['conforme'],
                   ['conforme'] if status == 403 else [f'non conforme : statut {status}'])
    else:
        report.add('nouveau seul : bande d’une chronique cachée, sans compte', [NO_CASE], [NO_CASE])


def thinned_checks(base, side, report):
    """Le graphique allégé d'une chronique, que le nouveau calcule autrement (2026-11-12, dev/differences.md, « Graphique
    d'une chronique ») : pour la chronique continue visible qui a le plus de mesures valides en 2024, au-delà du seuil
    (GRAPH_MAX_POINTS), toute l'année, sans compte. La réponse se dit allégée et compte les mesures valides de la base ; ses
    points valides sont de vraies mesures (date et valeur), au plus autant que le seuil ; la plus petite et la plus grande valeur valide de
    l'année y sont : aucun pic ne se perd. Les points des lacunes et des invalides, qui raccordent les séries, ne se
    vérifient que par leur date."""
    label = 'nouveau seul : graphique allégé, pics et mesures de la base'
    window = "m.date >= '2024-01-01' AND m.date <= '2025-01-01'"
    found = query(base, f"""SELECT o.slug, c.id, count(*) FILTER (WHERE q.ordre NOT IN (100, 200))
                              FROM chronique c JOIN echantillonnage e ON e.id = c.echantillonnage_id AND e.code = 'instantaneous'
                              JOIN mesure m ON m.chronique_id = c.id AND {window} JOIN qualite q ON q.id = m.qualite_id
                              JOIN station s ON s.id = c.station_id JOIN stations_sites ss ON ss.station_id = s.id
                              JOIN siteexperimental si ON si.id = ss.site_id JOIN observatoire o ON o.id = si.observatoire_id
                             WHERE c.estvisible AND c.dtype = 'continue'
                             GROUP BY o.slug, c.id HAVING count(*) FILTER (WHERE q.ordre NOT IN (100, 200)) > {GRAPH_MAX_POINTS}
                             ORDER BY 3 DESC, c.id LIMIT 1""")
    if not found:
        report.add(label, [NO_CASE], [NO_CASE])
        return
    slug, cid, valid = found[0]
    measures = {(round(1000 * float(epoch)), float(value)) for epoch, value in query(base, f"""
        SELECT extract(epoch FROM m.date), m.valeur FROM mesure m JOIN qualite q ON q.id = m.qualite_id
         WHERE m.chronique_id = {cid} AND {window} AND q.ordre NOT IN (100, 200) AND m.valeur IS NOT NULL""")}
    dates = {when for when, _ in measures} | {round(1000 * float(epoch)) for epoch, in query(base, f"""
        SELECT extract(epoch FROM m.date) FROM mesure m WHERE m.chronique_id = {cid} AND {window}""")}
    status, _, body = Client(side, None, slug).get(
        f'/{slug}/chronique/{cid}/measures?beginDate=2024-01-01T00:00:00Z&endDate=2025-01-01T00:00:00Z')
    problems = []
    if status != 200:
        problems.append(f'statut {status}')
    else:
        data = json.loads(body)['chronicles'][0]
        points = [(round(t), v) for s in data['series'] if s['seriesFlag'].startswith('valid_')
                  for t, v in s['values'] if t is not None]
        others = [round(t) for s in data['series'] if not s['seriesFlag'].startswith('valid_')
                  for t, _ in s['values'] if t is not None]
        values = [v for _, v in measures]
        if not data['tooManyPoints'] or data['validMeasureCount'] != int(valid):
            problems.append(f"allègement {data['tooManyPoints']}, {data['validMeasureCount']} mesures valides pour {valid}")
        if not 0 < len(points) <= GRAPH_MAX_POINTS:
            problems.append(f'{len(points)} points valides')
        if any(point not in measures for point in points):
            problems.append(f'{sum(point not in measures for point in points)} points qui ne sont pas des mesures')
        if any(when not in dates for when in others):
            problems.append('raccords à une autre date que celles des mesures')
        if points and (min(v for _, v in points), max(v for _, v in points)) != (min(values), max(values)):
            problems.append('plus petite ou plus grande valeur absente')
    report.add(label, ['conforme'], [f'non conforme : {", ".join(problems)}'] if problems else ['conforme'])


def map_sites_checks(base, obs, stations, body):
    """Sur la page d'un observatoire, la légende de la carte (2026-11-11, dev/plans/2026-11-11_interface.md) : les sites
    de chaque station dessinée, que la carte allume ensemble, et sous la carte un bouton par site avec le nombre de ses
    stations placées, éteint quand il n'en a aucune. Sans station placée, ni carte ni boutons."""
    of = """FROM siteexperimental si JOIN observatoire o ON o.id = si.observatoire_id
              LEFT JOIN stations_sites ss ON ss.site_id = si.id LEFT JOIN station s ON s.id = ss.station_id"""
    lines = []
    wanted = dict(query(base, f"""SELECT s.code, string_agg(si.id::text, ',' ORDER BY si.id) {of}
                                   WHERE o.slug = '{obs}' AND s.point IS NOT NULL GROUP BY s.code"""))
    shown = {s['code']: ','.join(map(str, s['sites'])) for s in stations}
    if shown != wanted:
        lines.append(f'sites des stations : {sum(shown.get(c) != w for c, w in wanted.items())} différents sur {len(wanted)}')
    counts = query(base, f"""SELECT si.id, count(DISTINCT s.id) FILTER (WHERE s.point IS NOT NULL) {of}
                              WHERE o.slug = '{obs}' GROUP BY si.id ORDER BY si.id""")
    buttons = {i: (n, off) for i, off, n in re.findall(
        r'data-map-site="(\d+)"(\s+disabled)?>[^<]*· (\d+)</button>', body)}
    if not stations:
        if buttons or 'class="stations-map"' in body:
            lines.append('une carte ou des boutons de site sans aucune station placée')
    elif {i: n for i, (n, _) in buttons.items()} != dict(counts):
        lines.append(f'boutons des sites : {len(buttons)} pour {len(counts)} sites, ou des nombres qui diffèrent')
    elif any(bool(off) != (n == '0') for n, off in buttons.values()):
        lines.append('un bouton de site allumé sans station, ou éteint avec')
    return lines


def run_exports(args):
    check_instances(args)
    old, new = SIDES[args.old], SIDES[args.new]

    def run(side, case):
        r = subprocess.run([*side.console, *case, '--env=prod'], capture_output=True, text=True)
        lines = [f'code de sortie {r.returncode}', *with_report_facts(r.stdout.splitlines()), *r.stderr.splitlines()]
        # Le moment de l'export et le dossier temporaire changent à chaque fois.
        return [export_line(line) for line in lines if not line.startswith('# Printing ')]

    cases, missing = export_cases(args.base, args.random, args.seed)
    cases = [c for c in cases if args.only in ' '.join(c)]
    report = Report('exports')
    for name in (kind if kind.startswith('export ') else f'export d’une chronique {kind}' for kind in missing):
        if args.only in name:
            report.add(name, [NO_CASE], [NO_CASE])
    with contextlib.ExitStack() as stack:
        if args.inject_sql:
            # Une faute SQL (mutants.py), pour le nouveau seul, dans une copie : la base des cas reste intacte
            copy_base(args.base, 'bdoh_exports_new')
            inject_sql('bdoh_exports_new', args.inject_sql)
            new = Side(new.url, stack.enter_context(new_on('bdoh_exports_new', args.base)), new.login_link)
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            both = lambda case: [run(old, case), run(new, case)]
            for case, outputs in zip(cases, pool.map(both, cases)):
                report.add(' '.join(case), *outputs)
    if not args.inject_sql and (not args.only or args.only in 'csv'):
        csv_checks(args.base, new, report)
    report.close()


# Le rapport de l'ancien (Report.txt) et le README du nouveau, qui le remplace (dev/differences.md, « Le README des
# exports ») : ce qu'ils disent tous deux, sous une même forme. Le reste du README se vérifie à part (csv_checks).
REPORT_FILE = re.compile(r'# Printing (?:Report\.txt|README_fr\.txt) from ')
# Le README anglais, le même en anglais (Lou, 2026-11-19) : la comparaison à l'ancien, en français, prend le français ;
# csv_checks lit les deux
OTHER_README = re.compile(r'# Printing README_en\.txt from ')


def with_report_facts(lines):
    """La sortie d'un export en console, où chaque fichier commence par « # Printing NOM from … » : le rapport ou le
    README réduit à report_facts, les autres fichiers tels quels."""
    out, section, old, skip = [], None, False, False
    for line in [*lines, '# Printing <fin> from ']:
        if line.startswith('# Printing '):
            if section is not None:
                out += ['== rapport', *report_facts(section, old)]
            section = [] if REPORT_FILE.match(line) else None
            skip = bool(OTHER_README.match(line))
            old = line.startswith('# Printing Report.txt ')
            out.append(line)
        elif section is not None:
            section.append(line)
        elif not skip:
            out.append(line)
    return out[:-1]


def report_facts(lines, old=False):
    """Ce que disent tous deux le rapport de l'ancien et le README du nouveau, en français ou en anglais, dans un même
    ordre : format, période, fuseau, rééchantillonnage, DOI de l'observatoire ; puis, pour chaque chronique, ses mesures
    présentes (sans date s'il n'y en a qu'une : l'ancien n'en donne pas), les valeurs exportées (que l'ancien ne dit
    que rééchantillonnées), son fichier, sa généalogie et son calcul (entrées, barèmes, limites), le texte aux blancs
    près, ou son erreur. Un pas s'écrit « 1 day » dans l'ancien, « 1 jour » dans le nouveau : ramené à « 1 day ».
    old : le rapport de l'ancien, dont deux bogues se corrigent ici, et ici seulement, pour qu'un README qui les
    referait se voie (dev/differences.md, « Le README des exports ») : ses macros échappaient leur texte en HTML (une
    apostrophe en &#039;), décodé ; et, sans mesure présente, il comptait les valeurs d'un fichier qu'il n'écrivait
    pas (« 8929 mesures exportées » d'un mois vide à 5 minutes), ramenées à 0."""
    if old:
        lines = [html.unescape(line) for line in lines]
    def iso(date):
        m = re.fullmatch(r'(\d\d)[/-](\d\d)[/-](\d{4}) (\d\d:\d\d:\d\d)', date.strip())
        return f'{m[3]}-{m[2]}-{m[1]} {m[4]}' if m else date.strip()

    def doi(text):
        return re.sub(r'^(?:(?:https?://)?(?:dx\.)?doi\.org/)+', '', text)

    units = {'minute': 'minute', 'heure': 'hour', 'hour': 'hour', 'jour': 'day', 'day': 'day', 'mois': 'month',
             'month': 'month', 'an': 'year', 'year': 'year', 'événement': 'event', 'event': 'event'}

    def step(text):
        m = re.fullmatch(r'(\d+) (\w+)', text.strip())
        if not m:
            return text.strip()
        word = m[2] if m[2] in units else m[2][:-1] if m[2].endswith('s') else m[2]
        return f'{m[1]} {units.get(word, word)}'

    tz = r'UTC[+-]\d\d(?::?\d\d)?'
    head, dois, chroniques, kind, steps = [], [], [], None, []
    block, waiting = None, None  # le texte qu'on recueille (généalogie, calcul), la ligne qu'on attend (pas, erreur)
    # La section « Comment citer » du README, jusqu'au titre suivant : la citation de l'observatoire peut porter l'adresse
    # de son DOI, déjà comptée dans la liste de ses DOI (Lou, 2026-11-16, dev/differences.md, « Blocs de citation »)
    citing = False
    order = ['chronique', 'présentes', 'exportées', 'fichier', 'généalogie', 'calcul', 'erreur']

    def close():
        nonlocal block
        if block and chroniques:
            text = ' '.join(' '.join(block[1]).split())
            if text:
                chroniques[-1].append(f'{block[0]} {text}')
        block = None

    for raw in [*lines, '']:
        line = raw.strip()
        line = line[2:].strip() if line.startswith('- ') else line
        if re.fullmatch(r'(?:Comment citer|How to cite) ?:', line):
            citing = True
            continue
        if citing and raw[:1] not in ('', ' '):
            citing = False
        if citing:
            continue
        current = chroniques[-1] if chroniques else head
        if waiting and line:
            if waiting == 'pas':
                steps.append(step(line))
            waiting = None
            continue
        if m := (re.match(r'(?:Export du|Download from) .*? (?:au format|in the format) [«“]\s*(.+?)\s*[»”]$', line)
                 or re.match(r'Format\s*:\s*(.+)$', line)):
            close(); head.append(f'format {m[1]}')
        elif m := re.match(r"(?:Période d'extraction|Période demandée|Requested period)\s*:\s*(?:du|from) (.+?) UTC (?:au|to) (.+?) UTC$", line):
            close(); head.append(f'période {iso(m[1])} {iso(m[2])}')
        elif m := re.match(r'(?:Fuseau horaire(?: des dates)?|Time ?zone(?: of the dates)?)\s*:\s*UTC([+-]\d\d)(?::?(\d\d))?$', line):
            close(); head.append(f'fuseau {m[1]}:{m[2] or "00"}')
        elif m := (re.match(r'(?:Chronique(?: calculée)?|(?:Calculated )?[Tt]ime series) [«“]\s*(.+?)\s*[»”]\s*:$', line)
                   or re.match(r'## (\S+ / \S+) _+$', line)):
            close(); chroniques.append([f'chronique {m[1]}'])
        elif re.match(r'#+ ', line):
            close()
        elif m := (re.match(rf'(\d+) (?:mesures présentes|data points found), (?:du|from) (.+?) {tz} (?:au|to) (.+?) {tz}$', line)
                   or re.match(r'(?:Mesures présentes|Stored values)\s*:\s*(\d+)(?:, (?:du|from) (.+?) (?:au|to) (.+)|, .*)?$', line)):
            close(); current.append(f'présentes {m[1]}' + (f' du {iso(m[2])} au {iso(m[3])}' if int(m[1]) > 1 and m[2] else ''))
        elif re.match(r'(?:Une mesure présente|One data point found)$', line):
            close(); current.append('présentes 1')
        elif re.match(r'(?:Aucune mesure présente|No data points found)$', line):
            close(); current.append('présentes 0')
        elif m := (re.match(r'(\d+) (?:mesures exportées|data points extracted)$', line)
                   or re.match(r'(?:Valeurs exportées|Exported values)\s*:\s*(\d+)(?:, |$)', line)):
            close(); current.append(f'exportées {m[1]}')
        elif re.match(r'(?:Une mesure exportée|One data point extracted)$', line):
            close(); current.append('exportées 1')
        elif re.match(r'(?:Aucune mesure exportée|No data points extracted)$', line):
            close(); current.append('exportées 0')
        elif m := re.match(r'(?:Fichier|File)\s*:\s*(.+)$', line):
            close(); current.append(f'fichier {m[1]}')
        elif re.match(r'(?:Généalogie|Genealogy|Lineage)\s*:?$', line):
            close(); block = ('généalogie', [])
        elif re.match(r'(?:Calcul|Computation)\s*:$', line):
            close(); block = ('calcul', [])
        elif re.match(r'(?:Chronique mère unique|Première chronique mère|Single parent time series|First parent time series)\s*:', line) \
                and (block is None or block[0] != 'calcul'):
            close(); block = ('calcul', [line])
        elif re.match(r'(?:Export réalisé à pas de temps fixe|Download made with fixed time steps)$', line):
            close()
        elif m := re.match(r"(?:Type d'échantillonnage|Sampling type|Rééchantillonnage|Resampling)\s*:\s*(.+)$", line):
            close(); kind = m[1]
        elif m := re.match(r'(?:Pas de temps|Time step)\s*:\s*(.*)$', line):
            close()
            if m[1]:
                steps.append(step(m[1]))
            else:
                waiting = 'pas'
        elif block is None and (m := (re.match(r'dx\.doi\.org/(\S+) \[', line) or re.match(r'https://doi\.org/(\S+)(?: \(|$)', line))):
            dois.append(f'doi {doi(m[1])}')
        elif re.match(r"(?:Une erreur s'est produite pendant l'export|An error happened during the extraction|Erreur|Error)\s*:", line):
            close(); current.append('erreur'); waiting = 'erreur'
        elif block is not None and line:
            block[1].append(line)
    close()
    # L'ancien ne dit les valeurs exportées que d'un export rééchantillonné
    keep = lambda fact: kind or steps or not fact.startswith('exportées ')
    facts = [*head]
    if kind or steps:
        facts.append(f'rééchantillonnage {kind or "?"}, {steps[0] if steps else "?"}')
    # Les DOI de l'observatoire, triés : l'ancien les écrit dans l'ordre où PostgreSQL rend la relation, sans tri
    # (dev/differences.md, "Listes sans tri"), qu'une mise à jour d'un DOI change (migration de la relecture,
    # 2026-11-23) ; leur présence compte, pas leur ordre
    facts += sorted(dois)
    for chronique in chroniques:
        if old and 'présentes 0' in chronique:
            chronique = ['exportées 0' if fact.startswith('exportées ') else fact for fact in chronique]
        facts += sorted(filter(keep, chronique), key=lambda fact: order.index(fact.split(' ')[0]))
    return facts

def console_files(output):
    """Les fichiers d'un export en console, par nom (ConsoleArchiver les écrit l'un après l'autre, chacun après
    « # Printing NOM from … ») ; les PDF, seulement nommés (« # Ignoring NOM »)."""
    files, current = {}, None
    for line in output.splitlines():
        if m := re.match(r'# (?:Printing (\S+) from |Ignoring (\S+))', line):
            current = m[1]
            files[m[1] or m[2]] = []
            if m[2]:
                current = None
        elif current is not None:
            files[current].append(line)
    # Une ligne vide suit chaque marque
    return {name: lines[1:] if lines and lines[0] == '' else lines for name, lines in files.items()}


HAS_2024 = """(EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id AND m.date >= '2024-01-01' AND m.date < '2025-01-01'
                     AND m.valeur IS NOT NULL)
            OR EXISTS (SELECT 1 FROM plage p WHERE p.chronique_id = c.id AND p.debut >= '2024-01-01' AND p.debut < '2025-01-01'))"""
# (nom, chroniques, extraction, pas, fuseau, langue) : chaque sorte de chronique, chaque rééchantillonnage, un fuseau
# négatif, l'anglais, et un export mêlé d'une chronique ouverte et d'une cachée
CSV_CASES = [
    ('continue', ["c.dtype = 'continue' AND c.estvisible"], 'identical', [], '+01:00', 'fr'),
    ('continue, moyenne journalière', ["c.dtype = 'continue' AND c.estvisible"], 'mean', ['7'], '+01:00', 'fr'),
    # Une unité de cumul autre que celle des valeurs (un débit et son volume) : celle que doit dire meta_series.csv
    ('continue, cumul journalier', ["c.dtype = 'continue' AND c.estvisible AND c.unitecumul_id <> c.unite_id"], 'cumulative', ['7'], '+01:00', 'fr'),
    ('continue, interpolation à 60 min, UTC-05, en anglais', ["c.dtype = 'continue' AND c.estvisible"], 'instantaneous', ['60'], '-05:00', 'en'),
    ('discontinue', ["c.dtype = 'discontinue' AND c.estvisible"], 'identical', [], '+01:00', 'fr'),
    ('calculee', ["c.dtype = 'calculee' AND c.estvisible"], 'identical', [], '+01:00', 'fr'),
    ('convertie', ["c.dtype = 'convertie' AND c.estvisible"], 'identical', [], '+00:00', 'fr'),
    ('cachée', ['NOT c.estvisible'], 'identical', [], '+01:00', 'fr'),
    ('cachée et ouverte', ["c.dtype = 'continue' AND NOT c.estvisible", "c.dtype = 'continue' AND c.estvisible"], 'identical', [], '+01:00', 'fr'),
]
CSV_COLUMNS = {
    'measures': ['station', 'series', 'parameter', 'time', 'time_end', 'value', 'unit', 'quality', 'value_min', 'value_max'],
    'meta_series.csv': ['station', 'series', 'name', 'parameter', 'parameter_name', 'unit', 'kind', 'sampling',
                        'direction', 'valid_min', 'valid_max', 'producer', 'dataset', 'dataset_doi', 'access',
                        'licence', 'updated', 'page', 'file', 'n_values', 'n_gaps', 'time_first', 'time_last'],
    'meta_station.csv': ['station', 'name', 'latitude_wgs84', 'longitude_wgs84', 'altitude', 'municipality', 'insee_code',
                         'sites', 'page'],
    'meta_quality.csv': ['quality', 'label', 'is_gap'],
}
OPEN_LICENCE_URL = 'https://www.data.gouv.fr/datasets/licence-ouverte-2-0'


def csv_case_chroniques(base, wheres):
    """Des chroniques qui ont des mesures en 2024, une par condition, toutes du même observatoire : (identifiant, code,
    identifiant de la station, code de la station, visible, observatoire)."""
    found = []
    for where in wheres:
        same = f"AND k.slug = '{found[0][5]}'" if found else ''
        rows = query(base, f"""SELECT c.id, c.code, s.id, s.code, c.estvisible, k.slug FROM chronique c
                               JOIN station s ON s.id = c.station_id JOIN ({CHRONIQUES}) k ON k.id = c.id
                               WHERE {where} AND {HAS_2024} {same} ORDER BY c.id LIMIT 1""", NEW_SERVER)
        if not rows:
            return []
        found.append(rows[0])
    return found


def csv_checks(base, side, report):
    """Le format CSV, que seul le nouveau a (dev/plans/2026-11-13_fair-exports.md), pour chaque cas de CSV_CASES : l'export
    CSV contre le même au format BDOH, que la comparaison à l'ancien juge par ailleurs (mêmes lignes, dates de début et de
    fin, valeurs, codes de qualité hors lacunes, minimum et maximum ; l'unité, celle des cumuls pour un cumul, dans
    meta_series.csv et sur chaque ligne des fichiers de données), puis la
    forme : en-têtes, valeurs manquantes, dates ISO 8601 au fuseau demandé, codes de qualité décrits et lacunes cohérentes,
    métadonnées contre la base et les fichiers, licence de chaque chronique et de chaque table du CSVW, description CSVW
    fidèle aux fichiers, README qui nomme chaque fichier et décrit chaque colonne, en 80 colonnes."""
    import csv
    period = ['2024-01-01T00:00:00+00:00', '2025-01-01T00:00:00+00:00']
    iso = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?[+-]\d\d:\d\d')
    number = re.compile(r'-?\d+(?:\.\d+)?')
    for name, wheres, extractor, step, tz, lang in CSV_CASES:
        chroniques = csv_case_chroniques(base, wheres)
        if not chroniques:
            report.add(f'nouveau seul : export CSV, {name}', [NO_CASE], [NO_CASE])
            continue
        problems, outputs = [], {}
        for fmt in ('csv', 'bdoh'):
            r = subprocess.run([*side.console, f'bdoh:export:{extractor}', *step, *period, *(c[0] for c in chroniques),
                                '--format', fmt, '--timezone', f"'{tz}'", '--locale', lang, '--env=prod'],
                               capture_output=True, text=True)
            if r.returncode != 0:
                problems.append(f'{fmt} : code de sortie {r.returncode} {r.stderr[-300:]}')
            outputs[fmt] = console_files(r.stdout)
        files = outputs['csv']
        tables = {file: [row for row in csv.reader(lines) if row] for file, lines in files.items() if file.endswith('.csv')}
        measure_files = [f'{station}_{code}.csv' for _, code, _, station, _, _ in chroniques]
        for file, wanted in [*((m, CSV_COLUMNS['measures']) for m in measure_files),
                             *((f, c) for f, c in CSV_COLUMNS.items() if f != 'measures')]:
            if file not in tables or not tables[file]:
                problems.append(f'{file} absent ou vide')
            elif tables[file][0] != wanted:
                problems.append(f'{file} : en-tête {tables[file][0]}')
        if problems:
            report.add(f'nouveau seul : export CSV, {name}', ['conforme'], problems)
            continue
        qualities = {row[0]: row[2] for row in tables['meta_quality.csv'][1:]}
        series = {(row[0], row[1]): dict(zip(CSV_COLUMNS['meta_series.csv'], row)) for row in tables['meta_series.csv'][1:]}
        for (cid, code, _, station, visible, _), measure_file in zip(chroniques, measure_files):
            # Le paramètre et l'unité de chaque ligne (Lou, 2026-11-16 et 19) : retirés ici après avoir été comparés à ceux
            # de meta_series.csv, pour que la suite lise station, chronique, dates, valeur, qualité, minimum, maximum
            rows = tables[measure_file][1:]
            wanted_unit = series.get((station, code), {}).get('unit')
            wanted_parameter = series.get((station, code), {}).get('parameter')
            if any(len(row) != 10 for row in rows):
                problems.append(f'{measure_file} : une ligne n’a pas 10 colonnes')
                continue
            if {row[6] for row in rows} - {wanted_unit}:
                problems.append(f'{measure_file} : unité {sorted({row[6] for row in rows})}, {wanted_unit} dans meta_series.csv')
            if {row[2] for row in rows} - {wanted_parameter}:
                problems.append(f'{measure_file} : paramètre {sorted({row[2] for row in rows})}, {wanted_parameter} dans meta_series.csv')
            values = [row[:2] + row[3:6] + row[7:] for row in rows]
            for row in values:
                if len(row) != 8 or row[:2] != [station, code] or not iso.fullmatch(row[2]) or not row[2].endswith(tz) \
                        or not (row[3] == 'NA' or iso.fullmatch(row[3])) or row[5] not in qualities \
                        or (row[4] == 'NA') != (qualities[row[5]] == 'true') \
                        or not all(cell == 'NA' or number.fullmatch(cell) for cell in (row[4], row[6], row[7])):
                    problems.append(f'{measure_file} : ligne mal formée {row}')
                    break
            # Le même export au format BDOH : trois lignes d'en-tête, puis [début;]fin?;valeur;qualité;min;max
            bdoh = outputs['bdoh'].get(f'{station}_{code}.txt', [])
            body = [line.split(';') for line in bdoh[3:] if line]
            when = lambda cell: (lambda d: f'{d[3]}-{d[2]}-{d[1]}T{d[4]}{tz}' if d else cell)(
                re.fullmatch(r'(\d\d)/(\d\d)/(\d{4}) (\d\d:\d\d:\d\d)(?:\.0+)?', cell))
            if len(body) != len(values):
                problems.append(f'{measure_file} : {len(values)} lignes en CSV, {len(body)} au format BDOH')
            else:
                for cells, row in zip(body, values):
                    ranged = len(cells) == 6
                    value, quality, low, high = cells[2:6] if ranged else cells[1:5]
                    gap = value == '-9999'
                    same = row[2] == when(cells[0]) and (row[3] == when(cells[1]) if ranged else row[3] == 'NA') \
                        and (row[4] == 'NA') == gap and (gap or float(row[4]) == float(value)) \
                        and (gap or row[5] == quality) \
                        and all((c == 'NA') == (b == '') and (c == 'NA' or float(c) == float(b)) for c, b in ((row[6], low), (row[7], high)))
                    if not same:
                        problems.append(f'{measure_file} : CSV {row[2:]} contre BDOH {cells}')
                        break
            s = series.get((station, code))
            if s is None:
                problems.append(f'meta_series.csv sans {station} / {code}')
                continue
            if lang == 'fr' and len(bdoh) > 1 and s['unit'] != bdoh[1].split(';')[3]:
                problems.append(f"unité {s['unit']}, {bdoh[1].split(';')[3]} au format BDOH")
            if s['access'] != ('open' if visible == 't' else 'restricted') or \
                    s['licence'] != ('etalab-2.0' if visible == 't' else 'ConditionsGeneralesUtilisation.pdf'):
                problems.append(f"accès {s['access']}, licence {s['licence']}")
            n = sum(row[4] != 'NA' for row in values)
            if s['file'] != measure_file or int(s['n_values']) != n or int(s['n_gaps']) != len(values) - n \
                    or (values and (s['time_first'], s['time_last']) != (values[0][2], values[-1][2])):
                problems.append(f"meta_series.csv : {s['file']}, {s['n_values']} valeurs, {s['n_gaps']} lacunes, "
                                f"{s['time_first']} à {s['time_last']} ; dans le fichier {n}, {len(values) - n}")
            if not s['page'].endswith(f'/{station}/{code}'):
                problems.append(f"page {s['page']}")
            # Le code du paramètre et la date de dernière mise à jour, contre la base : le calcul d'une chronique calculée
            # ou convertie, sinon son dernier import ou sa dernière suppression de valeurs (Lou, 2026-11-19)
            known = query(base, f"""SELECT coalesce(p.code, 'NA'), coalesce(to_char(coalesce(c.miseajour, (
                                         SELECT max(h.date) FROM historique h WHERE h.chronique_id = c.id
                                            AND h.dtype IN ('donneesImport', 'donneesSuppression'))), 'YYYY-MM-DD'), 'NA')
                                    FROM chronique c LEFT JOIN typeparametre p ON p.id = c.parametre_id WHERE c.id = {cid}""", NEW_SERVER)[0]
            if (s['parameter'], s['updated']) != tuple(known):
                problems.append(f"meta_series.csv : paramètre {s['parameter']}, mise à jour {s['updated']} ; dans la base {known}")
        if len(series) != len(chroniques):
            problems.append(f'meta_series.csv : {len(series)} lignes pour {len(chroniques)} chroniques')
        stations = tables['meta_station.csv'][1:]
        if sorted(row[0] for row in stations) != sorted({c[3] for c in chroniques}):
            problems.append(f'meta_station.csv : {[row[0] for row in stations]}')
        for row in stations:
            if row[2] != 'NA' and not (-90 <= float(row[2]) <= 90 and -180 <= float(row[3]) <= 180):
                problems.append(f'position {row[2:4]}')
        mixed = len({c[4] for c in chroniques}) > 1
        if mixed != ('Licences.txt' in files):
            problems.append(f"Licences.txt {'absent' if mixed else 'en trop'}")
        # La description CSVW : chaque table, ses colonnes, sa licence
        try:
            described = json.loads('\n'.join(files.get('csv-metadata.json', [])))
            urls = {table['url']: table for table in described['tables']}
            if set(urls) != {*measure_files, 'meta_series.csv', 'meta_station.csv', 'meta_quality.csv'}:
                problems.append(f'csv-metadata.json : tables {sorted(urls)}')
            for file in urls.keys() & tables.keys():
                if [c['name'] for c in urls[file]['tableSchema']['columns']] != tables[file][0]:
                    problems.append(f'csv-metadata.json : colonnes de {file}')
            for (_, _, _, _, visible, _), file in zip(chroniques, measure_files):
                wanted = OPEN_LICENCE_URL if visible == 't' else 'ConditionsGeneralesUtilisation.pdf'
                if urls.get(file, {}).get('dc:license', {}).get('@id') != wanted:
                    problems.append(f'csv-metadata.json : licence de {file}')
            # Une licence pour tout le groupe, seulement si toutes ses tables ont la même : toutes les chroniques ouvertes
            if all(c[4] == 't' for c in chroniques) != ('dc:license' in described):
                problems.append('csv-metadata.json : licence du groupe')
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            problems.append(f'csv-metadata.json illisible : {e!r}')
        # Les deux README, en français et en anglais quelle que soit la langue de l'export (Lou, 2026-11-19) : chacun nomme
        # chaque fichier, décrit chaque colonne, ligne entière, dit la date de mise à jour de chaque chronique, et tient
        # en 80 colonnes
        for readme_name, missing, update in (('README_fr.txt', 'Code des valeurs manquantes : NA', 'Dernière mise à jour : '),
                                             ('README_en.txt', 'Missing data code: NA', 'Last update: ')):
            readme = files.get(readme_name, [])
            for file in files:
                if f'├── {file}' not in readme and f'└── {file}' not in readme:
                    problems.append(f'{readme_name} ne nomme pas {file}')
            for wanted in {c for cs in CSV_COLUMNS.values() for c in cs}:
                if f'- displayed_name: {wanted}' not in readme:
                    problems.append(f'{readme_name} ne décrit pas la colonne {wanted}')
            if missing not in readme:
                problems.append(f'{readme_name} ne dit pas NA')
            # (une valeur trop longue passe sous son libellé, que field() écrit seul, sans l'espace final)
            if sum(line.startswith(update) or line == update.rstrip() for line in readme) != len(chroniques):
                problems.append(f'{readme_name} : la date de mise à jour manque à une chronique')
            if any(len(line) > 80 for line in readme if not re.search(r'https?://\S{50,}', line)):
                problems.append(f'{readme_name} : ligne de plus de 80 caractères')
        # La description CSVW, dans les deux langues : le titre anglais d'une colonne est son nom, celui de l'en-tête
        try:
            for table in described['tables']:
                for column in table['tableSchema']['columns']:
                    if column['titles'].get('en') != column['name'] or not column['titles'].get('fr') \
                            or {d['@language'] for d in column['dc:description']} != {'fr', 'en'}:
                        problems.append(f"csv-metadata.json : titres ou descriptions de {table['url']} / {column['name']}")
                        break
        except (NameError, KeyError, TypeError, AttributeError) as e:
            problems.append(f'csv-metadata.json : langues illisibles ({e!r})')
        report.add(f'nouveau seul : export CSV, {name}', ['conforme'], problems or ['conforme'])


# --- État de la base après les calculs ------------------------------------------------------------

NEW_SERVER = 'bdoh-db'  # le nouveau serveur, où tournent l'ancien code (reference-17) et le nouveau
OLD_17_PARAMETERS = OUT.parent / 'app-17' / 'app' / 'config' / 'parameters.yml'


def state_commands(base):
    """Les calculs, choisis par des règles : une chaîne de trois chroniques calculées, recalculée
    depuis la première avec propagation ; une chronique convertie qui a une fille, avec propagation,
    et une sans fille ; les taux de remplissage d'une chronique continue ; enfin le recalcul des
    configurations incomplètes relevées par l'inspection des bases, qui doit être refusé proprement :
    une chronique calculée sans première transformation, une convertie sans conversion. Un calcul dont la base
    n'a pas de cas est laissé de côté (OTHU n'a que des chroniques continues)."""
    def first(sql):
        rows = query(base, sql, NEW_SERVER)
        return rows[0][0] if rows and rows[0][0] else None
    user = first("SELECT id FROM utilisateur WHERE roleadmin = 'FCT' ORDER BY id LIMIT 1")
    chain = first("""
        SELECT a.sortie_id FROM transformation a
          JOIN transformation b ON b.entree_id = a.sortie_id
          JOIN transformation c ON c.entree_id = b.sortie_id
          JOIN chronique e ON e.id = a.entree_id
         WHERE e.nbmesures > 0 ORDER BY a.sortie_id LIMIT 1""")
    converted = """
        SELECT cv.sortie_id FROM conversion cv JOIN chronique e ON e.id = cv.entree_id
         WHERE e.nbmesures > 0
           AND {} EXISTS (SELECT 1 FROM transformation t WHERE t.entree_id = cv.sortie_id)
         ORDER BY cv.sortie_id LIMIT 1"""
    continuous = first("SELECT id FROM chronique WHERE dtype = 'continue' AND nbmesures > 0 ORDER BY id LIMIT 1")
    commands = [
        ['bdoh:compute:chronique', chain, user, '--propagate'],
        ['bdoh:convert:chronique', first(converted.format('')), user, '--propagate'],
        ['bdoh:convert:chronique', first(converted.format('NOT')), user],
        ['bdoh:compute:filling_rates', continuous],
        ['bdoh:compute:chronique', first("""SELECT min(id) FROM chronique
                                             WHERE dtype = 'calculee' AND premiereentree_id IS NULL"""), user],
        ['bdoh:convert:chronique', first("""SELECT min(c.id) FROM chronique c WHERE c.dtype = 'convertie'
             AND NOT EXISTS (SELECT 1 FROM conversion cv WHERE cv.sortie_id = c.id)"""), user],
    ]
    return [command for command in commands if None not in command]


# L'empreinte au bit près d'une base, table par table : dev/reference/fingerprint.sql
FINGERPRINTS = {table: sql for sql, table in re.findall(
    r"^(SELECT '(\w+)', .*?);$", (HERE.parent / 'reference' / 'fingerprint.sql').read_text(), re.M | re.S)}

# Ce que les calculs écrivent, sans les dates du moment (mise à jour, création et exécution des
# tâches) ni la trace d'erreur des tâches, que BDOH ne lit pas (dev/differences.md) ; les mesures, les
# plages, les points de contrôle et les taux, en une empreinte par chronique, au bit près.
STATE_QUERIES = {
    **FINGERPRINTS,
    'chronique': """
        SELECT ((to_jsonb(c) - 'miseajour')
                || jsonb_build_object('miseajour récente', c.miseajour > now() - interval '1 hour'))::text
          FROM chronique c ORDER BY c.id""",
    'historique': """
        SELECT (to_jsonb(h) - 'id' - 'date' - 'datecreation')::text FROM historique h WHERE h.id > {historique}
         ORDER BY h.id""",
    # La sortie d'erreur d'une tâche en échec : la console de Symfony 7 présente l'exception
    # autrement que celle de Symfony 2 (dev/differences.md) ; seul compte qu'elle en ait une.
    'jms_jobs': """
        SELECT ((to_jsonb(j) - 'createdat' - 'startedat' - 'checkedat' - 'executeafter' - 'closedat'
                 - 'workername' - 'runtime' - 'memoryusage' - 'memoryusagereal' - 'stacktrace')
                || CASE WHEN j.exitcode <> 0 AND j.erroroutput <> ''
                        THEN jsonb_build_object('erroroutput', '<erreur>') ELSE '{{}}' END)::text
          FROM jms_jobs j ORDER BY j.id""",
    'jms_job_related_entities': "SELECT * FROM jms_job_related_entities ORDER BY 1, 2, 3",
    'bareme': "SELECT (to_jsonb(b) - 'datecreation')::text FROM bareme b ORDER BY b.id",
    'station': "SELECT (to_jsonb(s) - 'point')::text, ST_AsEWKT(point) FROM station s ORDER BY id",
    'transformation': "SELECT * FROM transformation ORDER BY id",
    'jeubareme': "SELECT (to_jsonb(j) - 'datecreation')::text FROM jeubareme j ORDER BY j.id",
    'baremejeubareme': "SELECT * FROM baremejeubareme ORDER BY id",
    'bassin': "SELECT (to_jsonb(b) - 'perimetre')::text, md5(ST_AsEWKT(perimetre)) FROM bassin b ORDER BY id",
    'courseau': "SELECT (to_jsonb(c) - 'trace')::text, md5(ST_AsEWKT(trace)) FROM courseau c ORDER BY id",
}

# Ce qu'une empreinte de table laisse de côté, dans toutes les tables : les dates du moment et ce qui
# est tiré au hasard ; ces colonnes se comparent, quand elles comptent, par les requêtes nommées.
MOMENT_COLUMNS = ['miseajour', 'datecreation', 'derniereconnection', 'password', 'salt', 'confirmationtoken',
                  'theiapassword', 'executed_at', 'lastrunat']


def other_tables_lines(base, known):
    """Toutes les tables que les requêtes nommées (known) ne lisent pas, une ligne chacune : son nombre
    de lignes et son empreinte ; et le nombre de tables du schéma temp, que les imports remplissent. Une
    écriture dans une table qu'on n'attendait pas se voit ainsi. L'empreinte est une somme, sans tri ni texte
    assemblé : assembler celle de 257 millions de mesures dépasse la mémoire de PostgreSQL."""
    # Le compteur des consultations, que seul le nouveau remplit, à chaque page de chronique : usage_checks le lit
    tables = [row[0] for row in query(base, """SELECT table_name FROM information_schema.tables
                                                WHERE table_schema = 'bdoh' AND table_type = 'BASE TABLE'
                                                ORDER BY 1""", NEW_SERVER) if row[0] not in known and row[0] != 'series_views']
    keys = ''.join(f" - '{column}'" for column in MOMENT_COLUMNS)
    lines = []
    for table in tables:
        if table in FINGERPRINTS:  # les mesures et leurs voisines : plus vite en binaire, et au bit près
            rows = query(base, FINGERPRINTS[table], NEW_SERVER)
            lines.append(f'{table}\t{sum(int(r[2]) for r in rows)}\t{sum(int(r[3]) for r in rows)}')
            continue
        row = query(base, f"""SELECT count(*), coalesce(sum(('x' || substr(md5((to_jsonb(t){keys})::text), 1, 15))::bit(60)::bigint), 0)
                                FROM bdoh.{table} t""", NEW_SERVER)[0]
        lines.append(f'{table}\t' + '\t'.join(row))
    temp = query(base, "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'temp'", NEW_SERVER)[0][0]
    return [*lines, f'schéma temp\t{temp} tables']


# Le seuil d'allègement des graphiques du nouveau, celui de sa configuration (GRAPH_MAX_POINTS, services.yml de BdohDataBundle)
GRAPH_MAX_POINTS = 5000
SINK_HOST, SINK_PORT = '172.30.26.1', 2525  # smtp_sink(), sur la passerelle du réseau de compose.yaml
MAILPIT = 'http://172.30.26.25:8025'  # service mailpit de compose.yaml (make mail-start)


EXPORT_LINK = re.compile(r'Votre export de chronique est prêt : \S*/mesure/export/\d+/([0-9a-f]{32})/file\r?\nCe lien reste valable \d+ jours\.')
OLD_EXPORT_BODY = 'Veuillez trouver en pièce jointe votre export de chronique.'
EXPORT_FILES = lambda token: (HERE.parent.parent / 'var' / 'exports' / f'{token}.zip').read_bytes()


LICENCE_FILE = re.compile(r'ConditionsGeneralesUtilisation|Licence-Ouverte|Open-Licence')


def archive_lines(name, kind, body):
    """Une archive d'export : son nom et son type, puis ses fichiers."""
    lines = [f'Pièce jointe : {name} ({kind})']
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for inner in z.namelist():
            # Les fichiers de licence changent selon les chroniques : open_data_checks les vérifie
            if inner.endswith('.pdf') and LICENCE_FILE.search(inner):
                continue
            content = z.read(inner)
            if inner in ('Report.txt', 'README_fr.txt'):
                lines += ['== rapport', *report_facts(content.decode('utf-8', 'replace').splitlines(), old=inner == 'Report.txt')]
            elif inner == 'README_en.txt':  # le même en anglais : csv_checks le lit
                continue
            elif inner.endswith('.txt'):
                lines += [f'== {inner}', *map(export_line, content.decode('utf-8', 'replace').splitlines())]
            else:
                lines.append(f'== {inner} {hashlib.sha256(content).hexdigest()[:16]}')
    return lines


def mail_lines(ordered=True):
    """Les courriels retenus par Mailpit, du plus ancien au plus récent (ou rangés par leur texte,
    quand leur ordre ne compte pas), pièces jointes dépliées."""
    get = lambda path: urllib.request.urlopen(MAILPIT + path, timeout=60).read()
    messages = []
    for summary in sorted(json.loads(get('/api/v1/messages'))['messages'], key=lambda m: m['Created']):
        m = json.loads(get(f"/api/v1/message/{summary['ID']}"))
        lines = []
        messages.append(lines)
        address = lambda a: f"{a['Name']} <{a['Address']}>"
        # Les destinataires triés : leur ordre suit celui d'une requête sans tri. Le texte sans ses fins
        # de ligne finales, que Swiftmailer ajoute en l'encodant ; un courriel en HTML, lu comme une page.
        # L'ancien joint l'archive, le nouveau donne un lien (dev/differences.md, « Ouverture des données ») : l'archive
        # du lien se lit comme une pièce jointe, et c'est son contenu qui se compare.
        link = EXPORT_LINK.search(m['Text'])
        text = EXPORT_LINK.sub(OLD_EXPORT_BODY, m['Text'])
        lines += [f"Sujet : {m['Subject']}", f"De : {address(m['From'])}",
                  'À : ' + ', '.join(sorted(map(address, m['To']))),
                  *(['Cc : ' + ', '.join(sorted(map(address, m['Cc'])))] if m.get('Cc') else []),
                  *text.rstrip().splitlines()]
        if link:
            lines += archive_lines('export.zip', 'application/zip', EXPORT_FILES(link.group(1)))
        if m['HTML']:
            lines += page_lines(MAILPIT, 200, {'Content-Type': 'text/html'}, m['HTML'].encode())[2:]
        for part in m['Attachments']:
            lines += archive_lines(part['FileName'], part['ContentType'], get(f"/api/v1/message/{summary['ID']}/part/{part['PartID']}"))
    return [line for lines in (messages if ordered else sorted(messages)) for line in lines]


NEW_URL = 'postgresql://bdoh@db:5432/{}?serverVersion=18&charset=utf8'
ENV_LOCAL = HERE.parent.parent / '.env.local'  # la base du nouveau BDOH, comme l'écrit use-base.sh


COVERAGE_SQL = OUT.parent / 'coverage' / 'sql'


def save_sql_coverage(base):
    """Ce que les fonctions plpgsql d'une base du nouveau ont exécuté, relevé pour dev/coverage/ avant que la base parte.
    Le profil est propre à la base, ne suit pas sa copie, et ne se lit qu'avec l'extension plpgsql_check, retirée
    aussitôt : le gabarit et les copies suivantes restent comme avant. Chaque ligne porte l'empreinte du texte de sa
    fonction : les numéros d'instruction ne valent que pour ce texte, et OTHU a d'autres versions de certaines."""
    def run(sql):
        return subprocess.run(['docker', 'exec', '-i', NEW_SERVER, 'psql', '-U', 'postgres', '-d', base, '-v', 'ON_ERROR_STOP=1',
                               '-Atq', '-F', '\t', '-c', sql], check=True, capture_output=True, text=True).stdout
    run('CREATE EXTENSION IF NOT EXISTS plpgsql_check')
    try:
        # Les fonctions nomment leurs tables sans le schéma : le relevé les compile avec le chemin du rôle bdoh
        rows = run("""SET search_path = bdoh, public;
                      SELECT p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')', s.stmtid, s.lineno, s.exec_stmts, s.stmtname,
                             md5(p.prosrc)
                        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang,
                             plpgsql_profiler_function_statements_tb(p.oid) s
                       WHERE n.nspname = 'bdoh' AND l.lanname = 'plpgsql'""")
    finally:
        run('DROP EXTENSION plpgsql_check')
    COVERAGE_SQL.mkdir(parents=True, exist_ok=True)
    (COVERAGE_SQL / f'{base}-{datetime.datetime.now():%Y%m%d%H%M%S%f}.tsv').write_text(rows)


def keep_sql_coverage(base):
    """Pendant une mesure de la couverture (BDOH_COVERAGE), le profil d'une base du nouveau qui va être détruite."""
    if os.environ.get('BDOH_COVERAGE') and not base.endswith('_old') and subprocess.run(
            ['docker', 'exec', NEW_SERVER, 'psql', '-U', 'postgres', '-Atqc', f"SELECT 1 FROM pg_database WHERE datname = '{base}'"],
            check=True, capture_output=True, text=True).stdout.strip():
        save_sql_coverage(base)


def copy_base(template, base):
    """Une copie fraîche d'une base, sur le nouveau serveur.

    Les connexions du dernier jour y sont reculées d'un jour : `pages` connecte ses comptes sur sa base même
    (bdoh_small), et « connexion récente » (`ACCOUNT_QUERIES`, moins d'une heure) ne doit dire que celles de la passe.
    Sans quoi une passe lancée moins d'une heure après `pages` voit ce champ basculer entre la photo de l'ancien et
    celle du nouveau (`accounts`, 19 novembre). L'ancien écrit cette date à l'heure de Paris, le nouveau en UTC : un
    jour couvre les deux.

    Une tâche en attente dans la base copiée, chaque copie la jouerait, l'ancien et le nouveau chacun à sa façon :
    trois exports laissés dans bdoh_small par un essai du site de développement, qui la lit, ont fait échouer
    `state` et `imports` (3 décembre)."""
    waiting = query(template, "SELECT count(*) FROM jms_jobs WHERE state IN ('new', 'pending', 'running')", NEW_SERVER)[0][0]
    if waiting != '0':
        sys.exit(f'La base {template} a {waiting} tâche(s) en attente, sans doute laissées par un essai du site de'
                 f' développement : les retirer de {template} (jms_jobs et jms_job_related_entities) avant la passe.')
    keep_sql_coverage(base)
    for sql in [f'DROP DATABASE IF EXISTS {base} WITH (FORCE)', f'CREATE DATABASE {base} TEMPLATE {template} OWNER bdoh']:
        subprocess.run(['docker', 'exec', NEW_SERVER, 'psql', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1',
                        '-qc', sql], check=True)
    query(base, """UPDATE utilisateur SET derniereconnection = derniereconnection - interval '1 day'
                    WHERE derniereconnection > now() - interval '1 day'""", NEW_SERVER)


def configure_old_17(text):
    """Écrit les paramètres de l'ancien code sur le nouveau serveur, vide son cache et recharge Apache. Sans ce
    rechargement, le cache d'opcodes de PHP 7.1 garde les fichiers de tous les caches vidés, et Apache finit par
    planter à chaque requête ou presque (une cinquantaine de vidages, en jouant toutes les fautes de mutants.py)."""
    OLD_17_PARAMETERS.write_text(text)
    for command in [['cache:clear', '--no-warmup'], ['cache:warmup']]:
        subprocess.run([*SIDES['reference-17'].console, *command, '--env=prod'], check=True, capture_output=True)
    subprocess.run(['docker', 'exec', 'bdoh-reference-app-17', 'apache2ctl', '-k', 'graceful'], check=True, capture_output=True)


@contextlib.contextmanager
def old_17_on(base, **params):
    """L'ancien code sur le nouveau serveur branché sur une base (et d'autres paramètres), le temps du bloc."""
    original = OLD_17_PARAMETERS.read_text()
    edited = original
    for key, value in {'database_name': base, **params}.items():
        edited = re.sub(rf'^(    {key}: *).*$', rf'\g<1>{value}', edited, flags=re.M)
    configure_old_17(edited)
    try:
        yield SIDES['reference-17'].console
    finally:
        configure_old_17(original)


@contextlib.contextmanager
def new_on(base, template, *env):
    """Le nouveau BDOH branché sur une base (et d'autres variables) le temps du bloc, ses pages par
    .env.local, sa console par l'environnement ; il lit ensuite de nouveau la base template."""
    ENV_LOCAL.write_text(f'DATABASE_URL="{NEW_URL.format(base)}"\n' + ''.join(f'{e}\n' for e in env))
    try:
        yield ['docker', 'exec', '-e', f'DATABASE_URL={NEW_URL.format(base)}',
               *[x for e in env for x in ('-e', e)], 'bdoh-app', 'php', 'bin/console']
    finally:
        ENV_LOCAL.write_text(f'DATABASE_URL="{NEW_URL.format(template)}"\n')


def drain(console, runner, base, jobs=1, rounds=30):
    """La file de tâches, jusqu'à ce qu'elle soit vide ; par défaut une tâche à la fois, parce que
    l'ordre où elles finissent décide de celui des tâches qu'elles créent."""
    for _ in range(rounds):
        if query(base, "SELECT count(*) FROM jms_jobs WHERE state IN ('new', 'pending', 'running')",
                 NEW_SERVER)[0][0] == '0':
            return
        subprocess.run([*console, runner, '--max-runtime=10', f'--max-concurrent-jobs={jobs}', '--env=prod'],
                       capture_output=True)


def state_lines(base, historique, tables=STATE_QUERIES):
    """L'état d'une copie, table par table ; les dates du moment sont normalisées : dans les arguments
    des taux de remplissage d'une chronique vide, et dans les descriptions de l'historique (« Créé le
    26/10/2026 13:18:50 UTC »), que les deux côtés écrivent à une seconde d'écart."""
    moment = moment_mask()
    offset = re.compile(r'(\dT\d\d:\d\d:\d\d|<maintenant>)[+-]\d\d:\d\d')
    # Le chemin de l'archive, qui n'existe que dans le nouveau (dev/differences.md, « Ouverture des données »)
    archive = re.compile(r'\\?"--write-to\\?",\s*\\?"[^"\\]*\\?",\s*')
    return {table: [archive.sub('', offset.sub(r'\1', moment.sub('<maintenant>', '\t'.join(row)))) if table == 'jms_jobs'
                    else moment.sub('<maintenant>', '\t'.join(row))
                    for row in query(base, STATE_QUERIES[table].format(historique=historique), NEW_SERVER)]
            for table in tables}


def inject_sql(base, path):
    """Une faute écrite en SQL, dans une copie : comme le ferait une migration fautive (mutants.py)."""
    subprocess.run(['docker', 'exec', '-i', NEW_SERVER, 'psql', '-U', 'bdoh', '-d', base, '-v', 'ON_ERROR_STOP=1', '-q'],
                   input=Path(path).read_text(), text=True, check=True, capture_output=True)


@contextlib.contextmanager
def refusing(base, operation, table, chronique):
    """Une écriture sur une chronique que la base refuse, le temps du bloc : la panne la plus simple à provoquer."""
    row = 'NEW' if operation == 'INSERT' else 'OLD'
    query(base, """CREATE FUNCTION essai_refus() RETURNS trigger LANGUAGE plpgsql AS
                   $$ BEGIN RAISE EXCEPTION 'refus de cet essai'; END $$""", NEW_SERVER)
    query(base, f"""CREATE TRIGGER essai_refus BEFORE {operation} ON {table} FOR EACH ROW
                    WHEN ({row}.chronique_id = {chronique}) EXECUTE FUNCTION essai_refus()""", NEW_SERVER)
    try:
        yield
    finally:
        query(base, f'DROP TRIGGER essai_refus ON {table}', NEW_SERVER)
        query(base, 'DROP FUNCTION essai_refus()', NEW_SERVER)


def failed_computation_checks(console, base, chronique, user):
    """Un calcul en échec laisse la chronique telle quelle, et sort sur son code (dev/differences.md, « Calcul
    en échec qui vide la chronique ») : une insertion refusée donne le code 16, un effacement refusé le 32.
    Un déclencheur fait échouer le calcul ; sans lui, le calcul rend de nouveau les mêmes mesures. Rien ne se
    lit des mesures qu'une empreinte."""
    def state():
        return [query(base, FINGERPRINTS['mesure'].replace('GROUP BY', f'WHERE chronique_id = {chronique} GROUP BY'), NEW_SERVER),
                query(base, f'SELECT nbmesures, datedebutmesures, datefinmesures FROM chronique WHERE id = {chronique}', NEW_SERVER)]

    def computed():
        return subprocess.run([*console, 'bdoh:compute:chronique', chronique, user, '--env=prod'], capture_output=True).returncode

    before, checks = state(), {}
    for name, operation, expected in [('insertion refusée', 'INSERT', 16), ('effacement refusé', 'DELETE', 32)]:
        with refusing(base, operation, 'mesure', chronique):
            code = computed()
        checks[f'nouveau seul : calcul en échec, {name}, chronique gardée'] = (
            ['conforme'] if code == expected and state() == before and before[0]
            else [f'code {code}, attendu {expected} ; chronique {"gardée" if state() == before else "changée"}'])
    code = computed()
    checks['nouveau seul : calcul refait après un échec, mêmes mesures'] = (
        ['conforme'] if code == 0 and state()[0] == before[0] else [f'code {code}'])
    return checks


def emptied_with_milliseconds_check(side, base, cid, page, manager, slug):
    """Vider l'intérieur d'une chronique met en lacune, même si sa dernière mesure a des millisecondes
    (dev/differences.md, « Vider une période, dernière mesure à millisecondes »)."""
    query(base, f"""UPDATE mesure SET date = date + interval '500 milliseconds' WHERE id =
                    (SELECT id FROM mesure WHERE chronique_id = {cid} ORDER BY date DESC LIMIT 1) RETURNING id""", NEW_SERVER)
    iso = """'YYYY-MM-DD"T"HH24:MI:SS"Z"'"""
    begin, end = query(base, f"""
        SELECT to_char(min(date), {iso}), to_char(max(date), {iso}) FROM (
            SELECT date FROM mesure WHERE chronique_id = {cid} ORDER BY date
            OFFSET (SELECT count(*) / 2 FROM mesure WHERE chronique_id = {cid}) LIMIT 5) t""", NEW_SERVER)[0]
    count = lambda: query(base, f'SELECT count(*) FROM mesure WHERE chronique_id = {cid}', NEW_SERVER)[0][0]
    before = count()
    status = Client(side, manager, slug).get(f'{page}/empty', urllib.parse.urlencode(
        {'beginDate': begin, 'endDate': end}).encode(), {'Referer': side.url + page})[0]
    gaps = query(base, f"""SELECT count(*) FROM mesure m JOIN qualite q ON q.id = m.qualite_id
                            WHERE m.chronique_id = {cid} AND q.type = 'gap'
                              AND m.date >= '{begin}' AND m.date <= '{end}'""", NEW_SERVER)[0][0]
    ok = status == 302 and count() == before and gaps != '0'
    return {'nouveau seul : vider une période, dernière mesure à millisecondes, en lacune':
            ['conforme'] if ok else [f'statut {status}, {before} mesures avant, {count()} après, {gaps} lacunes']}


def escaped_children_check(side, base):
    """Les filles d'une chronique, dans la bulle de "Vider une période", qui est en HTML (cut-modal.js) : leur nom,
    "station / chronique", s'y échappe, comme dans les trois fenêtres de l'administration (dev/local/security.md). Le
    code d'une fille reçoit une balise le temps du cas ; la bulle lit l'attribut data-content, que le gabarit échappe
    une première fois."""
    name = 'nouveau seul : vider une période, filles échappées dans la bulle'
    found = query(base, f"""
        SELECT c.slug, c.station, c.code, fille.id, fille.code, (
                 SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
                  WHERE r.valeur = 'gestionnaire' AND r.dtype = 'observatoire' AND o.slug = c.slug
                    AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1)
          FROM ({CHRONIQUES}) c JOIN transformation t ON t.entree_id = c.id JOIN chronique fille ON fille.id = t.sortie_id
          JOIN chronique mere ON mere.id = c.id
         WHERE c.dtype = 'continue' AND mere.nbmesures > 0 ORDER BY c.id LIMIT 1""", NEW_SERVER)
    # (une mère sans mesure n'a pas la fenêtre « Vider une période » : Modal/cut.html.twig)
    if not found or not found[0][5]:
        return {name: [NO_CASE]}
    slug, station, code, child, child_code, manager = found[0]
    query(base, f"UPDATE chronique SET code = code || '<b>X</b>' WHERE id = {child} RETURNING id", NEW_SERVER)
    try:
        body = Client(side, manager, slug).get(f'/{slug}/{station}/{code}')[2].decode('utf-8', 'replace')
    finally:
        query(base, f"UPDATE chronique SET code = '{child_code}' WHERE id = {child} RETURNING id", NEW_SERVER)
    shown = [html.unescape(value) for value in re.findall(r'data-content="([^"]*)"', body) if child_code in html.unescape(value)]
    ok = shown and all(f'{child_code}&lt;b&gt;X&lt;/b&gt;' in value and '<b>X' not in value for value in shown)
    return {name: ['conforme'] if ok else [f'non conforme : {shown[:2] or "bulle absente"}']}


def escaped_transformation_check(side, base):
    """Le nom de la chronique calculée, que la page de la transformation insère en HTML après l'enregistrement
    (transformation/index.js) : échappé par le serveur (dev/local/security.md). Le code de la chronique reçoit une balise
    le temps du cas ; la transformation est enregistrée telle que la page la lit. Après la capture de l'état, qu'il ne
    touche donc pas (la tâche du calcul reste en file)."""
    name = 'nouveau seul : transformation enregistrée, nom échappé'
    found = query(base, f"""SELECT c.id, c.slug, c.code, (
                 SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
                  WHERE r.valeur = 'gestionnaire' AND r.dtype = 'observatoire' AND o.slug = c.slug AND u.roleadmin IS NULL
                    AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1)
          FROM ({CHRONIQUES}) c WHERE c.dtype = 'calculee' AND EXISTS (SELECT 1 FROM transformation t WHERE t.sortie_id = c.id)
         ORDER BY c.id LIMIT 1""", NEW_SERVER)
    if not found or not found[0][3]:
        return {name: [NO_CASE]}
    cid, slug, code, manager = found[0]
    client = Client(side, manager, slug)
    ajax = {'X-Requested-With': 'XMLHttpRequest'}
    current = json.loads(client.get(f'/{slug}/admin/get-chronique-calculee?id={cid}', None, ajax)[2])
    iso = lambda d: d.replace(' ', 'T') + '.000Z' if d else ''
    fields = {'chroniqueCalculee': cid, 'coefficient': current.get('coefficient') or '1',
              'genealogie': current.get('genealogie') or '', 'genealogieEn': current.get('genealogieEn') or ''}
    for block in ('Principale', 'Secondaire'):
        fields[f'selectChroniqueMere{block}'] = current.get(f'chroniqueMere{block}', '-1')
        fields[f'jeuBareme{block}'] = '|'.join(f"{b['id']}_{iso(b['begin'])}_{iso(b['end'])}" for b in current.get(f'baremes{block}', []))
        fields[f'delaiPropagation{block}'] = current.get(f'delaiPropagation{block}') or 0
        fields[f'valueLimits{block}'] = current.get(f'valueLimitPolicy{block}') or ''
        fields[f'limitPlaceholder{block}'] = current.get(f'valueLimitPlaceholder{block}') or ''
    query(base, f"UPDATE chronique SET code = code || '<b>X</b>' WHERE id = {cid} RETURNING id", NEW_SERVER)
    try:
        status, _, body = client.get(f'/{slug}/admin/transformation/save', urllib.parse.urlencode(fields).encode(), ajax)
    finally:
        query(base, f"UPDATE chronique SET code = '{code}' WHERE id = {cid} RETURNING id", NEW_SERVER)
    try:
        submitted = json.loads(body).get('submitted', {})
    except ValueError:
        submitted = {}
    ok = status == 200 and f'{code}&lt;b&gt;X&lt;/b&gt;' in submitted.get('chroniqueName', '') and '<b>X' not in json.dumps(submitted)
    return {name: ['conforme'] if ok else [f'non conforme : statut {status}, {submitted or body[:200]}']}


def usage_checks(side, console, base):
    """Les statistiques d'usage (Lou, 2026-11-12 et 16 ; dev/plans/2026-11-16_reopening.md, point 6), que seul le nouveau
    a. Le compteur des consultations, selon les règles de COUNTER : la page d'une chronique ouverte compte une fois par
    visiteur et par heure (la même deux fois : une seule), un robot ne compte pas, un outil de chercheur (curl) compte,
    un refus (chronique réservée) ne compte pas. La page d'une chronique dit ses consultations, et ses téléchargements
    tirés de l'historique. La page des statistiques : refusée sans droit, pour un gestionnaire le tableau par année et ses
    CSV, dont les chiffres de l'année se comparent à des comptes faits à part."""
    name = 'nouveau seul : statistiques'
    # Les sessions du compteur survivent d'une passe à l'autre, sur la même chronique : vidées, pour qu'une passe rejouée
    # dans la même heure compte de nouveau
    subprocess.run([*console, 'cache:pool:clear', 'cache.series_views', '--env=prod'], check=True, capture_output=True)
    visible = query(base, f"""SELECT c.id, c.slug, c.station, c.code FROM ({CHRONIQUES}) c WHERE c.estvisible AND c.dtype = 'continue'
                              ORDER BY c.id LIMIT 1""", NEW_SERVER)
    hidden = query(base, f"""SELECT c.slug, c.station, c.code FROM ({CHRONIQUES}) c WHERE NOT c.estvisible ORDER BY c.id LIMIT 1""", NEW_SERVER)
    if not visible:
        return {name: [NO_CASE]}
    cid, slug, station, code = visible[0]
    page = f'/{slug}/{station}/{code}'
    views = lambda: int(query(base, f'SELECT coalesce(sum(views), 0) FROM series_views WHERE chronique_id = {cid}', NEW_SERVER)[0][0])
    browser = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'}
    problems = []
    guest = Client(side, None, slug)
    before = views()
    status, _, body = guest.get(page, None, browser)
    counted = views()
    guest.get(page, None, browser)
    again = views()
    guest.get(page, None, {'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'})
    robot = views()
    guest.get(page, None, {'User-Agent': 'curl/8.5.0'})
    tool = views()
    if (status, counted - before, again - counted, robot - again, tool - robot) != (200, 1, 0, 0, 1):
        problems.append(f'compteur : statut {status}, +{counted - before} puis +{again - counted} (la même heure), '
                        f'+{robot - again} (robot), +{tool - robot} (curl) ; attendu 200, +1, +0, +0, +1')
    if hidden:
        hslug, hstation, hcode = hidden[0]
        refused = query(base, 'SELECT coalesce(sum(views), 0) FROM series_views', NEW_SERVER)[0][0]
        guest.get(f'/{hslug}/{hstation}/{hcode}', None, browser)
        if query(base, 'SELECT coalesce(sum(views), 0) FROM series_views', NEW_SERVER)[0][0] != refused:
            problems.append('compteur : une chronique réservée refusée a compté')
    # La page dit ses chiffres : ceux de la base
    downloads = query(base, f"SELECT count(*) FROM historique WHERE dtype = 'donneesExport' AND chronique_id = {cid}", NEW_SERVER)[0][0]
    shown = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', guest.get(page, None, browser)[2].decode('utf-8', 'replace'))).split())
    # La boîte « Métriques » (Lou, 2026-11-23) : chaque chiffre avec sa date de départ, le compteur n'étant plus vide
    number = lambda n: format(int(n), ',').replace(',', ' ')
    for wanted in (rf'Métriques {number(tool)} consultations? depuis le \d\d/\d\d/\d{{4}} ',
                   rf'{number(downloads)} téléchargements? depuis \d{{4}} '):
        if not re.search(wanted, shown):
            problems.append(f'page de la chronique : "{wanted}" absent')
    # La page des statistiques
    if Client(side, None, slug).get(f'/{slug}/statistics')[0] not in (302, 401, 403):
        problems.append('statistiques : ouvertes sans compte')
    stranger = query(base, """SELECT u.email FROM utilisateur u WHERE u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now())
                                AND NOT EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id) ORDER BY u.id LIMIT 1""", NEW_SERVER)
    if stranger and Client(side, stranger[0][0], slug).get(f'/{slug}/statistics')[0] != 403:
        problems.append('statistiques : ouvertes à un compte sans droit')
    manager = query(base, f"""SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
                               WHERE r.valeur = 'gestionnaire' AND r.dtype = 'observatoire' AND o.slug = '{slug}' AND u.roleadmin IS NULL
                                 AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""", NEW_SERVER)
    if not manager:
        problems.append(f'statistiques : aucun gestionnaire de {slug}')
    else:
        client = Client(side, manager[0][0], slug)
        status, _, body = client.get(f'/{slug}/statistics')
        if status != 200 or b'statistics-years' not in body:
            problems.append(f'statistiques : statut {status} pour un gestionnaire')
        status, headers, body = client.get(f'/{slug}/statistics?csv=years')
        rows = [line.split(',') for line in body.decode('utf-8', 'replace').splitlines()]
        wanted_header = ['year', 'accounts_created', 'stations_created', 'series_created', 'imports', 'imported_values',
                         'checkpoint_imports', 'computations', 'downloads', 'downloaded_values', 'downloading_accounts',
                         'anonymous_requests', 'views']
        if status != 200 or not rows or rows[0] != wanted_header:
            problems.append(f'statistiques, CSV par année : statut {status}, en-tête {rows[:1]}')
        else:
            by_year = {row[0]: dict(zip(wanted_header, row)) for row in rows[1:]}
            # Des comptes faits à part, pour 2024 : les téléchargements et les valeurs importées de l'observatoire
            expected = query(base, f"""SELECT count(*) FILTER (WHERE dtype = 'donneesExport'),
                                              coalesce(sum(nombremesures) FILTER (WHERE dtype = 'donneesImport'), 0)
                                         FROM historique WHERE observatoire_id = (SELECT id FROM observatoire WHERE slug = '{slug}')
                                          AND date >= '2024-01-01' AND date < '2025-01-01'""", NEW_SERVER)[0]
            got = (by_year.get('2024', {}).get('downloads'), by_year.get('2024', {}).get('imported_values'))
            if got != tuple(expected):
                problems.append(f'statistiques, 2024 : {got}, dans la base {tuple(expected)}')
        status, _, body = client.get(f'/{slug}/statistics?csv=series')
        header = body.decode('utf-8', 'replace').splitlines()[:1]
        if status != 200 or header != ['observatory,station,series,year,imported_values,downloads,views']:
            problems.append(f'statistiques, CSV par chronique : statut {status}, en-tête {header}')
    return {name: problems or ['conforme']}


def open_data_checks(side, console, runner, base, checks):
    """L'ouverture des données (dev/decisions.md, « Ouverture des données ») : ce qui s'ouvre et ce qui reste fermé.
    Sur une copie à elle, avec Mailpit ; rien ne se lit des valeurs d'une chronique cachée, seulement des statuts.
    checks se remplit au fil de l'eau, pour qu'un arrêt ne perde pas les résultats précédents."""
    def check(name, ok, detail=''):
        checks[f'nouveau seul : ouverture, {name}'] = ['conforme' if ok else f'non conforme : {detail}']

    def chronique(where):
        return query(base, f"""SELECT c.id, c.slug, c.station, c.code FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
                                WHERE c.dtype = 'continue' AND ch.nbmesures > 0 AND {where} ORDER BY ch.nbmesures, c.id LIMIT 1""", NEW_SERVER)[0]

    visible, slug, station, code = chronique('c.estvisible')
    other = query(base, f"""SELECT c.id FROM ({CHRONIQUES}) c WHERE c.slug = '{slug}' AND c.estvisible AND c.id <> {visible}
                             AND c.dtype = 'continue' ORDER BY c.id LIMIT 1""", NEW_SERVER)[0][0]
    hidden, hidden_slug, hidden_station, hidden_code = chronique('NOT c.estvisible')
    role = lambda obs, value: query(base, f"""
        SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
         WHERE r.valeur = '{value}' AND r.dtype = 'observatoire' AND o.slug = '{obs}' AND (u.finacces IS NULL OR u.finacces > now())
         ORDER BY u.id LIMIT 1""", NEW_SERVER)[0][0]
    stranger = query(base, """SELECT u.email FROM utilisateur u WHERE u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now())
                                AND NOT EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id) ORDER BY u.id LIMIT 1""", NEW_SERVER)[0][0]
    manager = Client(side, role(hidden_slug, 'gestionnaire'), hidden_slug)
    jobs = lambda: query(base, 'SELECT count(*) FROM jms_jobs', NEW_SERVER)[0][0]
    form = {'beginDate': '1800-01-01T00:00:00Z', 'endDate': '2030-01-01T00:00:00Z', 'exportFormat': 'Bdoh', 'exportType': 'identical',
            'instantStep': '60', 'meanCumulStep': '7', 'timezone': '1'}

    def export(client, where, ids, **extra):
        return client.get(f'/{where}/mesure/export', urllib.parse.urlencode({**form, 'chroniques[]': ids, **extra}, doseq=True).encode(),
                          {'Referer': f'{side.url}/{where}/'})

    limiter = lambda: subprocess.run([*console, 'cache:pool:clear', 'cache.rate_limiter', '--env=prod'], check=True, capture_output=True)
    limiter()

    # La fenêtre d'export, ce que EXPORT_WIDGETS retire de la comparaison
    anonymous = Client(side, None, slug)
    status, _, body = anonymous.get(f'/{slug}/{station}/{code}')
    check('fenêtre d’export d’une chronique visible, sans compte, avec la licence',
          status == 200 and EXPORT_MARK in body and b'export-licence' in body and b'name="termsOfUses"' not in body and b'graph-export-button' in body, f'statut {status}')
    # Sans compte, la fenêtre dit ce qu'un compte apporte, mène à la connexion, et propose « Exporter et créer un
    # compte » (Lou, 2026-11-16 et 2026-12-03 ; dev/plans/2026-12-03_account-invitation.md)
    # « Se connecter » ramène à la chronique, la fenêtre rouverte (ReturnPath, Lou, 2026-12-12)
    # (Symfony laisse les barres en clair dans le paramètre : on compare le texte décodé)
    invited = lambda body: (b'class="export-invite' in body and b'name="account"' in body
                            and re.search(rf'href="/{slug}/login\?_target_path=/{slug}/[^"]*#export"',
                                          urllib.parse.unquote(body.decode('utf-8', 'replace'))) is not None)
    check('fenêtre d’export sans compte, ce qu’un compte apporte', invited(body))
    status, _, body = manager.get(f'/{hidden_slug}/{hidden_station}/{hidden_code}')
    check('fenêtre d’export d’une chronique cachée, avec le droit, avec ses conditions',
          status == 200 and b'name="termsOfUses"' in body and b'export-licence' not in body, f'statut {status}')
    check('fenêtre d’export avec un compte, sans invitation', b'export-invite' not in body and b'name="account"' not in body)
    check('page d’une chronique cachée, compte sans droit', Client(side, stranger, hidden_slug).get(f'/{hidden_slug}/{hidden_station}/{hidden_code}')[0] == 403)

    # Sans compte : une chronique visible, par son lien
    logged = lambda: query(base, "SELECT count(*) FROM historique WHERE auteur_id IS NULL AND dtype ILIKE '%export%'", NEW_SERVER)[0][0]
    logged_before = logged()
    status, headers, _ = export(anonymous, slug, visible)
    found = re.search(r'/mesure/export/(\d+)/([0-9a-f]{32})$', headers.get('Location', ''))
    check('chronique visible, demandée sans compte', status == 302 and found, f"statut {status}, {headers.get('Location')}")
    job, token = found.groups()
    page = f'/{slug}/mesure/export/{job}/{token}'
    status, headers, body = anonymous.get(page)
    # Elle se met à jour par un script, qui n'efface pas le formulaire d'inscription ; sans JavaScript, <noscript>
    # la recharge (dev/plans/2026-12-03_account-invitation.md)
    check('page de suivi, en attente, qui se met à jour', status == 200 and not headers.get('Refresh')
          and b'<noscript><meta http-equiv="refresh" content="10"></noscript>' in body and b'export-status.js' in body, f'statut {status}')
    # Sans compte, seule l'adresse de cette page mène à l'export, une heure après sa fin : elle le dit
    text = html.unescape(body.decode('utf-8', 'replace'))
    check('page de suivi, sans compte : y revenir par son adresse, une heure',
          'y revenir plus tard par son adresse' in text and 'une heure après la fin de l\'export' in text)
    check('page de suivi, sans compte : ce qu’un compte apporte, et son formulaire',
          b'class="export-invite"' in body and f'action="{page}/account"'.encode() in body
          and f'href="/{slug}/login?_target_path={page}"' in urllib.parse.unquote(body.decode('utf-8', 'replace')))
    check('archive pas encore prête', anonymous.get(f'{page}/file')[0] == 404)
    drain(console, runner, base)
    status, headers, body = anonymous.get(page)
    check('page de suivi, prête', status == 200 and not headers.get('Refresh') and f'{token}/file'.encode() in body, f'statut {status}')
    status, headers, archive = anonymous.get(f'{page}/file')
    # Le nom de l'archive dit ce qu'elle contient (dev/differences.md, « Le nom de l'archive d'un export »)
    # (forme du 16 novembre : champs séparés par « _ », valeurs en lettres, chiffres et « - », dates compactes)
    safe = lambda text: re.sub(r'[^A-Za-z0-9-]+', '-', text).strip('-')
    named = re.search(rf'filename="?BDOH-export_obs-{re.escape(safe(slug))}_sta-{re.escape(safe(station))}_chr-{re.escape(safe(code))}'
                      r'_type-[a-z]+(?:_step-[A-Za-z0-9]+)?_format-[a-z]+_period-\d{8}-\d{8}_on-\d{8}\.zip"?$',
                      headers.get('Content-Disposition', ''))
    check('archive sans compte, nommée selon son contenu', status == 200 and archive[:2] == b'PK' and named,
          f"statut {status}, {headers.get('Content-Disposition')}")
    names = lambda body: zipfile.ZipFile(io.BytesIO(body)).namelist()
    has = lambda body, text: any(text in name for name in names(body))
    check('chronique visible, Licence Ouverte française et anglaise, sans les conditions',
          has(archive, 'Licence-Ouverte-2.0-fr.pdf') and has(archive, 'Open-Licence-2.0-en.pdf') and not has(archive, 'Conditions'), str(names(archive)))
    check('export sans compte noté dans l’historique', int(logged()) > int(logged_before), f'{logged_before} puis {logged()}')

    # Sans compte, le lien vaut une heure après la fin de l'export, marqué à côté de l'archive (ExportFiles)
    exports_dir = Path(__file__).resolve().parents[2] / 'var' / 'exports'
    check('export sans compte, marqué', (exports_dir / f'{token}.anon').is_file())
    two_hours_ago = time.time() - 7200
    os.utime(exports_dir / f'{token}.zip', (two_hours_ago, two_hours_ago))
    status, _, body = anonymous.get(page)
    check('lien sans compte, échu une heure après la fin de l’export', status == 200
          and 'Ce lien a expiré' in html.unescape(body.decode('utf-8', 'replace')) and anonymous.get(f'{page}/file')[0] == 404)
    # L'archive reprend son heure : le prochain export la retirerait, et « lien échu », plus bas, la vieillit à son tour
    os.utime(exports_dir / f'{token}.zip')

    # « Créer un compte et exporter », en deux étapes (Lou, 2026-12-12) : la création du compte, l'export déjà parti,
    # puis la page de téléchargement, le compte avant l'export aux deux étapes, et aucun lien pour télécharger sans
    # compte à la première (Lou, 2026-12-14). Le compte créé, l'export le rejoint (son lien vaut 7 jours, ses lignes
    # d'historique prennent le compte, son lien part par courriel), et la page attend le code du courriel de
    # bienvenue ; le lien de ce courriel, dans ce navigateur, connecte, et la page mène alors à la seconde étape
    # (ExportController::signupAction, accountAction ; Security/EmailLogin.php)
    inbox = lambda: json.loads(urllib.request.urlopen(MAILPIT + '/api/v1/messages', timeout=60).read())['messages']
    visitor = Client(side, None, slug)
    status, headers, _ = export(visitor, slug, visible, account='1')
    found = re.search(r'/mesure/export/(\d+)/([0-9a-f]{32})/signup$', headers.get('Location', ''))
    check('« Créer un compte et exporter », vers la création du compte', status == 302 and found, f"statut {status}, {headers.get('Location')}")
    if found:
        job2, token2 = found.groups()
        page2 = f'/{slug}/mesure/export/{job2}/{token2}'
        _, _, body = visitor.get(page2 + '/signup')
        csrf = re.search(rb'name="irstea_bdohsecuritybundle_newutilisateurtype\[_token\]"[^>]*value="([^"]+)"', body)
        account_first = lambda body: -1 < body.find(b'class="export-side"') < body.find(b'class="export-card"')
        check('création du compte : le formulaire, le compte avant l’export, aucun téléchargement sans compte',
              csrf is not None and b'name="from" value="signup"' in body and f'href="{page2}"'.encode() not in body
              and account_first(body))
        field = lambda name: f'irstea_bdohsecuritybundle_newutilisateurtype[{name}]'
        address = f'attente-{job2}@compare.invalid'
        category = query(base, 'SELECT min(id) FROM categorie', NEW_SERVER)[0][0]
        status, headers, _ = visitor.get(f'{page2}/account', urllib.parse.urlencode({
            field('email'): address, field('prenom'): 'Camille', field('nom'): 'Attente', field('organisme'): 'Organisme essai',
            field('categorie'): category, field('_token'): csrf.group(1).decode() if csrf else '', 'from': 'signup'}).encode(),
            {'Referer': side.url + page2 + '/signup'})
        check('compte créé, la création du compte attend le code', status == 302 and headers.get('Location', '').endswith(page2 + '/signup')
              and b'name="code"' in visitor.get(page2 + '/signup')[2], f'statut {status}')
        # La tâche n'a pas encore tourné : le dernier courriel de l'adresse est celui de bienvenue, qui redonne l'export
        welcome = last_mail(address)
        check('courriel de bienvenue : le lien et le code, et la page de l’export',
              '/login/link?token=' in (welcome['HTML'] or '') and MAILED_CODE.search(html.unescape(welcome['HTML'] or ''))
              and page2 in (welcome['HTML'] or ''))
        check('export rattaché au compte, sa marque changée',
              (exports_dir / f'{token2}.owner').is_file() and not (exports_dir / f'{token2}.anon').is_file())
        status, _, _ = visitor.get(link_path(mailed_link(address)))
        status, headers, _ = visitor.get(page2 + '/signup')
        check('adresse confirmée par le lien : la seconde étape', status == 302 and headers.get('Location', '').endswith(f'{page2}?step=2'),
              f"statut {status}, {headers.get('Location')}")
        drain(console, runner, base)
        author = query(base, f"""SELECT DISTINCT coalesce(u.email, '') FROM historique h LEFT JOIN utilisateur u ON u.id = h.auteur_id
            JOIN jms_jobs j ON j.id = {job2} WHERE h.dtype = 'donneesExport'
             AND h.date BETWEEN j.startedat - interval '1 second' AND j.closedat + interval '1 second'""", NEW_SERVER)
        check('historique : l’export rattaché prend le compte', author == [[address]], str(author))
        check('lien de l’export rattaché, par courriel', any(m['To'][0]['Address'] == address and 'Export' in m['Subject'] for m in inbox()))
        body = visitor.get(page2 + '?step=2')[2]
        text = html.unescape(body.decode('utf-8', 'replace'))
        check('seconde étape : l’export du compte, lien de 7 jours, le compte avant l’export',
              'Exporté avec votre compte' in text and 'Ce lien reste valable 7 jours' in text and account_first(body))

    # « Exporter », puis « Se connecter » depuis la page de téléchargement : l'export demandé depuis ce navigateur rejoint
    # le compte ; ouvert par un autre navigateur connecté, son lien ne le rejoint pas (ExportController::claimIfMine)
    walker = Client(side, None, slug)
    status, headers, _ = export(walker, slug, visible)
    found = re.search(r'/mesure/export/(\d+)/([0-9a-f]{32})$', headers.get('Location', ''))
    if found:
        job3, token3 = found.groups()
        page3 = f'/{slug}/mesure/export/{job3}/{token3}'
        someone = Client(side, role(slug, 'gestionnaire'), slug)
        someone.get(page3)
        check('lien d’un export ouvert par un autre compte : rien de rattaché', (exports_dir / f'{token3}.anon').is_file())
        csrf3 = re.search(rb'name="_csrf_token" value="([^"]+)"', walker.get(f'/{slug}/login?_target_path={page3}')[2])
        member = role(slug, 'gestionnaire')
        walker.get(f'/{slug}/login', urllib.parse.urlencode({'email': member, '_target_path': page3,
                                                              '_csrf_token': csrf3.group(1).decode() if csrf3 else ''}).encode())
        status, headers, _ = send_code(walker, slug, mailed_code(member), f'/{slug}/login')
        check('connexion depuis la page de téléchargement : retour à elle', status == 302 and headers.get('Location', '').endswith(page3),
              f"statut {status}, {headers.get('Location')}")
        text = html.unescape(walker.get(page3)[2].decode('utf-8', 'replace'))
        check('export demandé depuis ce navigateur : rattaché au compte qui s’y connecte',
              (exports_dir / f'{token3}.owner').is_file() and 'Exporté avec votre compte' in text)
        drain(console, runner, base)
    limiter()

    # Le même fichier qu'avec un compte, dont le lien arrive par courriel
    mails = lambda: json.loads(urllib.request.urlopen(MAILPIT + '/api/v1/messages', timeout=60).read())['messages']
    last_link = lambda: re.search(r'(/[\w-]+/mesure/export/\d+/[0-9a-f]{32}/file)', json.loads(urllib.request.urlopen(
        f"{MAILPIT}/api/v1/message/{mails()[0]['ID']}", timeout=60).read())['Text'])
    owner = Client(side, role(slug, 'gestionnaire'), slug)
    before = len(mails())
    export(owner, slug, visible)
    drain(console, runner, base)
    check('courriel d’un export avec compte, sans pièce jointe', len(mails()) == before + 1 and not mails()[0]['Attachments'],
          f'{before} courriels, puis {len(mails())}')
    # L'historique : l'export sans compte s'y lit « Sans compte », et non « Utilisateur supprimé depuis » ; celui du
    # compte porte son nom (dev/differences.md, « Ouverture des données »). Un export est dans trois onglets : tout, les
    # données et les exports, chacun lu par sa propre requête (HistoriqueController, $entitySuffixes)
    status, _, body = owner.get(f'/{slug}/historique/recent')
    log = html.unescape(body.decode('utf-8', 'replace'))
    without, deleted = len(re.findall(r'<td data-search="Sans compte">\s*Sans compte\s*</td>', log)), log.count('Utilisateur supprimé depuis')
    check('historique : un export sans compte se lit « Sans compte »', status == 200 and without == 3 and deleted == 0,
          f'statut {status}, {without} fois « Sans compte », {deleted} fois « Utilisateur supprimé depuis »')
    link = last_link()
    same = link and owner.get(link.group(1))[2]
    check('même archive avec ou sans compte', link and archive_lines('', '', same) == archive_lines('', '', archive))
    check('lien d’une chronique visible, ouvert à tous', link and Client(side, None, slug).get(link.group(1))[0] == 200)

    # Une chronique cachée reste fermée
    before = jobs()
    check('chronique cachée, sans compte', export(Client(side, None, hidden_slug), hidden_slug, hidden, termsOfUses='1')[0] == 403)
    check('chronique cachée, compte sans droit', export(Client(side, stranger, hidden_slug), hidden_slug, hidden, termsOfUses='1')[0] == 403)
    mixed = query(base, f"""SELECT c.id FROM ({CHRONIQUES}) c WHERE c.estvisible AND c.slug = '{hidden_slug}' AND c.dtype = 'continue' ORDER BY c.id LIMIT 1""", NEW_SERVER)
    if mixed:
        check('demande mêlée, sans compte', export(Client(side, None, hidden_slug), hidden_slug, [mixed[0][0], hidden], termsOfUses='1')[0] == 403)
    check('aucune tâche pour ces demandes', jobs() == before, f'{before} puis {jobs()}')
    check('chronique cachée, conditions non cochées', export(manager, hidden_slug, hidden)[0] == 400)
    check('valeurs d’une chronique cachée, sans compte', Client(side, None, hidden_slug).get(
        f'/{hidden_slug}/chronique/{hidden}/measures?beginDate=2024-01-01T00:00:00Z&endDate=2024-02-01T00:00:00Z')[0] == 403)

    # L'archive d'une chronique cachée redemande son droit à qui ouvre le lien
    export(manager, hidden_slug, hidden, termsOfUses='1')
    drain(console, runner, base)
    link = last_link()
    if link:
        path = link.group(1)
        status, headers, _ = Client(side, None, hidden_slug).get(path)
        check('archive d’une chronique cachée, sans compte', status == 302 and 'login' in headers.get('Location', ''), f'statut {status}')
        check('archive d’une chronique cachée, compte sans droit', Client(side, stranger, hidden_slug).get(path)[0] == 403)
        status, _, hidden_archive = manager.get(path)
        check('archive d’une chronique cachée, avec le droit', status == 200, f'statut {status}')
        check('chronique cachée, les conditions, sans la Licence Ouverte',
              status == 200 and has(hidden_archive, 'Conditions') and not has(hidden_archive, 'Licence') and not has(hidden_archive, 'Open-Licence'))
        if mixed:
            export(manager, hidden_slug, [mixed[0][0], hidden], termsOfUses='1')
            drain(console, runner, base)
            status, _, both = manager.get(last_link().group(1))
            check('archive mêlée, les trois fichiers et la liste', status == 200 and has(both, 'Licence-Ouverte') and has(both, 'Open-Licence')
                  and has(both, 'Conditions') and has(both, 'Licences.txt'))
        # Sa chronique a disparu entre-temps : le lien reste fermé
        hidden_job = re.search(r'/export/(\d+)/', path).group(1)
        query(base, f"""UPDATE jms_jobs SET args = regexp_replace(args::text, '\\m{hidden}\\M', '999999999')::json WHERE id = {hidden_job} RETURNING id""", NEW_SERVER)
        status = Client(side, None, hidden_slug).get(path)[0]
        check('archive d’une chronique supprimée, sans compte', status == 302, f'statut {status}')
    else:
        check('lien de l’archive d’une chronique cachée', False, 'pas de lien')

    # Un jeton faux
    check('jeton inconnu', anonymous.get(f'/{slug}/mesure/export/{job}/{"0" * 32}')[0] == 404
          and anonymous.get(f'/{slug}/mesure/export/{job}/{"0" * 32}/file')[0] == 404)

    # Les points de contrôle d'une chronique visible, comme avec un droit
    pointed = query(base, f"""SELECT c.id, c.slug FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
        WHERE c.estvisible AND EXISTS (SELECT 1 FROM pointcontrole p WHERE p.chronique_id = c.id) ORDER BY ch.nbmesures, c.id LIMIT 1""", NEW_SERVER)[0]
    measures = f'/{pointed[1]}/chronique/{pointed[0]}/measures?beginDate=1800-01-01T00:00:00Z&endDate=2030-01-01T00:00:00Z'
    without, with_right = Client(side, None, pointed[1]).get(measures), Client(side, role(pointed[1], 'gestionnaire'), pointed[1]).get(measures)
    check('points de contrôle d’une chronique visible, comme avec un droit',
          without[0] == 200 and without[2] == with_right[2] and b'controlPoints' in without[2], f'statut {without[0]}')

    # Un lien échu : le prochain export retire l'archive
    stale = HERE.parent.parent / 'var' / 'exports' / f'{token}.zip'
    moment = time.time() - 8 * 86400
    os.utime(stale, (moment, moment))
    status, _, body = anonymous.get(page)
    check('lien échu, avant même le prochain export', status == 200 and 'expiré'.encode() in body and anonymous.get(f'{page}/file')[0] == 404, f'statut {status}')
    export(anonymous, slug, visible)
    drain(console, runner, base)
    check('archive échue retirée par le prochain export', not stale.exists())

    # La place est comptée : au-delà, les plus anciennes partent, même avant leur terme
    kept = sorted((HERE.parent.parent / 'var' / 'exports').glob('*.zip'))
    tight = [*console[:2], '-e', 'EXPORTS_MAX_BYTES=1', *console[2:]]
    export(anonymous, slug, visible)
    drain(tight, runner, base)
    check('place dépassée, les archives les plus anciennes retirées', kept and not any(path.exists() for path in kept), f'{len(kept)} archives avant')

    # Une archive qui ne s'écrit pas fait échouer la commande, et --send-to ne va pas sans tâche
    period = ['2024-01-01T00:00:00+00:00', '2024-02-01T00:00:00+00:00']
    done = subprocess.run([*console, 'bdoh:export:identical', *period, visible, '--write-to', '/dossier-absent/essai.zip', '--env=prod'], capture_output=True)
    check('archive impossible à écrire, commande en échec', done.returncode != 0, f'code {done.returncode}')
    done = subprocess.run([*console, 'bdoh:export:identical', *period, visible, '--write-to', '/tmp/essai.zip', '--send-to', role(slug, 'gestionnaire'), '--env=prod'], capture_output=True)
    check('--send-to sans tâche, refusé', done.returncode != 0, f'code {done.returncode}')

    # Le volume d'une demande, en valeurs écrites, et ses deux seuils (dev/differences.md, « Le volume d'un export ») :
    # au-delà du premier, un compte est demandé ; au-delà du second, la demande est refusée même avec un compte. Une
    # chronique seule n'est plus exemptée, et les valeurs calculées (moyenne, cumul) ont des seuils cinquante fois plus
    # bas. La chronique reçoit 5 000 100 mesures à partir de 1800 : plus de 5 millions de mesures à l'identique, et
    # 225 ans de pas pour une moyenne.
    subprocess.run(['docker', 'exec', '-i', NEW_SERVER, 'psql', '-U', 'bdoh', '-d', base, '-v', 'ON_ERROR_STOP=1', '-q'], check=True, capture_output=True, text=True, input=f"""
        INSERT INTO mesure (id, chronique_id, qualite_id, date, valeur, estcalculee)
        SELECT nextval('mesure_id_seq'), {visible}, (SELECT qualite_id FROM mesure WHERE chronique_id = {visible} LIMIT 1),
               timestamp '1800-01-01' + n * interval '1 minute', 1, false FROM generate_series(1, 5000100) n;
        UPDATE chronique SET nbmesures = nbmesures + 5000100, datedebutmesures = '1800-01-01 00:01:00' WHERE id = {visible};""")
    limiter()

    def asked(name, client, ids, accepted, said=(), **extra):
        """Une demande d'export : acceptée, elle ajoute une tâche ; refusée, aucune, et le message dit le volume et le seuil."""
        before = int(jobs())
        status, headers, _ = export(client, slug, ids, **extra)
        queued = int(jobs()) - before
        notices = re.search(r'data-notices="([^"]*)"', client.get(f'/{slug}/')[2].decode('utf-8', 'replace'))
        shown = json.loads(html.unescape(notices.group(1))) if notices else []  # une liste vide sans message
        message = ' '.join(shown.get('error', [])) if isinstance(shown, dict) else ''
        ok = status == 302 and queued == (1 if accepted else 0) and all(text in message for text in said)
        check(name, ok, f'statut {status}, {queued} tâche de plus, message : {message[:160]}')

    anonymous = Client(side, None, slug)
    asked('à l’identique, deux chroniques au-delà du premier seuil, refusé sans compte', anonymous, [visible, other], False,
          ('sans compte, la limite est de 5 000 000',))
    asked('à l’identique, une chronique seule au-delà du premier seuil, refusée sans compte', anonymous, visible, False,
          ('sans compte, la limite est de 5 000 000',))
    asked('la même, sur une période sous le seuil, acceptée sans compte', anonymous, visible, True, beginDate='2024-01-01T00:00:00Z')
    asked('à l’identique, au-delà du premier seuil, accepté avec un compte', owner, [visible, other], True, termsOfUses='1')
    # Valeurs interpolées : tous les pas de la période demandée, soit 6 millions à 20 minutes, 121 millions à la minute
    asked('valeurs interpolées, une chronique seule au-delà du premier seuil, refusée sans compte', anonymous, visible, False,
          ('6 048 433 valeurs', 'sans compte, la limite est de 5 000 000'), exportType='instantaneous', instantStep='20')
    asked('valeurs interpolées, au-delà du premier seuil, acceptées avec un compte', owner, visible, True,
          exportType='instantaneous', instantStep='20')
    asked('valeurs interpolées, au-delà du second seuil, refusées avec un compte', owner, visible, False,
          ('120 968 641 valeurs', 'la limite est de 50 000 000 par demande'), exportType='instantaneous', instantStep='1')
    asked('valeurs interpolées, au-delà du second seuil, refusées sans compte', anonymous, visible, False,
          ('la limite est de 50 000 000 par demande',), exportType='instantaneous', instantStep='1')
    # Moyennes et cumuls : les pas de la période où la chronique a des mesures (1800 à 2024), comptés par
    # approxsecondes ; 6 heures, 1 heure, 1 jour, 1 événement (pasechantillonnage 6, 5, 7, 10)
    asked('moyenne, au-delà du premier seuil des valeurs calculées, refusée sans compte', anonymous, visible, False,
          ('valeurs calculées', 'sans compte, la limite est de 100 000'), exportType='mean', meanCumulStep='6')
    asked('moyenne, au-delà du premier seuil, acceptée avec un compte', owner, visible, True, exportType='mean', meanCumulStep='6')
    asked('cumul, au-delà du second seuil des valeurs calculées, refusé avec un compte', owner, visible, False,
          ('valeurs calculées', 'la limite est de 1 200 000 par demande'), exportType='cumulative', meanCumulStep='5')
    # La limite de l'ancien, qui doit passer avec un compte (dev/decisions.md, "Ouverture des données") : au pas de
    # 5 minutes (pasechantillonnage 1), un peu moins de 11 ans, moment tronquant l'écart à l'année entière
    old_limit = dict(exportType='mean', meanCumulStep='1', beginDate='2013-01-01T00:00:00Z', endDate='2023-12-31T23:55:00Z')
    asked('moyenne au pas de 5 minutes sur 11 ans moins 5 minutes, la limite de l’ancien, acceptée avec un compte', owner, visible, True,
          **old_limit)
    asked('la même, refusée sans compte', anonymous, visible, False, ('1 156 896 valeurs', 'sans compte, la limite est de 100 000'),
          **old_limit)
    asked('moyenne journalière, sous le premier seuil, acceptée sans compte', anonymous, visible, True, exportType='mean', meanCumulStep='7')
    asked('moyenne d’un événement, une seule valeur, acceptée sans compte', anonymous, visible, True, exportType='mean', meanCumulStep='10')
    status = export(anonymous, slug, visible, exportType='mean', meanCumulStep='')[0]
    check('moyenne sans pas de temps, refusée', status == 400, f'statut {status}')

    # La limite de fréquence, par adresse IP et sans compte (sur 2024 : toute la chronique passe désormais le premier seuil)
    limiter()
    before = jobs()
    for _ in range(21):
        export(Client(side, None, slug), slug, visible, beginDate='2024-01-01T00:00:00Z')
    check('limite de fréquence sans compte', int(jobs()) == int(before) + 20, f'{before} tâches puis {jobs()}')

    # La file chargée : les 6 demandes acceptées du volume et ces 20-là font 26 tâches en attente, sur 30 admises sans compte
    limiter()
    before = jobs()
    for _ in range(10):
        export(Client(side, None, slug), slug, visible, beginDate='2024-01-01T00:00:00Z')
    waiting = query(base, "SELECT count(*) FROM jms_jobs WHERE queue = 'job_queue_export' AND state IN ('new', 'pending')", NEW_SERVER)[0][0]
    check('file chargée, refusé sans compte', waiting == '30', f'{waiting} en attente')
    limiter()


def run_state(args):
    template = args.base
    historique = query(template, 'SELECT coalesce(max(id), 0) FROM historique', NEW_SERVER)[0][0]
    commands = state_commands(template)
    # La chaîne de calcul, s'il y en a une : le calcul en échec et le jeu inventé la prennent
    chain = next((c[1:3] for c in commands if c[0] == 'bdoh:compute:chronique' and '--propagate' in c), None)
    email = query(template, "SELECT email FROM utilisateur WHERE roleadmin = 'FCT' ORDER BY id LIMIT 1", NEW_SERVER)[0][0]
    cid, slug, station, code = query(template, f"""
        SELECT c.id, c.slug, c.station, c.code FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
         WHERE c.dtype = 'continue' AND ch.nbmesures > 0 ORDER BY c.id LIMIT 1""", NEW_SERVER)[0]
    # Vider des mesures revient aux gestionnaires de l'observatoire (BdohRightVoter::canRemoveData)
    manager = query(template, f"""
        SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
          JOIN observatoire o ON o.id = r.observatoire_id
         WHERE r.valeur = 'gestionnaire' AND o.slug = '{slug}' AND (u.finacces IS NULL OR u.finacces > now())
         ORDER BY u.id LIMIT 1""", NEW_SERVER)[0][0]
    # Un export en moyenne d'une chronique discontinue échoue des deux côtés : la tâche à relancer
    discontinues = query(template, f"""
        SELECT c.id, c.slug FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
         WHERE c.dtype = 'discontinue' AND ch.nbmesures > 0 ORDER BY c.id LIMIT 1""", NEW_SERVER)
    # Vider une période d'une chronique discontinue, du milieu d'une plage à celui d'une autre : les plages qui
    # chevauchent les bornes partent aussi (PlageRepository::emptyChroniquePeriode)
    cut = query(template, f"""
        WITH p AS (SELECT p.chronique_id, p.debut, p.fin, count(*) OVER w AS n, row_number() OVER (w ORDER BY p.debut) AS k
                     FROM plage p WHERE p.fin > p.debut WINDOW w AS (PARTITION BY p.chronique_id))
        SELECT c.slug, c.station, c.code,
               to_char(min(p.debut + (p.fin - p.debut) / 2) FILTER (WHERE p.k = p.n / 3 + 1), 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
               to_char(min(p.debut + (p.fin - p.debut) / 2) FILTER (WHERE p.k = 2 * p.n / 3 + 1), 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
               (SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id JOIN observatoire o ON o.id = r.observatoire_id
                 WHERE r.valeur = 'gestionnaire' AND o.slug = c.slug AND (u.finacces IS NULL OR u.finacces > now())
                 ORDER BY u.id LIMIT 1)
          FROM ({CHRONIQUES}) c JOIN p ON p.chronique_id = c.id
         WHERE c.dtype = 'discontinue' AND c.estvisible AND p.n >= 6
         GROUP BY c.id, c.slug, c.station, c.code ORDER BY c.id LIMIT 1""", NEW_SERVER)
    checks = {}
    try:
        lab = invented.choose(lambda sql: query(template, sql, NEW_SERVER)) if chain else None
    except RuntimeError:  # aucune chronique calculée ne prête sa structure au jeu inventé
        lab = None
    def play(side, console, runner, base):
        """Les calculs, les exports demandés par le formulaire, une tâche annulée, une semaine de
        mesures vidée avec propagation, une tâche relancée, la file jusqu'au bout, le jeu de calcul
        inventé ; rend ce que chaque étape a répondu, et ce que le jeu inventé a écrit."""
        log = []
        for command in commands:
            r = subprocess.run([*console, *command, '--env=prod'], capture_output=True, text=True)
            log += [' '.join(command), f'code de sortie {r.returncode}', *r.stdout.splitlines()]

        client = Client(side, email, slug)
        post = lambda path, fields: client.get(path, urllib.parse.urlencode(fields).encode(),
                                               {'Referer': f'{side.url}/{slug}/'})
        form = {'beginDate': '2024-01-01T00:00:00Z', 'endDate': '2024-02-01T00:00:00Z',
                'exportFormat': 'Bdoh', 'exportType': 'identical', 'instantStep': '60',
                'meanCumulStep': '7', 'timezone': '1', 'chroniques[]': cid, 'termsOfUses': '1'}
        exports = [(form, slug), (dict(form, exportType='mean'), slug), (dict(form, exportFormat='Qtvar'), slug)]
        for discontinue, discontinue_slug in discontinues:
            exports.insert(2, (dict(form, exportType='mean', **{'chroniques[]': discontinue}), discontinue_slug))
        for fields, where in exports:
            status, headers, _ = post(f'/{where}/mesure/export', fields)
            log.append(f"export {fields['exportFormat']} {fields['exportType']} : {status} "
                       f"{headers.get('Location', '').replace(side.url, '')}")
        if side.login_link:
            # Le format Vigilance, que rien ne sait écrire, ne part plus en tâche (dev/differences.md)
            jobs = lambda: query(base, 'SELECT count(*) FROM jms_jobs', NEW_SERVER)[0][0]
            before = jobs()
            post(f'/{slug}/mesure/export', dict(form, exportFormat='Vigilance'))
            checks['nouveau seul : format Vigilance refusé, aucune tâche'] = (
                ['conforme'] if jobs() == before else [f'{before} tâches avant, {jobs()} après'])
        last = query(base, "SELECT max(id) FROM jms_jobs", NEW_SERVER)[0][0]
        status, headers, _ = post(f'/{slug}/jobs/{last}', {'action': 'cancel'})
        log.append(f"annulation : {status} {headers.get('Location', '').replace(side.url, '')}")

        drain(console, runner, base)
        page = f'/{slug}/{station}/{code}'
        manager_client = Client(side, manager, slug)
        status, headers, _ = manager_client.get(f'{page}/empty', urllib.parse.urlencode(
            {'beginDate': '2024-01-05T00:00:00Z', 'endDate': '2024-01-12T00:00:00Z', 'propagate': 'propagate'}
        ).encode(), {'Referer': side.url + page})
        log.append(f"vider une période : {status} {headers.get('Location', '').replace(side.url, '')}")
        log += page_lines(side.url, *manager_client.get(page))  # avec le message qui le confirme
        for cut_slug, cut_station, cut_code, cut_begin, cut_end, cut_manager in cut:
            cut_page, cut_client = f'/{cut_slug}/{cut_station}/{cut_code}', Client(side, cut_manager, cut_slug)
            status, headers, _ = cut_client.get(f'{cut_page}/empty', urllib.parse.urlencode(
                {'beginDate': cut_begin, 'endDate': cut_end, 'propagate': 'propagate'}).encode(), {'Referer': side.url + cut_page})
            log.append(f"vider une période de plages : {status} {headers.get('Location', '').replace(side.url, '')}")
            log += page_lines(side.url, *cut_client.get(cut_page))
        failed = query(base, "SELECT min(id) FROM jms_jobs WHERE state = 'failed'", NEW_SERVER)[0][0]
        if failed:
            status, headers, _ = post(f'/{slug}/jobs/{failed}', {'action': 'retry'})
            log.append(f"relance : {status} {headers.get('Location', '').replace(side.url, '')}")
        else:
            log.append('relance : aucune tâche en échec')
        drain(console, runner, base)
        computed = invented.play(console, NEW_SERVER, base, lab, chain[1]) if lab else {}
        drain(console, runner, base)  # les taux de remplissage que ces calculs demandent
        return log, computed

    sides, computed = {}, {}
    for name, base in [('ancien', 'bdoh_state_old'), ('nouveau', 'bdoh_state_new')]:
        copy_base(template, base)
        urllib.request.urlopen(urllib.request.Request(MAILPIT + '/api/v1/messages', method='DELETE'), timeout=60)
        if name == 'ancien' or args.same:  # --same : l'ancien deux fois, ce qui mesure le bruit de l'outil
            with old_17_on(base, mailer_transport='smtp', mailer_host='mailpit', mailer_port='1025') as console:
                log, computed[name] = play(SIDES['reference-17'], console, 'jms-job-queue:run', base)
        else:
            if args.inject_sql:
                inject_sql(base, args.inject_sql)
            with new_on(base, template, 'MAILER_DSN=smtp://mailpit:1025') as console:
                log, computed[name] = play(SIDES['new'], console, 'bdoh:jobs:run', base)
        sides[name] = {'étapes': log, 'courriels': mail_lines(), **state_lines(base, historique),
                       'autres tables': other_tables_lines(base, STATE_QUERIES),
                       **{f'état après le calcul inventé, {step}': lines for step, lines in computed[name].items()}}
        if name == 'nouveau' and not args.same:
            with new_on(base, template) as console:
                if chain:
                    checks.update(failed_computation_checks(console, base, *chain))
                else:
                    checks['nouveau seul : calcul en échec'] = [NO_CASE]
                checks.update(emptied_with_milliseconds_check(SIDES['new'], base, cid, f'/{slug}/{station}/{code}', manager, slug))
                checks.update(escaped_children_check(SIDES['new'], base))
                checks.update(escaped_transformation_check(SIDES['new'], base))
                checks.update(usage_checks(SIDES['new'], console, base))
            # Sur une copie à elle : elle ajoute des tâches et des millions de mesures, que les pages de suivi comparées
            # plus bas ne doivent pas voir
            exports = HERE.parent.parent / 'var' / 'exports'
            hidden = query(template, f"""SELECT 1 FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
                                         WHERE NOT c.estvisible AND c.dtype = 'continue' AND ch.nbmesures > 0 LIMIT 1""", NEW_SERVER)
            if not hidden:
                checks['nouveau seul : ouverture'] = [NO_CASE]
            else:
                copy_base(template, 'bdoh_open_data')
            try:
                if not hidden:
                    raise LookupError
                with new_on('bdoh_open_data', template, 'MAILER_DSN=smtp://mailpit:1025') as console:
                    open_data_checks(SIDES['new'], console, 'bdoh:jobs:run', 'bdoh_open_data', checks)
            except LookupError:  # aucune chronique cachée : l'ouverture n'a rien à séparer
                pass
            except Exception as e:  # un arrêt ne doit pas perdre le rapport : il se lit comme un écart, l'endroit sur la sortie
                checks['nouveau seul : ouverture, arrêt du cas'] = [f'{type(e).__name__} : {str(e)[:200]}']
                traceback.print_exc()
            finally:
                # Rien ne reste d'une archive, dont une de chronique cachée
                for path in exports.glob('*.zip*'):
                    path.unlink()
                keep_sql_coverage('bdoh_open_data')
                subprocess.run(['docker', 'exec', NEW_SERVER, 'psql', '-U', 'postgres', '-qc', 'DROP DATABASE IF EXISTS bdoh_open_data WITH (FORCE)'], capture_output=True)

    report = Report('state')
    for part in sides['ancien']:
        report.add(part, sides['ancien'][part], sides['nouveau'][part])
    for part, lines in checks.items():
        report.add(part, ['conforme'], lines)
    # Le jeu inventé contre ses résultats écrits à la main, et contre PostgreSQL 11 (sans la ligne des dates,
    # que le PHP écrit) : au bit près, ces fonctions ne font passer aucun nombre par du texte
    if lab:
        for step, lines in invented.expected().items():
            report.add(f'état écrit à la main, {step}', lines, computed['nouveau'][step])
        for step, lines in invented.under_postgresql_11(CASES_SERVER, template, lab).items():
            report.add(f'état sous PostgreSQL 11 et 17, {step}', lines, [computed['nouveau'][step][0], *computed['nouveau'][step][2:]])
    else:
        report.add('jeu de calcul inventé', [NO_CASE], [NO_CASE])
    report.close()

    # Les mêmes dates dans les deux copies, pour en comparer les pages de suivi des tâches
    for base in ['bdoh_state_old', 'bdoh_state_new']:
        query(base, """
            UPDATE jms_jobs SET createdat = timestamp '2026-01-01' + id * interval '1 minute',
                   executeafter = timestamp '2026-01-01' + id * interval '1 minute',
                   startedat = CASE WHEN startedat IS NOT NULL THEN timestamp '2026-01-01' + id * interval '1 minute' END,
                   checkedat = CASE WHEN checkedat IS NOT NULL THEN timestamp '2026-01-01' + id * interval '1 minute' END,
                   closedat = CASE WHEN closedat IS NOT NULL THEN timestamp '2026-01-01' + id * interval '1 minute' END,
                   runtime = CASE WHEN runtime IS NOT NULL THEN 0 END""", NEW_SERVER)
    print(f'Les instances lisent de nouveau {template}. Les deux copies restent pour examen :'
          ' bdoh_state_old et bdoh_state_new ; pour comparer les pages des tâches, y brancher'
          ' reference-17 et new, puis :\n'
          '  dev/compare/compare.py pages --old reference-17 --new new --base bdoh_state_old'
          ' --server bdoh-db --only /jobs')

def queue_overlaps(base):
    """Les tâches d'une même file menées en même temps, ce qui ne doit jamais arriver, en lignes ; et le
    nombre de paires de tâches menées de front, sans quoi l'essai ne prouve rien."""
    overlaps = query(base, """
        SELECT a.queue, a.id, b.id FROM jms_jobs a JOIN jms_jobs b
          ON b.queue = a.queue AND b.id > a.id
         AND b.startedat < a.closedat AND a.startedat < b.closedat""", NEW_SERVER)
    parallel = query(base, """
        SELECT count(*) FROM jms_jobs a JOIN jms_jobs b ON b.id > a.id
         AND b.startedat < a.closedat AND a.startedat < b.closedat""", NEW_SERVER)[0][0]
    return [' '.join(row) for row in overlaps], int(parallel)


def run_queue(args):
    """L'essai de l'audit (constat 3) : trois recalculs rapprochés avec propagation, sur une
    chronique calculée, sur une chronique qui en dépend, puis de nouveau sur la première, menés par
    le nouvel exécuteur deux à la fois comme en production, puis l'un après l'autre, chacun sur sa
    copie de BASE. Attendu : le même état final, et jamais deux tâches d'une même file en même
    temps."""
    template = args.base
    first = lambda sql: query(template, sql, NEW_SERVER)[0]
    chains = query(template, """
        SELECT a.sortie_id, b.sortie_id FROM transformation a
          JOIN transformation b ON b.entree_id = a.sortie_id
          JOIN transformation c ON c.entree_id = b.sortie_id
          JOIN chronique e ON e.id = a.entree_id
         WHERE e.nbmesures > 0 ORDER BY a.sortie_id, b.sortie_id LIMIT 1""", NEW_SERVER)
    if not chains:  # aucune chronique calculée (OTHU) : l'essai n'a rien à mener
        report = Report('queue')
        report.add('recalculs rapprochés, deux à la fois puis un à la fois', [NO_CASE], [NO_CASE])
        report.close()
        return
    parent, child = chains[0]
    user, = first("SELECT id FROM utilisateur WHERE roleadmin = 'FCT' ORDER BY id LIMIT 1")

    def enqueue(base, chronique):
        """Une tâche de recalcul, écrite comme JobManager::enqueueChronicleComputation l'écrit."""
        query(base, f"""
            WITH job AS (
                INSERT INTO jms_jobs (id, state, queue, priority, createdat, executeafter, command, args,
                                      maxruntime, maxretries)
                VALUES (nextval('jms_jobs_id_seq'), 'pending', 'job_queue_chronique_{chronique}', -5, now(),
                        now() - interval '1 second', 'bdoh:compute:chronique',
                        '["--propagate", "{chronique}", "{user}"]', 0, 0)
                RETURNING id)
            INSERT INTO jms_job_related_entities (job_id, related_class, related_id)
            SELECT job.id, x.class, x.id FROM job, (VALUES
                ('Irstea\\BdohDataBundle\\Entity\\ChroniqueCalculee', '{{"id":{chronique}}}'),
                ('Irstea\\BdohDataBundle\\Entity\\Observatoire', (
                    SELECT json_build_object('id', se.observatoire_id)::jsonb::text FROM chronique c
                      JOIN stations_sites ss ON ss.station_id = c.station_id
                      JOIN siteexperimental se ON se.id = ss.site_id WHERE c.id = {chronique} LIMIT 1))
            ) AS x(class, id)""", NEW_SERVER)

    sides, overlaps, parallel = {}, {}, {}
    for name, base, jobs in [('deux à la fois', 'bdoh_queue_parallel', 2), ('une à une', 'bdoh_queue_serial', 1)]:
        copy_base(template, base)
        for chronique in [parent, child, parent]:
            enqueue(base, chronique)
        console = ['docker', 'exec', '-e', f'DATABASE_URL={NEW_URL.format(base)}', 'bdoh-app', 'php', 'bin/console']
        drain(console, 'bdoh:jobs:run', base, jobs=jobs, rounds=60)
        sides[name] = state_lines(base, 0, ['chronique', 'mesure', 'tauxremplissage'])
        # Les tâches, sans leur ordre, qui dépend de celui où elles finissent
        mask = moment_mask()
        sides[name]['tâches'] = sorted(mask.sub('<maintenant>', ' '.join(row)) for row in query(base, """
            SELECT command, args::text, state, exitcode FROM jms_jobs""", NEW_SERVER))
        overlaps[name], parallel[name] = queue_overlaps(base)
        print(f'{name} : {len(sides[name]["tâches"])} tâches, {parallel[name]} paires menées en même temps,'
              f' {len(overlaps[name])} dans une même file')

    report = Report('queue', exact=True)  # le nouveau contre lui-même
    for part in sides['une à une']:
        report.add(part, sides['une à une'][part], sides['deux à la fois'][part])
    report.add('même file en même temps, deux à la fois', [], overlaps['deux à la fois'])
    report.add('tâches menées de front, deux à la fois', ['oui'], ['oui' if parallel['deux à la fois'] else 'non'])

    # Deux imports rapprochés, sur les deux chroniques mères d'une chronique calculée : chacun en
    # lance le recalcul par propagation. La file les mène deux à la fois après les deux imports, ou
    # une à une après chaque import.
    found = query(template, """
        SELECT t1.entree_id, t2.entree_id FROM transformation t1
          JOIN transformation t2 ON t2.sortie_id = t1.sortie_id AND t2.entree_id > t1.entree_id
          JOIN chronique a ON a.id = t1.entree_id JOIN chronique b ON b.id = t2.entree_id
         WHERE a.dtype = 'continue' AND b.dtype = 'continue'
           AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = a.id AND m.date >= '2024-01-01' AND m.date < '2024-01-15')
           AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = b.id AND m.date >= '2024-01-01' AND m.date < '2024-01-15')
         ORDER BY t1.sortie_id LIMIT 1""", NEW_SERVER)
    if found:
        imports = [bdoh_import(template, cid, 12) for cid in found[0]]
        manager = query(template, f"""
            SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
              JOIN observatoire o ON o.id = r.observatoire_id
             WHERE r.valeur = 'gestionnaire' AND o.slug = '{imports[0]['slug']}'
               AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""", NEW_SERVER)[0][0]
        sides = {}
        for name, base, jobs in [('imports, deux à la fois', 'bdoh_queue_parallel', 2),
                                 ('imports, une à une', 'bdoh_queue_serial', 1)]:
            copy_base(template, base)
            with new_on(base, template) as console:
                client = Client(SIDES['new'], manager, imports[0]['slug'])
                for case in imports:
                    import_steps(client, SIDES['new'].url, case)
                    if jobs == 1:
                        drain(console, 'bdoh:jobs:run', base, jobs=1, rounds=60)
                drain(console, 'bdoh:jobs:run', base, jobs=jobs, rounds=60)
            sides[name] = state_lines(base, 0, ['chronique', 'mesure', 'tauxremplissage'])
            sides[name]['tâches'] = sorted(
                re.sub(r'\d{4}-\d\d-\d\dT[\d:]+', '<date>', ' '.join(row)) for row in query(base, """
                    SELECT command, args::text, state, exitcode FROM jms_jobs""", NEW_SERVER))
            overlaps[name], parallel[name] = queue_overlaps(base)
            print(f'{name} : {len(sides[name]["tâches"])} tâches, {parallel[name]} paires menées en même temps,'
                  f' {len(overlaps[name])} dans une même file')
        for part in sides['imports, une à une']:
            report.add(f'imports, {part}', sides['imports, une à une'][part], sides['imports, deux à la fois'][part])
        report.add('même file en même temps, imports, deux à la fois', [], overlaps['imports, deux à la fois'])
    report.close()


def multipart(fields, files):
    """Le corps d'un formulaire multipart/form-data, et son type ; fields, un dictionnaire ou une liste
    de paires (un champ à plusieurs valeurs)."""
    boundary = '----bdoh-compare-' + hashlib.sha256(repr((fields, files)).encode()).hexdigest()[:16]
    parts = []
    for name, value in (fields.items() if isinstance(fields, dict) else fields):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for name, (filename, content) in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                     'Content-Type: text/plain\r\n\r\n'.encode() + content + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    return b''.join(parts), f'multipart/form-data; boundary={boundary}'


def zip_lines(body):
    """Une archive zip, fichier par fichier : le texte des fichiers texte, l'empreinte des autres."""
    lines = []
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for name in sorted(z.namelist()):
            content = z.read(name)
            # Le dossier de l'archive porte la date de l'export
            shown = re.sub(r'_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d/', '_<date>/', name)
            if name.endswith(('.txt', '.csv')):
                lines += [f'== {shown}', *content.decode('utf-8', 'replace').splitlines()]
            else:
                lines.append(f'== {shown} {hashlib.sha256(content).hexdigest()[:16]}')
    return lines


def step_lines(site, status, headers, body):
    """Une réponse d'étape d'import : du JSON dont les fragments HTML se lisent comme les pages ; une
    archive zip dépliée."""
    if body[:2] == b'PK':
        disposition = re.sub(r'\d{4}-?\d\d-?\d\d[_T -]?\d\d[-:h]?\d\d[-:]?\d\d', '<date>',
                             headers.get('Content-Disposition', ''))
        return [f'statut {status}', f"type {headers.get('Content-Type', '')}", f'fichier {disposition}',
                *zip_lines(body)]
    if not headers.get('Content-Type', '').startswith('application/json'):
        return page_lines(site, status, headers, body)
    lines = [f'statut {status}']
    for key, value in sorted(json.loads(body).items()):
        if isinstance(value, str) and '<' in value:
            fragment = page_lines(site, 200, {'Content-Type': 'text/html'}, value.encode())[2:]
            lines += [f'{key} :', *fragment]
        else:
            lines.append(f'{key} : {json.dumps(value, ensure_ascii=False, sort_keys=True)}')
    return [line.replace(site, '<site>') for line in lines]


def import_steps(client, site, case, after_upload=None):
    """Un import de mesures par ses étapes, comme le JavaScript les envoie ; rend les réponses. after_upload se
    joue entre le téléversement et la lecture du fichier."""
    slug = case['slug']
    ajax = {'X-Requested-With': 'XMLHttpRequest'}
    post = lambda step, fields: client.get(f'/{slug}/admin/mesure/import/{step}',
                                           urllib.parse.urlencode(fields).encode(), ajax)
    read = lambda response: json.loads(response[2]) if response[0] == 200 else {}
    log = []
    files = {'file': (case.get('filename', 'import.txt'), case['content'])} if case['content'] is not None else {}
    body, kind = multipart({'file-format': case['format']}, files)
    response = client.get(f'/{slug}/admin/mesure/import/step2', body, {**ajax, 'Content-Type': kind})
    log += ['== étape 2', *step_lines(site, *response)]
    data = read(response)
    if after_upload:
        after_upload()
    if data.get('action') == 'step2.askStation':
        response = post('step2/next', {'station': case['station']})
        log += ['== station', *step_lines(site, *response)]
        data = read(response)
    if data.get('action') == 'step2':
        # Les chroniques lues dans l'en-tête, gardées toutes, comme le fait le JavaScript ; sinon
        # celle du cas, choisie dans la liste proposée.
        chroniques = re.findall(r'<li name="([^"]+)"', data['view']) or [case['chronique']]
        fields = {'timezone': case.get('timezone', ''), **{f'chroniques[{i}]': c for i, c in enumerate(chroniques)}}
        response = post('step3', fields)
        log += ['== étape 3', *step_lines(site, *response)]
        data = read(response)
    if data.get('action') == 'step3':
        types = case.get('types') or {case['cid']: case['type']}
        response = post('step4', {**{f'importTypes[{c}]': kind for c, kind in types.items()}, 'propagate': 'propagate'})
        log += ['== étape 4', *step_lines(site, *response)]
    return log


def bdoh_import(base, cid, months, import_type='keepExisting'):
    """Un import au format BDOH sur la chronique cid : ses mesures de deux semaines de janvier 2024,
    décalées de months mois."""
    slug, station, code, unite = query(base, f"""
        SELECT c.slug, c.station, c.code, u.libelle FROM ({CHRONIQUES}) c
          JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id WHERE c.id = {cid}""", NEW_SERVER)[0]
    rows = query(base, f"""
        SELECT to_char(m.date + interval '1 hour' + interval '{months} month', 'DD/MM/YYYY HH24:MI:SS'),
               coalesce(m.valeur::text, '-9999'), q.code
          FROM mesure m JOIN qualite q ON q.id = m.qualite_id
         WHERE m.chronique_id = {cid} AND m.date >= '2024-01-01' AND m.date < '2024-01-15'
         ORDER BY m.date""", NEW_SERVER)
    lines = ['Station;Fuseau;Chronique;Unite', f'{station};UTC+01;{code};{unite}', 'DateHeure;Valeur;Qualite',
             *[';'.join(r) for r in rows]]
    return {'name': f'chronique {cid}', 'format': 'Bdoh', 'content': ('\n'.join(lines) + '\n').encode(),
            'type': import_type, 'cid': cid, 'slug': slug}


def png_pixel():
    """Une image PNG valide d'un pixel, que libmagic reconnaît dans toutes ses versions."""
    import struct
    import zlib
    chunk = lambda kind, data: (struct.pack('>I', len(data)) + kind + data
                                + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00\xff\x00\x00')) + chunk(b'IEND', b''))


def import_cases(base):
    """Les imports à jouer, tirés de la base, un dictionnaire par cas : nom, format, contenu du
    fichier, chronique visée (son identifiant, et son code et sa station quand le fichier ne les
    donne pas), fuseau quand le fichier ne le donne pas, sorte d'import.

    Au format BDOH : les mesures de deux semaines de janvier 2024 d'une chronique continue, et leurs
    variantes, chacune décalée sur un mois de 2025 pour ne pas en recouvrir une autre ; deux sur la
    période existante, pour écraser ou garder. Au format BDOH par plages : les plages de janvier 2024
    d'une chronique discontinue, décalées d'un an. Aux formats QJO et Qtvar, sur la chronique
    continue : des jours et des instants de septembre et d'octobre 2025, avec des jours manquants,
    une valeur nulle et une valeur absente.

    Les cas refusés altèrent les premières mesures du fichier (valeur non numérique, valide sans valeur…) : elles
    doivent être valides, avec une valeur, sans quoi le fichier passe (une invalide peut n'avoir pas de valeur,
    et OTHU commence janvier 2024 par des invalides). Un fichier qui passe à tort recule la fin de la chronique,
    et les imports qui gardent l'existant, QJO et Qtvar compris, n'écrivent plus rien."""
    cid, slug, station, code, unite = query(base, f"""
        SELECT c.id, c.slug, c.station, c.code, u.libelle FROM ({CHRONIQUES}) c
          JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id
         WHERE c.dtype = 'continue' AND (
               SELECT count(*) = 12 AND bool_and(m.valeur IS NOT NULL AND q.ordre NOT IN (100, 200, 600, 700))
                 FROM (SELECT * FROM mesure WHERE chronique_id = c.id AND date >= '2024-01-01' AND date < '2024-01-15'
                        ORDER BY date LIMIT 12) m JOIN qualite q ON q.id = m.qualite_id)
         ORDER BY c.id LIMIT 1""", NEW_SERVER)[0]

    def measures(months):
        return query(base, f"""
            SELECT to_char(m.date + interval '1 hour' + interval '{months} month', 'DD/MM/YYYY HH24:MI:SS'),
                   coalesce(m.valeur::text, '-9999'), q.code, coalesce(m.minimum::text, ''), coalesce(m.maximum::text, '')
              FROM mesure m JOIN qualite q ON q.id = m.qualite_id
             WHERE m.chronique_id = {cid} AND m.date >= '2024-01-01' AND m.date < '2024-01-15'
             ORDER BY m.date""", NEW_SERVER)

    def bdoh(rows, tz='UTC+01', unit=unite, st=station, ch=code, minmax=False, eol='\n', dates='DateHeure'):
        head = ['Station;Fuseau;Chronique;Unite', f'{st};{tz};{ch};{unit}',
                f'{dates};Valeur;Qualite' + (';Min;Max' if minmax else '')]
        width = len(dates.split(';')) + (4 if minmax else 2)
        body = [';'.join(r[:width]) for r in rows]
        return (eol.join(head + body) + eol).encode()

    rows = lambda months: [list(r) for r in measures(months)]
    cases = []

    def stamp(moment, years=0, days=0, hours=0):
        """Une date de la base (UTC), décalée, écrite pour un fichier au fuseau UTC+01."""
        when = datetime.datetime.fromisoformat(moment)
        if years:
            when = when.replace(year=when.year + years, day=min(when.day, 28) if when.month == 2 else when.day)
        return (when + datetime.timedelta(days=days, hours=hours + 1)).strftime('%d/%m/%Y %H:%M:%S')

    def qualities(chronique):
        """La meilleure qualité du jeu d'une chronique, puis ses qualités de lacune autres que « gap »."""
        codes = query(base, f"""SELECT q.code, coalesce(q.type, '') FROM qualite q
                                 WHERE q.jeu_id = bdoh_jeu_qualite_id({chronique}) ORDER BY q.ordre DESC, q.code""", NEW_SERVER)
        return [next(code for code, kind in codes if kind != 'gap'), *[c for c, kind in codes if kind == 'gap' and c != 'gap']]

    def add(name, content, import_type='keepExisting', **extra):
        cases.append({'name': name, 'format': 'Bdoh', 'content': content, 'type': import_type, 'cid': cid,
                      'slug': slug, **extra})


    add('nouvelle période', bdoh(rows(12)))
    add('fins de ligne Windows', bdoh(rows(13), eol='\r\n'))
    add('espaces autour des champs', bdoh([[f' {x} ' for x in r] for r in rows(14)]))
    add('virgule décimale', bdoh([[r[0], r[1] if r[1] == '-9999' else f'{float(r[1]) + 0.5:g}'.replace('.', ','),
                                   *r[2:]] for r in rows(15)]))
    invalid = rows(16)
    invalid[1][1] = 'abc'
    add('valeur invalide', bdoh(invalid))
    duplicated = rows(17)
    add('date en double', bdoh([duplicated[0], *duplicated]))
    add('fuseau UTC-05', bdoh(rows(18), tz='UTC-05'))
    swapped = rows(19)
    for r in swapped:
        if r[1] != '-9999':
            r[3], r[4] = str(float(r[1]) + 1), str(float(r[1]) - 1)
    add('minimum au-dessus du maximum', bdoh(swapped, minmax=True))
    future = rows(20)
    future[-1][0] = '01/01/2030 00:00:00'
    add('date future', bdoh(future))
    unknown = rows(21)
    unknown[0][2] = 'zz'
    add('qualité inconnue', bdoh(unknown))
    add('mauvaise unité', bdoh(rows(22), unit='inconnue'))
    add('station inconnue', bdoh(rows(23), st='INCONNUE'))
    # Une station et une valeur écrites en HTML, que les messages d'erreur citent
    add('station écrite en HTML', bdoh(rows(24), st='<b>INCONNUE</b>'))
    html_value = rows(25)
    html_value[1][1] = '<i>abc</i>'
    add('valeur écrite en HTML', bdoh(html_value))
    # Refusés dès l'étape 2, avant que l'importeur existe
    add('format inconnu', bdoh(rows(12)), format='Inconnu')
    add('sans fichier', None)
    add('fichier PDF', b'%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n',
        filename='import.pdf')
    # (une archive zip vide n'y est pas : libmagic la classe autrement selon sa version, dev/differences.md)
    image_zip = io.BytesIO()
    with zipfile.ZipFile(image_zip, 'w') as z:
        z.writestr('image.png', png_pixel())
    add('archive zip sans texte', image_zip.getvalue(), filename='import.zip')
    changed = [[r[0], str(float(r[1]) + 1) if r[1] != '-9999' else r[1], *r[2:]] for r in rows(0)]
    add('période existante, écraser', bdoh(changed), 'overwriteExisting')
    add('période existante, garder', bdoh(rows(0)), 'keepExisting')

    # BDOH par plages, sur une chronique discontinue
    found = query(base, f"""
        SELECT c.id, c.slug, c.station, c.code, u.libelle FROM ({CHRONIQUES}) c
          JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id
         WHERE c.dtype = 'discontinue' AND EXISTS (SELECT 1 FROM plage p WHERE p.chronique_id = c.id
               AND p.debut >= '2024-01-01' AND p.debut < '2024-02-01')
           AND NOT EXISTS (SELECT 1 FROM plage p WHERE p.chronique_id = c.id AND p.fin >= '2025-01-01')
         ORDER BY c.id LIMIT 1""", NEW_SERVER)
    if found:
        pid, pslug, pstation, pcode, punite = found[0]
        ranges = [list(r) for r in query(base, f"""
            SELECT to_char(p.debut + interval '1 hour 1 year', 'DD/MM/YYYY HH24:MI:SS'),
                   to_char(p.fin + interval '1 hour 1 year', 'DD/MM/YYYY HH24:MI:SS'),
                   coalesce(p.valeur::text, '-9999'), q.code
              FROM plage p JOIN qualite q ON q.id = p.qualite_id
             WHERE p.chronique_id = {pid} AND p.debut >= '2024-01-01' AND p.debut < '2024-02-01'
             ORDER BY p.debut""", NEW_SERVER)]
        content = bdoh(ranges, unit=punite, st=pstation, ch=pcode, dates='Debut;Fin')
        cases.append({'name': 'plages', 'format': 'BdohPlage', 'content': content, 'type': 'keepExisting',
                      'cid': pid, 'slug': pslug})
        inverted = [[r[1], r[0], *r[2:]] for r in ranges]
        content = bdoh(inverted, unit=punite, st=pstation, ch=pcode, dates='Debut;Fin')
        cases.append({'name': 'plages, fin avant le début', 'format': 'BdohPlage', 'content': content,
                      'type': 'keepExisting', 'cid': pid, 'slug': pslug})
        plages = lambda name, rows, kind='keepExisting': cases.append({
            'name': name, 'format': 'BdohPlage', 'content': bdoh(rows, unit=punite, st=pstation, ch=pcode, dates='Debut;Fin'),
            'type': kind, 'cid': pid, 'slug': pslug})
        # Écraser : les plages de janvier 2024 décalées d'une heure, d'autres valeurs ; les plages existantes
        # qu'elles chevauchent en partie s'effacent aussi (PlageRepository::overwriteExistingImport)
        plages('plages, écraser', [[stamp(d, hours=1), stamp(f, hours=1), '-9999' if v == '-9999' else f'{float(v) + 1:g}', q]
                                   for d, f, v, q in query(base, f"""
            SELECT to_char(p.debut, 'YYYY-MM-DD HH24:MI:SS'), to_char(p.fin, 'YYYY-MM-DD HH24:MI:SS'),
                   coalesce(p.valeur::text, '-9999'), q.code
              FROM plage p JOIN qualite q ON q.id = p.qualite_id
             WHERE p.chronique_id = {pid} AND p.debut >= '2024-01-01' AND p.debut < '2024-02-01'
             ORDER BY p.debut""", NEW_SERVER)], 'overwriteExisting')
        # Lacunes : -9999 sous la qualité « gap », et une autre qualité de lacune dont la valeur ne compte pas ;
        # deux ans plus tard, sur une période libre. Puis « gap » avec une valeur : le fichier est refusé.
        good, *gap_codes = qualities(pid)
        later = [[stamp(r[0], years=2), stamp(r[1], years=2), '1.5', good] for r in query(base, f"""
            SELECT to_char(p.debut, 'YYYY-MM-DD HH24:MI:SS'), to_char(p.fin, 'YYYY-MM-DD HH24:MI:SS') FROM plage p
             WHERE p.chronique_id = {pid} AND p.debut >= '2024-01-01' AND p.debut < '2024-02-01' ORDER BY p.debut""", NEW_SERVER)]
        if len(later) >= 3 and gap_codes:
            gaps = [list(r) for r in later]
            gaps[0][2:], gaps[1][2:] = ['-9999', 'gap'], ['2.5', gap_codes[0]]
            plages('plages, lacunes', gaps)
            plages('plages, lacune incohérente', [[*later[0][:2], '3.5', 'gap']])

    # Plages ponctuelles, en gardant l'existant : deux points avant le premier et les trois premiers, puis les trois
    # derniers et deux points après le dernier. Seuls les points hors des bornes s'ajoutent (PlageRepository,
    # keepExistingImport, quand la première ou la dernière plage est un point).
    points = query(base, f"""
        SELECT c.id, c.slug, c.station, c.code, u.libelle FROM ({CHRONIQUES}) c
          JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id
         WHERE c.dtype = 'discontinue' AND c.estvisible AND (SELECT count(*) FROM plage p WHERE p.chronique_id = c.id) >= 3
           AND NOT EXISTS (SELECT 1 FROM plage p WHERE p.chronique_id = c.id AND p.debut <> p.fin)
         ORDER BY c.id LIMIT 1""", NEW_SERVER)
    if points:
        qid, qslug, qstation, qcode, qunite = points[0]
        good = qualities(qid)[0]
        pts = query(base, f"""SELECT to_char(p.debut, 'YYYY-MM-DD HH24:MI:SS'), coalesce(p.valeur::text, '-9999'), q.code
                                FROM plage p JOIN qualite q ON q.id = p.qualite_id WHERE p.chronique_id = {qid} ORDER BY p.debut""",
                    NEW_SERVER)
        point = lambda moment, value, quality, **shift: [stamp(moment, **shift), stamp(moment, **shift), value, quality]
        for name, lines in [
            ('plages ponctuelles, garder, chevauche le début',
             [point(pts[0][0], '1.5', good, days=-k) for k in (2, 1)] + [point(*r) for r in pts[:3]]),
            ('plages ponctuelles, garder, chevauche la fin',
             [point(*r) for r in pts[-3:]] + [point(pts[-1][0], '2.5', good, days=k) for k in (1, 2)]),
        ]:
            cases.append({'name': name, 'format': 'BdohPlage', 'type': 'keepExisting', 'cid': qid, 'slug': qslug,
                          'content': bdoh(lines, unit=qunite, st=qstation, ch=qcode, dates='Debut;Fin')})

    # Mesures, en gardant l'existant, sur une chronique que rien d'autre ne touche : deux mesures avant la première
    # et les six premières, puis les six dernières et deux après la dernière. Seules celles hors des bornes
    # s'ajoutent ; l'entrée d'historique porte la période réellement ajoutée (Importer, « chevauchement »).
    other = query(base, f"""
        SELECT c.id, c.slug, c.station, c.code, u.libelle FROM ({CHRONIQUES}) c
          JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id
         WHERE c.dtype = 'continue' AND c.estvisible AND c.id <> {cid} AND ch.nbmesures >= 12
           AND NOT EXISTS (SELECT 1 FROM transformation t WHERE t.entree_id = c.id)
           AND NOT EXISTS (SELECT 1 FROM conversion cv WHERE cv.entree_id = c.id)
         ORDER BY c.id LIMIT 1""", NEW_SERVER)
    if other:
        oid, oslug, ostation, ocode, ounite = other[0]
        good = qualities(oid)[0]
        existing = query(base, f"""SELECT to_char(m.date, 'YYYY-MM-DD HH24:MI:SS'), coalesce(m.valeur::text, '-9999'), q.code
                                     FROM mesure m JOIN qualite q ON q.id = m.qualite_id WHERE m.chronique_id = {oid}
                                    ORDER BY m.date""", NEW_SERVER)
        measure = lambda moment, value, quality, **shift: [stamp(moment, **shift), value, quality]
        for name, lines in [
            ('mesures, garder, chevauche le début',
             [measure(existing[0][0], '1.5', good, days=-k) for k in (2, 1)] + [measure(*r) for r in existing[:6]]),
            ('mesures, garder, chevauche la fin',
             [measure(*r) for r in existing[-6:]] + [measure(existing[-1][0], '2.5', good, days=k) for k in (1, 2)]),
        ]:
            cases.append({'name': name, 'format': 'Bdoh', 'type': 'keepExisting', 'cid': oid, 'slug': oslug,
                          'content': bdoh(lines, unit=ounite, st=ostation, ch=ocode)})

    # QJO et Qtvar : qualités du jeu Hydro2 que traduit le jeu de la chronique (JeuToJeu ; OTHU ne traduit pas « 0 », et un
    # fichier qui l'emploie est refusé des deux côtés) ; la station et la chronique se choisissent à l'import
    hydro2 = [code for code, in query(base, f"""
        SELECT s.code FROM qualite s JOIN jeuqualite j ON j.id = s.jeu_id AND j.nom = 'Hydro2'
          JOIN qualitejeuqualite x ON x.qualite_id = s.id
          JOIN qualite t ON t.id = x.traduction_id AND t.jeu_id = bdoh_jeu_qualite_id({cid})
         WHERE s.code IN ('0', '5', '8', '9') ORDER BY s.code""", NEW_SERVER)]
    days = [d for d in range(1, 21) if d not in (6, 7, 13)]  # des jours manquants
    qjo = ['DEC;.  6 13', f'950;{station};essai;0;0;0;0;essai;0;']
    for k, d in enumerate(days):
        value = '' if d == 9 else '0' if d == 10 else f'{1.5 * k:g}'
        qjo.append(f'QJO;{station};202509{d:02d};{value}; ;{hydro2[k % len(hydro2)] if value else " "};')
    qjo.append('FIN;EXP-HYDRO;1;')
    cases.append({'name': 'QJO', 'format': 'Qjo', 'content': ('\n'.join(qjo) + '\n').encode(),
                  'type': 'keepExisting', 'cid': cid, 'slug': slug, 'station': station, 'chronique': code,
                  'timezone': '+1'})
    qtvar = ['DEC;. 6 13', f'950;{station};essai;0;;;;']
    for k, d in enumerate(days):
        for hour in ('00:00', '12:30'):
            value = '' if (d, hour) == (9, '12:30') else '0' if d == 10 else f'{0.25 * k:g}'
            qtvar.append(f'920;1;{station};202510{d:02d};{hour};{value};{hydro2[k % len(hydro2)]};{1 if d == 14 else 2};')
    qtvar.append('FIN;EXP-HYDRO;1;')
    cases.append({'name': 'Qtvar', 'format': 'Qtvar', 'content': ('\n'.join(qtvar) + '\n').encode(),
                  'type': 'keepExisting', 'cid': cid, 'slug': slug, 'station': station, 'chronique': code,
                  'timezone': '+0'})
    # Jours manquants (dev/differences.md) : un trou de plus d'un mois, des lignes qui reviennent en arrière
    for name, dates in [('QJO, trou de plus d’un mois', ['20220301', '20220415']),
                        ('QJO, lignes dans le désordre', ['20210601', '20210520'])]:
        lines = ['DEC;.  6 13', f'950;{station};essai;0;0;0;0;essai;0;',
                 *[f'QJO;{station};{d};1.5; ;9;' for d in dates], 'FIN;EXP-HYDRO;1;']
        cases.append({'name': name, 'format': 'Qjo', 'content': ('\n'.join(lines) + '\n').encode(),
                      'type': 'keepExisting', 'cid': cid, 'slug': slug, 'station': station, 'chronique': code,
                      'timezone': '+1'})

    # Des fichiers refusés que rien ne jouait (couverture du 6 novembre) : en-têtes, valeurs, bornes, chronique
    # nommée deux fois, trop d'erreurs ; chacun sur un mois à lui, s'il passait
    text = lambda lines: ('\n'.join(lines) + '\n').encode()
    add('en-tête, deux premières lignes de longueurs différentes',
        text(['Station;Fuseau;Chronique;Unite', f'{station};UTC+01;{code};{unite};de trop', 'DateHeure;Valeur;Qualite',
              *[';'.join(r[:3]) for r in rows(26)]]))
    add('en-tête, troisième ligne fausse', bdoh(rows(27), dates='Date'))
    empty = rows(28)
    empty[1][1] = ''
    add('valide sans valeur', bdoh(empty))
    bounds = rows(29)
    bounds[1][3] = 'x'
    add('minimum non numérique', bdoh(bounds, minmax=True))
    many = rows(30)
    for r in many[:12]:
        r[1] = 'abc'
    add("trop d'erreurs", bdoh(many))
    add('même chronique deux fois', text([
        'Station;Fuseau;Chronique;Unite;Chronique;Unite', f'{station};UTC+01;{code};{unite};{code};{unite}',
        'DateHeure;Valeur;Qualite;Valeur;Qualite', *[f'{r[0]};{r[1]};{r[2]};{r[1]};{r[2]}' for r in rows(31)]]))
    # Une limite de quantification sur une chronique qui ne les accepte pas
    for lid, lslug, lstation, lcode, lunite, limit in query(base, f"""
            SELECT c.id, c.slug, c.station, c.code, u.libelle,
                   (SELECT q.code FROM qualite q WHERE q.jeu_id = bdoh_jeu_qualite_id(c.id) AND q.ordre = 600 ORDER BY q.code LIMIT 1)
              FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id
             WHERE c.dtype = 'continue' AND c.estvisible AND ch.allowvaluelimits IS NOT TRUE
               AND EXISTS (SELECT 1 FROM qualite q WHERE q.jeu_id = bdoh_jeu_qualite_id(c.id) AND q.ordre = 600)
             ORDER BY c.id LIMIT 1""", NEW_SERVER):
        cases.append({'name': 'limite sur une chronique qui ne les accepte pas', 'format': 'Bdoh', 'type': 'keepExisting',
                      'cid': lid, 'slug': lslug, 'content': bdoh([['01/06/2020 12:00:00', '0.5', limit]],
                                                                 unit=lunite, st=lstation, ch=lcode)})

    # Qtvar : deux lignes au même instant ; la seconde s'écrit 5 s plus tard (QtvarImporter). Sur la chronique des
    # chevauchements, en 2022, avant ses mesures.
    if other:
        cases.append({'name': 'Qtvar, deux lignes au même instant', 'format': 'Qtvar', 'type': 'keepExisting',
                      'cid': oid, 'slug': oslug, 'station': ostation, 'chronique': ocode, 'timezone': '+0',
                      'content': text(['DEC;. 6 13', f'950;{ostation};essai;0;;;;',
                                       *[f'920;1;{ostation};20220610;{hour};{value};5;2;'
                                         for hour, value in (('12:00', '1.5'), ('12:00', '2.5'), ('13:00', '3.5'))],
                                       'FIN;EXP-HYDRO;1;'])})
    return cases


def controle_cases(base):
    """Les imports de points de contrôle : quelques mesures d'une chronique continue en janvier 2024,
    reprises en points de contrôle (valeur, qualité, minimum et maximum), puis sans bornes, avec un
    commentaire ; puis deux lignes refusées, l'une sans qualité, l'autre avec un champ de trop. Des mesures
    qu'un point de contrôle peut reprendre : une valeur, et une qualité qui n'est ni une lacune, ni invalide,
    ni une limite (Controle/Manager, allowedQualityCodes) ; OTHU commence janvier 2024 par des invalides."""
    usable = """m.valeur IS NOT NULL AND m.date >= '2024-01-01' AND m.date < '2024-01-15'
                AND m.qualite_id IN (SELECT id FROM qualite WHERE ordre NOT IN (100, 200, 600, 700))"""
    cid, slug, station, code, unite = query(base, f"""
        SELECT c.id, c.slug, c.station, c.code, u.libelle FROM ({CHRONIQUES}) c
          JOIN chronique ch ON ch.id = c.id JOIN unite u ON u.id = ch.unite_id
         WHERE c.dtype = 'continue' AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id AND {usable})
         ORDER BY c.id LIMIT 1""", NEW_SERVER)[0]
    rows = query(base, f"""
        SELECT to_char(m.date + interval '1 hour', 'DD/MM/YYYY HH24:MI:SS'), m.valeur::text, q.code
          FROM mesure m JOIN qualite q ON q.id = m.qualite_id
         WHERE m.chronique_id = {cid} AND {usable}
         ORDER BY m.date LIMIT 10""", NEW_SERVER)
    head = ['Station;Fuseau;Chronique;Unite', f'{station};UTC+01;{code};{unite}', 'DateHeure;Valeur;Qualite;Min;Max']
    full = [f'{d};{v};{q};{float(v) - 0.5:g};{float(v) + 0.5:g}' for d, v, q in rows]
    short = [f'{d};{float(v) + 1:g};{q}' for d, v, q in rows[:5]]
    content = lambda lines: ('\n'.join(head + lines) + '\n').encode()
    # Un import remplace tous les points de la chronique ; son recouvrement avec ceux d'avant ne change que le message
    # de l'étape 3 (PointControleController::prepareChroniqueData). Chaque cas part de ce qu'a laissé le précédent.
    year = lambda row, y: f"{row[0].replace('/2024 ', f'/{y} ')};{row[1]};{row[2]}"
    other_head = lambda st=station, tz='UTC+01', ch=code, un=unite: [
        'Station;Fuseau;Chronique;Unite', f'{st};{tz};{ch};{un}', 'DateHeure;Valeur;Qualite;Min;Max']
    text = lambda header, lines: ('\n'.join(header + lines) + '\n').encode()
    converted = query(base, f"""
        SELECT c.station, c.code, u.libelle FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
          JOIN unite u ON u.id = ch.unite_id WHERE c.dtype = 'convertie' AND c.slug = '{slug}' ORDER BY c.id LIMIT 1""", NEW_SERVER)
    cases = [('points de contrôle', content(full)),
             ('points de contrôle, sans bornes', content(['# commentaire', *short])),
             ('points de contrôle, sans qualité', content([f'{rows[0][0]};1'])),
             ('points de contrôle, trop de champs', content([full[0] + ';de trop'])),
             ("points de contrôle, avant l'existant", content([year(r, 2023) for r in rows[:3]])),
             ("points de contrôle, englobent l'existant", content([year(rows[0], 2022), year(rows[1], 2024)])),
             ('points de contrôle, chevauchent le début', content([year(rows[0], 2021), year(rows[1], 2023)])),
             ("points de contrôle, après l'existant", content([year(r, 2024) for r in rows[2:5]])),
             ('points de contrôle, mêmes bornes', content([year(rows[2], 2024), year(rows[4], 2024)])),
             # Refusés : rien ne change
             ('points de contrôle, date en double', content([year(rows[0], 2024), year(rows[0], 2024)])),
             ('points de contrôle, fuseau invalide', text(other_head(tz='UTC+99'), [year(rows[0], 2024)])),
             ('points de contrôle, station inconnue', text(other_head(st='INCONNUE'), [year(rows[0], 2024)])),
             ('points de contrôle, mauvaise unité', text(other_head(un='inconnue'), [year(rows[0], 2024)])),
             ('points de contrôle, valeur non numérique', content([f'{rows[0][0]};abc;{rows[0][2]}'])),
             ('points de contrôle, date invalide', content([f'32/01/2024 12:00:00;1;{rows[0][2]}'])),
             ('points de contrôle, qualité inconnue', content([f'{rows[0][0]};1;zz'])),
             ('points de contrôle, qualité de lacune', content([f'{rows[0][0]};1;gap'])),
             ('points de contrôle, minimum non numérique', content([f'{rows[0][0]};1;{rows[0][2]};x;2'])),
             ("points de contrôle, trop d'erreurs", content([f'{d};abc;{q}' for d, v, q in rows]
                                                           + [f'0{k}/02/2024 12:00:00;abc;{rows[0][2]}' for k in range(1, 4)]))]
    cases += [('points de contrôle, chronique convertie', text(other_head(st=st, ch=ch, un=un), [year(rows[0], 2024)]))
              for st, ch, un in converted]
    return cid, slug, cases


def bareme_cases(base, slug):
    """Les imports de barèmes, sous l'observatoire slug : une courbe de tarage, une autre sous le même nom, que le
    nouveau signale (dev/differences.md, « Barèmes du même nom »), et trois refusées (unité inconnue, valeur non
    numérique, qualité inconnue). La copie exacte de la première, que le nouveau refuse, se joue à part, après tous
    les autres barèmes (run_imports)."""
    entree, sortie = [r[0] for r in query(base, "SELECT libelle FROM unite ORDER BY id LIMIT 2 OFFSET 2", NEW_SERVER)]
    quality, = query(base, f"""
        SELECT q.code FROM qualite q JOIN observatoire o ON o.jeu_id = q.jeu_id
         WHERE o.slug = '{slug}' AND q.code <> 'gap' ORDER BY q.id DESC LIMIT 1""", NEW_SERVER)[0]
    def bareme(nom, unit_in=entree, points=None):
        points = points or [(0, 0), (1, 1000), (2, 2500.5), (3.5, 4000)]
        lines = ['Nom ; Unite entree ; Unite sortie ; Commentaire', f'{nom} ; {unit_in} ; {sortie} ; Essai',
                 'X ; Y ; Qualite ; Min (optionnel) ; Max (optionnel)',
                 *[f'{x} ; {y} ; {q}' for x, y, *rest in points for q in [rest[0] if rest else quality]]]
        return ('\n'.join(lines) + '\n').encode()
    return [('barème', bareme('Courbe essai')),
            ('barème, même nom, autres valeurs', bareme('Courbe essai', points=[(0, 0), (1, 1100), (2, 2600), (3.5, 4100)])),
            ('barème, unité inconnue', bareme('Courbe essai 2', unit_in='inconnue')),
            ('barème, valeur non numérique', bareme('Courbe essai 3', points=[(0, 0), (1, 'abc')])),
            ('barème, qualité inconnue', bareme('Courbe essai 4', points=[(0, 0, 'zz'), (1, 1)])),
            # L'ancien rend une erreur 500 sans fichier, ou avec un fichier d'un type refusé (dev/differences.md)
            ('barème, sans fichier', None),
            ('barème, fichier PDF', b'%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n')]


SHAPES = HERE.parent.parent / 'var' / 'compare-shapes'  # monté dans bdoh-app sous /var/www/bdoh/var


def shape_cases(base, slug):
    """Les imports de shapefiles, sous l'observatoire slug, fabriqués par pgsql2shp depuis la base :
    ses stations déplacées de dix mètres ; un bassin et un cours d'eau nouveaux autour d'une de ses
    stations ; une archive sans shapefile."""
    stations = f"""SELECT s.code, ST_Translate(s.point, 10, 10) AS geom FROM station s
                    JOIN stations_sites ss ON ss.station_id = s.id JOIN siteexperimental se ON se.id = ss.site_id
                    JOIN observatoire o ON o.id = se.observatoire_id
                   WHERE o.slug = '{slug}' AND s.point IS NOT NULL"""
    first = f"SELECT code, point FROM ({stations.replace('ST_Translate(s.point, 10, 10) AS geom', 's.code AS c, s.point')}) x LIMIT 1"
    queries = {
        'station': stations,
        'bassin': f"""SELECT 'Bassin essai'::varchar AS nom, code AS code_exu, ST_Buffer(point, 500, 4) AS geom
                        FROM ({first}) x""",
        'coursEau': f"""SELECT 'Cours essai'::varchar AS toponyme, 'Z0000000'::varchar AS code_hydro, 2 AS classifica,
                               ST_MakeLine(ST_Translate(point, -300, 0), ST_Translate(point, 300, 0)) AS geom
                          FROM ({first}) x""",
    }
    cases = [(f'shapefile, {target}', target, f'{target.lower()}s.zip', shapefile(base, f'{target.lower()}s', sql))
             for target, sql in queries.items()]
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, 'w') as z:
        z.writestr('lisezmoi.txt', 'pas de shapefile')
    cases.append(('shapefile, archive sans shapefile', 'station', 'vide.zip', empty.getvalue()))
    return cases


def shapefile(base, name, sql):
    """L'archive d'un shapefile que pgsql2shp tire d'une requête sur la base."""
    SHAPES.mkdir(parents=True, exist_ok=True)
    subprocess.run(['docker', 'exec', 'bdoh-app', 'pgsql2shp', '-f', f'/var/www/bdoh/var/compare-shapes/{name}',
                    '-h', 'db', '-u', 'bdoh', base, ' '.join(sql.split())], check=True, capture_output=True)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as z:
        for ext in ('shp', 'shx', 'dbf', 'prj'):
            if (SHAPES / f'{name}.{ext}').exists():
                z.write(SHAPES / f'{name}.{ext}', f'{name}.{ext}')
    return archive.getvalue()


def shape_keep_cases(base, slug):
    """Les mêmes imports, joués ensuite en gardant l'existant : les stations de l'observatoire déplacées de vingt
    mètres, qui ne doivent pas bouger, et l'une de ses stations sans point, qui doit en recevoir un ; le bassin et
    le cours d'eau d'essai déplacés, qui doivent rester, et un nouveau de chaque, qui doit s'ajouter. La liste des
    noms existants passe en paramètre de la requête (BassinRepository, CoursEauRepository) : DBAL 4 la lit autrement
    que DBAL 2."""
    of_slug = f"""FROM station s JOIN stations_sites ss ON ss.station_id = s.id JOIN siteexperimental se ON se.id = ss.site_id
                   JOIN observatoire o ON o.id = se.observatoire_id WHERE o.slug = '{slug}'"""
    first = f"SELECT s.code, s.point {of_slug} AND s.point IS NOT NULL ORDER BY s.code LIMIT 1"
    queries = {
        'station': f"""SELECT s.code, ST_Translate(s.point, 20, 20) AS geom {of_slug} AND s.point IS NOT NULL
                       UNION ALL
                       SELECT x.code, (SELECT ST_Translate(point, 50, 50) FROM ({first}) f) FROM (
                         SELECT s.code {of_slug} AND s.point IS NULL ORDER BY s.code LIMIT 1) x""",
        'bassin': f"""SELECT nom::varchar AS nom, code AS code_exu, ST_Buffer(point, size, 4) AS geom FROM ({first}) x,
                        (VALUES ('Bassin essai', 800), ('Bassin essai 2', 300)) AS b(nom, size)""",
        'coursEau': f"""SELECT toponyme::varchar AS toponyme, hydro::varchar AS code_hydro, 2 AS classifica,
                               ST_MakeLine(ST_Translate(point, -span, 10), ST_Translate(point, span, 10)) AS geom
                          FROM ({first}) x, (VALUES ('Cours essai', 'Z0000000', 400), ('Cours essai 2', 'Z0000001', 200))
                               AS c(toponyme, hydro, span)""",
    }
    return [(f'shapefile en gardant l’existant, {target}', target, f'{target.lower()}s-garder.zip',
             shapefile(base, f'{target.lower()}s-garder', sql)) for target, sql in queries.items()]


def real_import_cases(base):
    """De vrais fichiers d'import, tels que les gestionnaires les écrivent (hors du dépôt, ../bdoh_reference/data-test-import,
    déposés par Lou) : (nom, sorte, cas). Ils peuvent porter des valeurs de chroniques cachées : on n'en lit que l'en-tête, et
    leurs rapports se lisent en comptes. Un barème de ce nom existe déjà en base : il s'importe sous un autre nom."""
    cases = []
    folder = OUT.parent / 'data-test-import'
    for path in sorted(folder.glob('*')) if folder.is_dir() else []:
        content = path.read_bytes()
        head = [re.split(r'\s*;\s*', line.strip()) for line in content.decode('utf-8-sig', 'replace').splitlines()[:3]]
        if head[0][0].lower() == 'nom':
            cases.append((path.name, 'barème', {'content': content.replace(head[1][0].encode(), f'{head[1][0]}_essai'.encode(), 1)}))
            continue
        codes = head[1][2::2]
        rows = query(base, f"""SELECT c.id, c.slug, c.code FROM ({CHRONIQUES}) c
                                WHERE c.station = '{head[1][0]}' AND c.code IN ({','.join(f"'{code}'" for code in codes)})""", NEW_SERVER)
        ids = [row[0] for row in rows]
        if not ids:  # ses chroniques ne sont pas dans cette base (les fichiers viennent de la production)
            continue
        if path.name.lower().startswith('controle'):
            cases.append((path.name, 'contrôle', {'content': content, 'cid': ids[0], 'slug': rows[0][1]}))
        else:
            cases.append((path.name, 'mesures', {
                'name': path.name, 'format': 'BdohPlage' if head[2][0].lower() == 'debut' else 'Bdoh', 'content': content,
                'filename': 'import.txt', 'cid': ids[0], 'slug': rows[0][1], 'type': 'overwriteExisting',
                'types': {cid: 'overwriteExisting' for cid in ids}}))
    return cases


@contextlib.contextmanager
def small_tmp():
    """Un /tmp minuscule pour le nouveau, le temps du bloc : une panne que les imports doivent dire. Le conteneur
    d'une image sans droit de monter quoi que ce soit se recrée, et ses sessions partent avec lui : se connecter
    dans le bloc."""
    def app(*files):
        env = {**os.environ, 'HOST_UID': str(os.getuid()), 'HOST_GID': str(os.getgid()), 'REFERENCE_DIR': str(OUT.parent)}
        subprocess.run(['docker', 'compose', '-f', str(HERE.parent.parent / 'compose.yaml'), *files, 'up', '-d', '--no-deps', 'app'],
                       check=True, capture_output=True, env=env)
        for _ in range(120):
            try:
                Client(SIDES['new'], None, '').get('/')
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError('le nouveau BDOH ne répond plus')

    # Pendant une mesure de la couverture, le conteneur recréé garde PCOV
    coverage = ['-f', str(HERE.parent / 'coverage' / 'coverage.yaml')] if os.environ.get('BDOH_COVERAGE') else []
    app(*coverage, '-f', str(HERE / 'small-tmp.yaml'))
    try:
        yield
    finally:
        app(*coverage)


def import_failure_checks(template, base, check):
    """Ce que seul le nouveau garantit d'un import, sur sa copie, une fois le reste comparé : tout ou rien quand la
    base refuse une écriture, deux archives de même nom qui ne se mêlent pas, le contrôle des points de contrôle,
    /tmp plein dit (dev/differences.md, « Import qui échoue en route », « Archives de même nom », « Points de
    contrôle »). Chaque panne est provoquée ; rien ne se lit des mesures que des comptes et des empreintes.
    check(nom, lignes) note chaque résultat dès qu'il est connu, pour qu'un arrêt ne perde pas les précédents."""
    cid, slug, controles = controle_cases(template)
    station, code, unite = query(template, f"""
        SELECT c.station, c.code, u.libelle FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
          JOIN unite u ON u.id = ch.unite_id WHERE c.id = {cid}""", NEW_SERVER)[0]
    other, other_code, other_unite = query(template, f"""
        SELECT c.id, c.code, u.libelle FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
          JOIN unite u ON u.id = ch.unite_id
         WHERE c.dtype = 'continue' AND c.station = '{station}' AND c.slug = '{slug}' AND c.id <> {cid}
         ORDER BY c.id LIMIT 1""", NEW_SERVER)[0]
    manager = query(template, f"""
        SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
          JOIN observatoire o ON o.id = r.observatoire_id
         WHERE r.valeur = 'gestionnaire' AND o.slug = '{slug}' AND (u.finacces IS NULL OR u.finacces > now())
         ORDER BY u.id LIMIT 1""", NEW_SERVER)[0][0]
    site, client = SIDES['new'].url, Client(SIDES['new'], manager, slug)
    ajax = {'X-Requested-With': 'XMLHttpRequest'}
    prints = lambda table, *ids: query(base, FINGERPRINTS[table].replace(
        'GROUP BY', f"WHERE chronique_id IN ({','.join(ids)}) GROUP BY"), NEW_SERVER)
    jobs = lambda: query(base, 'SELECT count(*) FROM jms_jobs', NEW_SERVER)[0][0]
    rows = query(base, f"""
        SELECT to_char(m.date + interval '1 hour', 'DD/MM/YYYY HH24:MI:SS'), coalesce(m.valeur::text, '-9999'), q.code
          FROM mesure m JOIN qualite q ON q.id = m.qualite_id
         WHERE m.chronique_id = {cid} AND m.date >= '2024-01-01' AND m.date < '2024-01-15'
         ORDER BY m.date LIMIT 50""", NEW_SERVER)
    moved = lambda v: v if v == '-9999' else f'{float(v) + 0.5:g}'
    measures = lambda lines, **extra: {'format': 'Bdoh', 'content': ('\n'.join(lines) + '\n').encode(),
                                       'type': 'overwriteExisting', 'cid': cid, 'slug': slug, **extra}
    one = ['Station;Fuseau;Chronique;Unite', f'{station};UTC+01;{code};{unite}', 'DateHeure;Valeur;Qualite',
           *[f'{d};{moved(v)};{q}' for d, v, q in rows]]
    two = ['Station;Fuseau;Chronique;Unite;Chronique;Unite', f'{station};UTC+01;{code};{unite};{other_code};{other_unite}',
           'DateHeure;Valeur;Qualite;Valeur;Qualite', *[f'{d};{moved(v)};{q};{moved(v)};{q}' for d, v, q in rows]]

    def controle_import(content):
        body, kind = multipart({}, {'file': ('controle.txt', content)})
        response = client.get(f'/{slug}/admin/controle/import/step2', body, {**ajax, 'Content-Type': kind})
        lines = ['== étape 2', *step_lines(site, *response)]
        if response[0] == 200 and json.loads(response[2]).get('action') == 'step3':
            response = client.get(f'/{slug}/admin/controle/import/step3',
                                  urllib.parse.urlencode({'importType': 'import'}).encode(), ajax)
            lines += ['== étape 3', *step_lines(site, *response)]
        return lines

    def refused(label, run, table, refused_id, *watched):
        """La base refuse d'écrire sur une chronique : rien ne change, et l'import ne se dit pas réussi."""
        before = prints(table, *watched), jobs()
        with refusing(base, 'INSERT', table, refused_id):
            log = run()
        kept = (prints(table, *watched), jobs()) == before
        told = not any(line.endswith('"step4"') for line in log)
        check(label, ['conforme'] if kept and told and before[0]
              else [f'{len(before[0])} chroniques vues ; données {"gardées" if kept else "changées"}, réussite {"tue" if told else "annoncée"}'])

    refused('nouveau seul : écraser, insertion refusée, période gardée',
            lambda: import_steps(client, site, measures(one)), 'mesure', cid, cid)
    refused('nouveau seul : deux chroniques, la seconde refusée, la première gardée',
            lambda: import_steps(client, site, measures(two, types={cid: 'overwriteExisting', other: 'overwriteExisting'})),
            'mesure', other, cid, other)
    controle_import(controles[0][1])
    refused('nouveau seul : points de contrôle, insertion refusée, points gardés',
            lambda: controle_import(controles[1][1]), 'pointcontrole', cid, cid)

    # Deux archives dont le fichier intérieur porte le même nom : la seconde arrive entre deux étapes de la première
    def archive(content):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('mesures.txt', content)
        return buffer.getvalue()

    first, second = bdoh_import(base, cid, 1, 'overwriteExisting'), bdoh_import(base, cid, 2, 'overwriteExisting')
    period = lambda months: query(base, f"""
        SELECT date, valeur FROM mesure WHERE chronique_id = {cid}
           AND date >= timestamp '2024-01-01' + interval '{months} month' AND date < timestamp '2024-01-16' + interval '{months} month'
         ORDER BY date""", NEW_SERVER)
    expected = len(second['content'].decode().splitlines()) - 3
    other_period = period(2)

    def second_upload():
        body, kind = multipart({'file-format': 'Bdoh'}, {'file': ('mesures.zip', archive(second['content']))})
        Client(SIDES['new'], manager, slug).get(f'/{slug}/admin/mesure/import/step2', body, {**ajax, 'Content-Type': kind})

    import_steps(client, site, {**first, 'content': archive(first['content']), 'filename': 'mesures.zip'}, second_upload)
    written = len(period(1))
    check('nouveau seul : deux archives de même nom, chacune garde son fichier',
          ['conforme'] if written >= expected > 0 and period(2) == other_period
          else [f"{written} mesures écrites pour {expected} lues ; l'autre période {'gardée' if period(2) == other_period else 'changée'}"])

    # Points de contrôle : une date future refusée, une valeur écrite 0 acceptée
    head = controles[0][1].decode().splitlines()[:3]
    sample = controles[0][1].decode().splitlines()[3].split(';')
    controle_import(('\n'.join([*head, f'01/01/2042 00:00:00;1;{sample[2]}']) + '\n').encode())
    future = query(base, f'SELECT count(*) FROM pointcontrole WHERE chronique_id = {cid} AND date > now()', NEW_SERVER)[0][0]
    check('nouveau seul : point de contrôle daté dans le futur, refusé', ['conforme'] if future == '0' else [f'{future} points dans le futur'])
    controle_import(('\n'.join([*head, f'{sample[0]};0;{sample[2]}']) + '\n').encode())
    zero = query(base, f'SELECT count(*) FROM pointcontrole WHERE chronique_id = {cid} AND valeur = 0', NEW_SERVER)[0][0]
    check('nouveau seul : point de contrôle de valeur 0, accepté', ['conforme'] if zero == '1' else [f'{zero} points à zéro'])

    # /tmp plein pendant la lecture : une erreur, et rien d'écrit. Le fichier se comprime assez pour passer l'envoi.
    lines = [one[0], one[1], one[2], *[f'{day:02}/01/1990 {hour:02}:{minute:02}:00;1.5;{rows[0][2]}'
                                       for day in range(1, 29) for hour in range(24) for minute in range(60)]]
    count = lambda: query(base, f"SELECT count(*) FROM mesure WHERE chronique_id = {cid} AND date < '1991-01-01' AND date >= '1990-01-01'", NEW_SERVER)[0][0]
    before = count()
    with small_tmp():
        log = import_steps(Client(SIDES['new'], manager, slug), site,
                           {**measures(lines), 'content': archive(('\n'.join(lines) + '\n').encode()), 'filename': 'mesures.zip'})
    told = any('crire dans le fichier' in line for line in log)
    check('nouveau seul : /tmp plein, dit, et rien d’écrit',
          ['conforme'] if told and count() == before else [f'{before} mesures avant, {count()} après ; disque plein {"dit" if told else "tu"}', *log[-4:]])


def written_zeros(case):
    """Les lignes d'un fichier QJO ou Qtvar dont la valeur s'écrit exactement 0, sous une qualité autre que « 0 »
    (Absente, qui fait une lacune des deux côtés) : le nouveau garde ces zéros, l'ancien en faisait des lacunes
    (dev/differences.md, « Zéro importé »). Leur nombre dépend des qualités Hydro2 que traduit la base."""
    value, quality = (3, 5) if case['format'] == 'Qjo' else (5, 6)
    lines = [line.split(';') for line in case['content'].decode().splitlines()]
    return sum(1 for f in lines if f[0] in ('QJO', '920') and f[value] == '0' and f[quality].strip() not in ('', '0'))


def run_imports(args):
    """Chaque import, étape par étape, par l'ancien code sur le nouveau serveur et par le nouveau, chacun
    sur sa copie de BASE, au nom d'un gestionnaire de l'observatoire visé ; puis la file de tâches,
    et l'état des deux copies."""
    template = args.base
    historique = query(template, 'SELECT coalesce(max(id), 0) FROM historique', NEW_SERVER)[0][0]
    every_case = import_cases(template)
    cases = [c for c in every_case if args.only in c['name']]
    bases = {'ancien': 'bdoh_imports_old', 'nouveau': 'bdoh_imports_new'}
    for base in bases.values():
        copy_base(template, base)

    report = Report('imports')
    # L'état de la chronique des cas QJO et de ses filles, aux identifiants de cette base (expected.qjo_rules)
    qjo_cid = next(c['cid'] for c in every_case if c['format'] == 'Qjo')
    report.rules += expected.qjo_rules([qjo_cid, *(child for child, in query(
        template, f'SELECT sortie_id FROM transformation WHERE entree_id = {qjo_cid}', NEW_SERVER))])
    with old_17_on(bases['ancien']) as old_console, new_on(bases['nouveau'], template) as new_console:
        sides = {'ancien': (SIDES['reference-17'], old_console, 'jms-job-queue:run'),
                 'nouveau': (SIDES['new'], new_console, 'bdoh:jobs:run')}
        clients = {}

        def client_for(name, slug):
            """Un navigateur par côté et par observatoire, connecté au nom d'un de ses gestionnaires."""
            if (name, slug) not in clients:
                manager = query(template, f"""
                    SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
                      JOIN observatoire o ON o.id = r.observatoire_id
                     WHERE r.valeur = 'gestionnaire' AND o.slug = '{slug}'
                       AND (u.finacces IS NULL OR u.finacces > now())
                     ORDER BY u.id LIMIT 1""", NEW_SERVER)[0][0]
                clients[name, slug] = Client(sides[name][0], manager, slug)
            return clients[name, slug]

        def play(name, case):
            side, console, runner = sides[name]
            log = import_steps(client_for(name, case['slug']), side.url, case)
            drain(console, runner, bases[name])
            return log

        for case in cases:
            report.add(f"import {case['name']}", play('ancien', case), play('nouveau', case))

        def play_controle(name, cid, slug, content):
            """Un import de points de contrôle (deux étapes), puis l'export des points de la chronique."""
            side = sides[name][0]
            client = client_for(name, slug)
            ajax = {'X-Requested-With': 'XMLHttpRequest'}
            body, kind = multipart({}, {'file': ('controle.txt', content)})
            response = client.get(f'/{slug}/admin/controle/import/step2', body, {**ajax, 'Content-Type': kind})
            log = ['== étape 2', *step_lines(side.url, *response)]
            if response[0] == 200 and json.loads(response[2]).get('action') == 'step3':
                response = client.get(f'/{slug}/admin/controle/import/step3',
                                      urllib.parse.urlencode({'importType': 'import'}).encode(), ajax)
                log += ['== étape 3', *step_lines(side.url, *response)]
            response = client.get(f'/{slug}/admin/controle/export',
                                  urllib.parse.urlencode({'chronique': cid, 'timezone': '+1'}).encode(),
                                  {'Referer': f'{side.url}/{slug}/admin/controle/import'})
            return log + ['== export', *page_lines(side.url, *response)]

        cid, slug, controles = controle_cases(template)
        if args.only in 'points de contrôle':
            for title, content in controles:
                report.add(f'import {title}', play_controle('ancien', cid, slug, content),
                           play_controle('nouveau', cid, slug, content))

        def play_bareme(name, slug, content):
            """Un import de barème, depuis la page des transformations (deux étapes)."""
            side = sides[name][0]
            client = client_for(name, slug)
            ajax = {'X-Requested-With': 'XMLHttpRequest'}
            body, kind = multipart({}, {'file': ('bareme.txt', content)} if content is not None else {})
            response = client.get(f'/{slug}/admin/transformation/import/bareme/step2', body,
                                  {**ajax, 'Content-Type': kind})
            log = ['== étape 2', *step_lines(side.url, *response)]
            if response[0] == 200 and json.loads(response[2]).get('action') == 'step3':
                response = client.get(f'/{slug}/admin/transformation/import/bareme/step3', b'', ajax)
                log += ['== étape 3', *step_lines(side.url, *response)]
            # La date de création du barème, celle du moment
            return [re.sub(r'\d\d/\d\d/\d{4} \d\d:\d\d(:\d\d)?', '<date>', line) for line in log]

        scales = bareme_cases(template, slug)
        scales_slug = slug  # la section des transformations, plus bas, prend l'observatoire d'une chronique calculée
        if args.only in 'barème':
            for title, content in scales:
                report.add(f'import {title}', play_bareme('ancien', slug, content),
                           play_bareme('nouveau', slug, content))

        def play_shape(name, slug, target, filename, content, import_type='overwriteExisting'):
            """Un import de shapefile (deux étapes), en écrasant l'existant, ou en le gardant."""
            side = sides[name][0]
            client = client_for(name, slug)
            ajax = {'X-Requested-With': 'XMLHttpRequest'}
            body, kind = multipart({'file-shape': target}, {'file': (filename, content)})
            body = body.replace(b'Content-Type: text/plain', b'Content-Type: application/zip')
            response = client.get(f'/{slug}/admin/shape/import/step2', body, {**ajax, 'Content-Type': kind})
            log = ['== étape 2', *step_lines(side.url, *response)]
            if response[0] == 200 and json.loads(response[2]).get('action') == 'step2':
                response = client.get(f'/{slug}/admin/shape/import/step3', urllib.parse.urlencode(
                    {'shapeImportType': import_type}).encode(), ajax)
                log += ['== étape 3', *step_lines(side.url, *response)]
            # Le chemin du fichier téléversé, propre à chaque installation
            return [re.sub(r'/[\w/.-]*/imports/shape/[\w.-]*', '<fichier>', line) for line in log]

        def play_transformation(name, cid, slug, adjust=None):
            """La transformation d'une chronique calculée, lue comme la page la lit, puis enregistrée de
            nouveau avec un autre coefficient, une généalogie complétée et la propagation ; adjust(fields)
            change encore les champs envoyés."""
            side, console, runner = sides[name]
            client = client_for(name, slug)
            ajax = {'X-Requested-With': 'XMLHttpRequest'}
            response = client.get(f'/{slug}/admin/get-chronique-calculee?id={cid}', None, ajax)
            log = ['== chronique calculée', *step_lines(side.url, *response)]
            current = json.loads(response[2])
            iso = lambda d: d.replace(' ', 'T') + '.000Z' if d else ''
            # Les exports de barèmes de la page : la liste, le jeu de barèmes de la première chronique
            # mère, puis ses barèmes choisis un à un
            response = client.get(f'/{slug}/admin/transformation/export/bareme/list', None, ajax)
            log += ['== liste des barèmes', *step_lines(side.url, *response)]
            jeu, = query(bases[name], f"""SELECT jeubaremeactuel_id FROM transformation WHERE sortie_id = {cid}
                                          ORDER BY id LIMIT 1""", NEW_SERVER)[0]
            child = f"{current.get('chroniqueMerePrincipale')}-fille"
            response = client.get(f'/{slug}/admin/transformation/export/jeu-bareme?' + urllib.parse.urlencode(
                {'child-chronicle-name': child, 'parent-chronicle-id': current.get('chroniqueMerePrincipale'),
                 'jeu-bareme-id': jeu}), b'', {'Referer': f'{side.url}/{slug}/admin/transformation'})
            log += ['== export du jeu de barèmes', *step_lines(side.url, *response)]
            info = '|'.join(f"{b['id']}_{current.get('chroniqueMerePrincipale')}_{b['begin']}_{b['end'] or ''}"
                            for b in current.get('baremesPrincipale', []))
            response = client.get(f'/{slug}/admin/transformation/export/bareme', urllib.parse.urlencode(
                {'child-chronicle-name': child, 'baremes-export-info': info}).encode(),
                {'Referer': f'{side.url}/{slug}/admin/transformation'})
            log += ['== export des barèmes', *step_lines(side.url, *response)]
            scales = lambda block: '|'.join(f"{b['id']}_{iso(b['begin'])}_{iso(b['end'])}"
                                            for b in current.get(f'baremes{block}', []))
            fields = {'chroniqueCalculee': cid, 'coefficient': '1.5',
                      'genealogie': (current['genealogie'] or '') + ' (essai)',
                      'genealogieEn': (current['genealogieEn'] or '') + ' (test)', 'propagate': 'propagate'}
            for block in ('Principale', 'Secondaire'):
                fields[f'selectChroniqueMere{block}'] = current.get(f'chroniqueMere{block}', '-1')
                fields[f'jeuBareme{block}'] = scales(block)
                fields[f'delaiPropagation{block}'] = current.get(f'delaiPropagation{block}') or 0
                fields[f'valueLimits{block}'] = current.get(f'valueLimitPolicy{block}') or ''
                fields[f'limitPlaceholder{block}'] = current.get(f'valueLimitPlaceholder{block}') or ''
            if adjust:
                adjust(fields)
            response = client.get(f'/{slug}/admin/transformation/save', urllib.parse.urlencode(fields).encode(), ajax)
            log += ['== enregistrement', *step_lines(side.url, *response)]
            drain(console, runner, bases[name])
            return [re.sub(r'\d\d/\d\d/\d{4} \d\d:\d\d(:\d\d)?', '<date>', line) for line in log]

        def play_created(name, cid, slug, mother, identity):
            """La première transformation d'une chronique calculée qui n'en a pas : le barème identité depuis une
            chronique de même unité, puis le calcul, et la transformation relue comme la page la lit."""
            side, console, runner = sides[name]
            client = client_for(name, slug)
            ajax = {'X-Requested-With': 'XMLHttpRequest'}
            fields = {'chroniqueCalculee': cid, 'coefficient': '1', 'genealogie': 'essai', 'genealogieEn': 'test',
                      'propagate': 'propagate', 'selectChroniqueMerePrincipale': mother,
                      'jeuBaremePrincipale': f'{identity}_2000-01-01T00:00:00.000Z_', 'selectChroniqueMereSecondaire': '-1',
                      'jeuBaremeSecondaire': '', **{f'{field}{block}': value for block in ('Principale', 'Secondaire')
                                                    for field, value in (('delaiPropagation', 0), ('valueLimits', ''),
                                                                         ('limitPlaceholder', ''))}}
            response = client.get(f'/{slug}/admin/transformation/save', urllib.parse.urlencode(fields).encode(), ajax)
            log = ['== enregistrement', *step_lines(side.url, *response)]
            drain(console, runner, bases[name])
            response = client.get(f'/{slug}/admin/get-chronique-calculee?id={cid}', None, ajax)
            log += ['== chronique calculée', *step_lines(side.url, *response)]
            return [re.sub(r'\d\d/\d\d/\d{4} \d\d:\d\d(:\d\d)?', '<date>', line) for line in log]

        computed = query(template, f"""
            SELECT c.id, c.slug FROM ({CHRONIQUES}) c JOIN transformation t ON t.sortie_id = c.id
              JOIN transformation fille ON fille.entree_id = c.id
             WHERE c.dtype = 'calculee' ORDER BY c.id LIMIT 1""", NEW_SERVER)
        if args.only in 'transformation' and not computed:
            report.add('transformation enregistrée', [NO_CASE], [NO_CASE])
        elif args.only in 'transformation':
            cid, slug = computed[0]
            report.add('transformation enregistrée', play_transformation('ancien', cid, slug),
                       play_transformation('nouveau', cid, slug))
            # Le premier barème valable un an plus tôt : un nouveau jeu de barèmes, l'ancien gardé dans l'historique de la
            # transformation (TransformationController, JeuBareme::equals). Pas le délai de propagation : il ne compte
            # qu'avec deux entrées, et l'enregistrement l'efface sinon.
            later = lambda fields: fields.update(jeuBaremePrincipale=re.sub(
                r'^(\d+)_(\d{4})', lambda m: f'{m[1]}_{int(m[2]) - 1}', fields['jeuBaremePrincipale']))
            report.add('transformation, jeu de barèmes changé', play_transformation('ancien', cid, slug, later),
                       play_transformation('nouveau', cid, slug, later))
            # Une chronique calculée sans première transformation (configuration incomplète) en reçoit une
            for created in query(template, f"""
                    WITH mere AS (SELECT m.id, m.slug, mc.unite_id FROM ({CHRONIQUES}) m JOIN chronique mc ON mc.id = m.id
                                   WHERE m.dtype = 'continue' AND mc.nbmesures > 0)
                    SELECT c.id, c.slug, (SELECT min(mere.id) FROM mere WHERE mere.slug = c.slug AND mere.unite_id = ch.unite_id),
                           (SELECT min(b.id) FROM bareme b WHERE b.nom = 'identite' AND b.uniteentree_id IS NULL)
                      FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
                     WHERE c.dtype = 'calculee' AND ch.premiereentree_id IS NULL
                       AND EXISTS (SELECT 1 FROM mere WHERE mere.slug = c.slug AND mere.unite_id = ch.unite_id)
                     ORDER BY c.id LIMIT 1""", NEW_SERVER):
                report.add('transformation créée', play_created('ancien', *created), play_created('nouveau', *created))

        if args.only in 'shapefile':
            for title, target, filename, content in shape_cases(template, slug):
                report.add(f'import {title}', play_shape('ancien', slug, target, filename, content),
                           play_shape('nouveau', slug, target, filename, content))
            for title, target, filename, content in shape_keep_cases(template, slug):
                report.add(f'import {title}', play_shape('ancien', slug, target, filename, content, 'keepExisting'),
                           play_shape('nouveau', slug, target, filename, content, 'keepExisting'))
        # De vrais fichiers : l'ancien et le nouveau, puis où chacun est arrivé, sans rien lire de leurs valeurs
        real_cases = real_import_cases(template) if args.only in 'fichiers réels' else []
        reached, touched = [], set()
        for title, kind, case in real_cases:
            where = case.get('slug') or next((c[2]['slug'] for c in real_cases if 'slug' in c[2]), slug)
            logs = []
            for name in ('ancien', 'nouveau'):
                if kind == 'barème':
                    logs.append(play_bareme(name, where, case['content']))
                elif kind == 'contrôle':
                    logs.append(play_controle(name, case['cid'], where, case['content']))
                else:
                    logs.append(play(name, case))
            report.add(f'import fichier réel {title}', *logs)
            actions = [line for line in logs[1] if line.startswith('action : ')]
            reached.append((title, actions[-1] if actions else 'aucune étape'))
            if kind == 'mesures':
                touched |= set(case['types'])
        # La copie exacte du premier barème (bareme_cases) : l'ancien l'importe, le nouveau la refuse. Jouée après tous
        # les autres barèmes, pour que la ligne de plus de l'ancien ne décale pas leurs identifiants
        if args.only in 'barème':
            report.add('import barème, copie exacte', play_bareme('ancien', scales_slug, scales[0][1]),
                       play_bareme('nouveau', scales_slug, scales[0][1]))
        for name in sides:
            sides[name] = {**state_lines(bases[name], historique),
                           'autres tables': other_tables_lines(bases[name], STATE_QUERIES)}
    for table in sides['ancien']:
        report.add(f'état {table}', sides['ancien'][table], sides['nouveau'][table])
    # Ce fichier a deux plages qui se chevauchent (lignes 4 et 5) : BDOH doit le refuser, des deux côtés
    refused = {'mercure_discontinu.txt'}
    for title, action in reached:
        wanted = 'action : "errors"' if title in refused else 'action : "step4"'
        report.add(f'nouveau seul : fichier réel {title}, {"refusé" if title in refused else "importé jusqu’au bout"}', ['conforme'],
                   ['conforme' if action == wanted else f'non conforme : {action}'])
    for table in ('mesure', 'plage'):
        if touched:
            prints = [query(bases[name], FINGERPRINTS[table].replace('GROUP BY', f"WHERE chronique_id IN ({','.join(touched)}) GROUP BY"), NEW_SERVER)
                      for name in ('ancien', 'nouveau')]
            report.add(f'nouveau seul : fichiers réels, {table} écrites identiques à l’ancien', ['conforme'],
                       ['conforme' if prints[0] == prints[1] else f'non conforme : {len(prints[0])} et {len(prints[1])} chroniques'])
    # Ce que seul le nouveau fait aux formats QJO et Qtvar (dev/differences.md, « Zéro importé » et
    # « Jours manquants ») : chaque cas, combien de mesures diffèrent de l'ancien, et les mesures attendues. Aux deux
    # premiers, les lignes écrites 0 (written_zeros) ; sur bdoh_small, une le 9 septembre et deux le 10 octobre.
    by_name = {c['name']: c for c in every_case}
    hydro = {'QJO': (written_zeros(by_name['QJO']), 'zéro écrit 0 gardé',
                     "date >= '2025-09-09 12:00' AND date < '2025-09-10 12:00' AND valeur = 0", 1),
             'Qtvar': (written_zeros(by_name['Qtvar']), 'zéro écrit 0 gardé',
                       "date >= '2025-10-10 00:00' AND date < '2025-10-11 00:00' AND valeur = 0", 2),
             'QJO, trou de plus d’un mois': (31, 'trou de plus d’un mois comblé par des lacunes',
                                             "date >= '2022-03-01 12:00' AND date < '2022-04-14 12:00' AND valeur IS NULL", 44),
             'QJO, lignes dans le désordre': (11, 'lignes dans le désordre, aucune lacune ajoutée',
                                              "date >= '2021-05-19 00:00' AND date < '2021-06-20 00:00'", 2)}
    played = [c for c in cases if c['name'] in hydro]
    for case in played:
        _, label, where, wanted = hydro[case['name']]
        found = int(query(bases['nouveau'], f"SELECT count(*) FROM mesure WHERE chronique_id = {case['cid']} AND {where}",
                          NEW_SERVER)[0][0])
        report.add(f"nouveau seul : {label}, {case['name']}", ['conforme'],
                   ['conforme' if found == wanted else f'non conforme : {found} au lieu de {wanted}'])
    # Le registre masque l'empreinte des mesures de la chronique des cas QJO et de ses filles (expected.qjo_rules).
    # Tous les imports au format BDOH y écrivent aussi : ce contrôle ligne à ligne les protège,
    # et se joue donc à chaque passe, même quand --only écarte les cas QJO. Rien ne doit alors différer de l'ancien.
    rows = lambda base, chronique: {tuple(row) for row in query(base, f"""SELECT date, valeur, minimum, maximum, qualite_id FROM mesure
                                                                           WHERE chronique_id = {chronique}""", NEW_SERVER)}
    changed = lambda chronique: {row[0] for row in rows(bases['ancien'], chronique) ^ rows(bases['nouveau'], chronique)}
    hydro_cid = next(c['cid'] for c in every_case if c['name'] in hydro)
    mother, wanted = changed(hydro_cid), sum(hydro[c['name']][0] for c in played)
    report.add('nouveau seul : seules ces mesures diffèrent de l’ancien', ['conforme'],
               ['conforme' if len(mother) == wanted else f'non conforme : {len(mother)} au lieu de {wanted}'])
    # Ses filles recalculées : le registre admet leur empreinte, c'est ce contrôle qui les protège. Une fille ne diffère
    # qu'aux dates où sa mère diffère.
    for child, in query(bases['nouveau'], f"SELECT sortie_id FROM transformation WHERE entree_id = {hydro_cid}", NEW_SERVER):
        extra = changed(child) - mother
        report.add(f'nouveau seul : chronique fille {child}, ne diffère qu’aux dates où sa mère diffère', ['conforme'],
                   ['conforme' if not extra else f'non conforme : {len(extra)} dates de plus'])
    try:
        # --only pannes : ces vérifications seules, sur des copies neuves
        if not args.only or args.only == 'pannes':
            with new_on(bases['nouveau'], template):
                import_failure_checks(template, bases['nouveau'], lambda label, lines: report.add(label, ['conforme'], lines))
    finally:
        report.close()
    print(f'Les instances lisent de nouveau {template}. Les deux copies restent pour examen :'
          f' {bases["ancien"]} et {bases["nouveau"]}.')


# --- Comptes ---------------------------------------------------------------------------------------

CAPTCHA_BYPASS = 'comparaison'  # passe outre le captcha de l'ancien (install-app.sh)
LOGIN_LINK = re.compile(r'(<site>)?(?:/[\w-]+)?/(?:login_check\?|login/link\?token=)[^\s"<]+')
# Le code d'une demande de connexion, dans un courriel : deux groupes de trois chiffres (EmailLogin::display)
MAILED_CODE = re.compile(r'(?<!\d)(\d{3})[\s\u00a0](\d{3})(?!\d)')


@contextlib.contextmanager
def smtp_sink():
    """Un serveur SMTP réduit, le temps du bloc : rend la liste où s'ajoute chaque (destinataires réels, objet) reçu. Mailpit
    ne les dit pas : il lit l'en-tête To, que le détournement laisse tel quel. Il écoute sur la passerelle du réseau."""
    received = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b'220 sink\r\n')
            recipients = []
            while line := self.rfile.readline():
                command = line.decode('utf-8', 'replace').strip().upper()
                if command.startswith('RCPT'):
                    recipients += re.findall(r'<([^>]+)>', line.decode('utf-8', 'replace'))
                if command == 'DATA':
                    self.wfile.write(b'354 go\r\n')
                    data = b''
                    while (chunk := self.rfile.readline()).rstrip(b'\r\n') != b'.':
                        data += chunk
                    headers = email.parser.BytesParser(policy=email.policy.default).parsebytes(data, headersonly=True)
                    received.append((recipients, str(headers['subject'] or '')))
                    recipients = []
                self.wfile.write(b'221 bye\r\n' if command == 'QUIT' else b'250 ok\r\n')
                if command == 'QUIT':
                    return

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    with Server((SINK_HOST, SINK_PORT), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield received
        finally:
            server.shutdown()


def mail_messages():
    """Les courriels retenus par Mailpit, résumés, du plus récent au plus ancien."""
    return json.loads(urllib.request.urlopen(MAILPIT + '/api/v1/messages', timeout=60).read())['messages']


def last_mail(email, wait=10):
    """Le dernier courriel reçu par une adresse ; le nouveau les envoie après la réponse
    (DeferredMailer) : on l'attend quelques secondes."""
    for _ in range(wait * 4):
        for summary in mail_messages():
            if any(to['Address'] == email for to in summary['To']):
                return json.loads(urllib.request.urlopen(f"{MAILPIT}/api/v1/message/{summary['ID']}",
                                                         timeout=60).read())
        time.sleep(0.25)
    raise RuntimeError(f'aucun courriel pour {email}')


def mailed_link(email):
    """Le lien de connexion du dernier courriel reçu par une adresse : celui d'une demande (/login/link, qui ne vaut que
    dans le navigateur qui l'a faite, Security/EmailLogin.php), ou celui de l'ancien BDOH (/login_check)."""
    m = last_mail(email)
    found = re.search(r'https?://[^\s"<]+/(?:login_check\?|login/link\?token=)[^\s"<]+', m['HTML'] or m['Text'])
    if not found:
        raise RuntimeError(f'aucun lien de connexion pour {email}')
    return html.unescape(found.group(0))


def mailed_code(email):
    """Le code de connexion du dernier courriel reçu par une adresse, ses six chiffres."""
    m = last_mail(email)
    found = MAILED_CODE.search(html.unescape(m['HTML'] or m['Text']))
    if not found:
        raise RuntimeError(f'aucun code de connexion pour {email}')
    return found.group(1) + found.group(2)


def link_path(url):
    """Le chemin d'un lien de courriel, à ouvrir avec un Client."""
    parts = urllib.parse.urlsplit(html.unescape(url))
    return f'{parts.path}?{parts.query}'


def send_code(client, slug, code, back):
    """Tape un code dans la page qui l'attend (back), jeton CSRF compris ; rend la réponse."""
    token = re.search(rb'name="_csrf_token" value="([^"]+)"', client.get(back)[2])
    prefix = f'/{slug}' if slug else ''
    return client.get(f'{prefix}/login/code', urllib.parse.urlencode({
        'code': code, '_back': back, '_csrf_token': token.group(1).decode() if token else ''}).encode())
NEW_EMAIL = 'compte-essai@example.invalid'  # .invalid : le DNS de développement lui donne un MX


class FormFields(html.parser.HTMLParser):
    """Les champs d'un formulaire, tels qu'un navigateur les enverrait sans y toucher, et les options
    de ses listes."""

    def __init__(self, action):
        super().__init__(convert_charrefs=True)
        self.action, self.inside, self.select, self.textarea, self.url = action, False, None, None, None
        self.fields, self.options, self.names, self.buttons = [], {}, set(), []

    def handle_starttag(self, tag, attrs):
        a = {k: v or '' for k, v in attrs}
        if tag == 'form':
            self.inside = self.action in a.get('action', '')
            if self.inside:
                self.url = a.get('action', '')
        elif not self.inside or 'name' not in a and tag != 'option':
            return
        if 'name' in a and tag in ('input', 'select', 'textarea'):
            self.names.add(a['name'])
        if tag == 'button' and a.get('type', 'submit') == 'submit' and a.get('name'):
            self.buttons.append(a['name'])
        if tag == 'input' and a.get('type') not in ('submit', 'button', 'image', 'reset'):
            if a.get('type') not in ('checkbox', 'radio') or 'checked' in a:
                self.fields.append([a['name'], a.get('value', '' if a.get('type') != 'checkbox' else 'on')])
        elif tag == 'select':
            self.select = a['name']
            self.options[self.select] = []
        elif tag == 'option' and self.select:
            self.options[self.select].append(a.get('value', ''))
            if 'selected' in a:
                self.fields.append([self.select, a.get('value', '')])
        elif tag == 'textarea':
            self.textarea = [a['name'], '']
            self.fields.append(self.textarea)

    def handle_endtag(self, tag):
        if tag == 'form':
            self.inside = False
        elif tag == 'select':
            self.select = None
        elif tag == 'textarea':
            self.textarea = None

    def handle_data(self, data):
        if self.textarea:
            self.textarea[1] += data

    @staticmethod
    def match(name, key):
        """Le nom d'un champ se termine-t-il par key ([email], [dateFin][day]…), sans ses [] ?"""
        return name.removesuffix('[]').endswith(key)

    def filled(self, values):
        """Les champs, avec d'autres valeurs pour ceux dont le nom se termine par une clé : une
        liste donne toutes les valeurs du champ ; une clé sans champ dans le formulaire est ignorée
        (les mêmes valeurs servent à l'ancien et au nouveau, qui n'a ni mot de passe ni captcha)."""
        fields = [f for f in self.fields if not any(self.match(f[0], k) for k in values)]
        for key, value in values.items():
            for name in [n for n in sorted(self.names) if self.match(n, key)][:1]:
                fields += [[name, v] for v in (value if isinstance(value, list) else [value])]
        return urllib.parse.urlencode([tuple(f) for f in fields]).encode()

    def choices(self, key):
        """Les valeurs proposées par la liste dont le nom se termine par key, sans l'option vide."""
        return [v for n, values in self.options.items() if self.match(n, key) for v in values if v]


def form_of(client, path, action=None):
    """Le formulaire d'une page, lu après l'avoir demandée comme un navigateur."""
    parser = FormFields(action or path)
    parser.feed(client.get(path)[2].decode('utf-8', 'replace'))
    return parser


ACCOUNT_QUERIES = {
    # Ni le hachage du mot de passe ni le sel, tirés au hasard : seulement s'ils existent ; la date
    # de dernière connexion, seulement si elle est récente.
    'utilisateur': """
        SELECT ((to_jsonb(u) - 'password' - 'salt' - 'derniereconnection' - 'confirmationtoken')
                || jsonb_build_object('mot de passe', coalesce(u.password, '') <> '', 'sel', u.salt IS NOT NULL,
                                      'jeton', u.confirmationtoken IS NOT NULL,
                                      'connexion récente', u.derniereconnection > now() - interval '1 hour'))::text
          FROM utilisateur u ORDER BY u.id""",
    'role': """
        SELECT (to_jsonb(r) - 'id')::text FROM role r WHERE r.utilisateur_id > {utilisateur} ORDER BY 1""",
    'role des autres comptes': """
        SELECT count(*), md5(string_agg(to_jsonb(r)::text, '|' ORDER BY r.id)) FROM role r
         WHERE r.utilisateur_id <= {utilisateur}""",
    'besoin': "SELECT to_jsonb(b)::text FROM besoin b WHERE b.id > {besoin} ORDER BY b.id",
    'besoins_stations': "SELECT * FROM besoins_stations WHERE besoin_id > {besoin} ORDER BY 1, 2",
    'besoins_parametres': "SELECT * FROM besoins_parametres WHERE besoin_id > {besoin} ORDER BY 1, 2",
    'historique': STATE_QUERIES['historique'],
}


FAVORITE_CHRONIQUES = """
    SELECT DISTINCT o.slug, o.nom, c.id, s.code, c.code, c.estvisible, c.dtype, coalesce(e.code, '-')
      FROM chronique c JOIN station s ON s.id = c.station_id JOIN stations_sites ss ON ss.station_id = s.id
      JOIN siteexperimental si ON si.id = ss.site_id JOIN observatoire o ON o.id = si.observatoire_id
      LEFT JOIN echantillonnage e ON e.id = c.echantillonnage_id
     WHERE c.datedebutmesures IS NOT NULL AND c.datefinmesures IS NOT NULL ORDER BY 1, 3"""


def favorite_checks(side, base):
    """Les favoris et leurs étiquettes (dev/plans/2026-11-12_favorites.md), que seul le nouveau a, sur sa copie, après
    la photo comparée à l'ancien : l'étoile, la page des favoris, les étiquettes, la fenêtre d'export et l'export d'une
    sélection. Rend, pour chaque vérification, « conforme », ce qui ne l'est pas, ou « aucun cas dans la base »."""
    results = {}

    def check(name, ok, detail=''):
        results[f'nouveau seul : favoris, {name}'] = ['conforme' if ok else f'non conforme : {detail}']

    def none(*names):
        for name in names:
            results[f'nouveau seul : favoris, {name}'] = [NO_CASE]

    q = lambda sql: query(base, sql, NEW_SERVER)
    plain = [r[0] for r in q("""SELECT email FROM utilisateur u WHERE roleadmin IS NULL
                                   AND (finacces IS NULL OR finacces > now()) AND email LIKE '%@example.invalid'
                                   AND NOT EXISTS (SELECT 1 FROM role r WHERE r.utilisateur_id = u.id)
                                 ORDER BY id LIMIT 2""")]
    rows = q(FAVORITE_CHRONIQUES)
    by_slug = {}
    for row in rows:
        by_slug.setdefault(row[0], []).append(row)
    continuous = lambda rs: [r for r in rs if r[5] == 't' and r[6] == 'continue']
    # Un observatoire qui a deux chroniques continues visibles ; de préférence aussi une cachée, une discontinue
    # visible et deux échantillonnages, pour que chaque vérification ait son cas
    candidates = [s for s, rs in by_slug.items() if len(continuous(rs)) >= 2]
    candidates.sort(key=lambda s: (not any(r[5] == 'f' for r in by_slug[s]),
                                   not any(r[5] == 't' and r[6] == 'discontinue' for r in by_slug[s]),
                                   len({r[7] for r in continuous(by_slug[s])}) < 2))
    if len(plain) < 2 or not candidates:
        none('étoile', 'page', 'étiquettes', 'fenêtre d’export', 'export d’une sélection')
        return results
    slug = candidates[0]
    visible = continuous(by_slug[slug])[:3]
    hidden = next((r for r in by_slug[slug] if r[5] == 'f'), None)
    other = next((r for s, rs in sorted(by_slug.items()) if s != slug for r in rs if r[5] == 't'), None)
    discontinuous = next((r for r in by_slug[slug] if r[5] == 't' and r[6] == 'discontinue'), None)
    page = lambda r: f'/{r[0]}/{r[3]}/{r[4]}'
    count = lambda: int(q("SELECT count(*) FROM favorite")[0][0])
    token_of = lambda body: (re.search(r'data-favorite-token="([^"]+)"', body) or [None, ''])[1]

    client = Client(side, plain[0], slug)
    star = lambda r, on, token, path=None, who=client: who.get(path or f'/{r[0]}/favorites/{r[2]}',
                                                               urllib.parse.urlencode({'_token': token, 'on': on}).encode())
    body = client.get(page(visible[0]))[2].decode('utf-8', 'replace')
    token = token_of(body)
    shown = lambda r: next((l for l in page_lines(side.url, *client.get(page(r)))
                            if l.startswith(f'D button data-favorite=/{r[0]}/favorites/{r[2]} ')), '')

    # L'étoile : posée, reposée sans doublon, retirée ; un état qui se lit sur la page
    before = count()
    steps = [star(visible[0], '1', token), star(visible[0], '1', token)]
    on_page = shown(visible[0])
    after_on = count()
    steps.append(star(visible[0], '0', token))
    check('étoile posée, reposée puis retirée',
          [s[0] for s in steps] == [200, 200, 200] and [json.loads(s[2]) for s in steps] == [{'favorite': True}] * 2 + [{'favorite': False}]
          and after_on == before + 1 and count() == before and 'data-favorite-on=1' in on_page,
          f'statuts {[s[0] for s in steps]}, favoris {before}, {after_on}, {count()}, étoile : {on_page}')
    status = star(visible[0], '1', 'faux')[0]
    check('étoile sans jeton valide refusée', status == 403 and count() == before, f'statut {status}, favoris {count()}')
    anonymous = Client(side, None, slug)
    status, headers, body = anonymous.get(page(visible[0]))
    redirect = anonymous.get('/favorites')
    check('sans compte : ni étoile, ni page des favoris',
          status == 200 and b'data-favorite=' not in body and redirect[0] == 302
          and urllib.parse.urlsplit(redirect[1].get('Location', '')).path == '/login',
          f"statut {status}, page des favoris : {redirect[0]} vers {redirect[1].get('Location', '')}")
    if other:
        status = star(other, '1', token, f'/{slug}/favorites/{other[2]}')[0]
        check('chronique d’un autre observatoire que la page refusée', status == 404 and count() == before, f'statut {status}')
    else:
        none('chronique d’un autre observatoire que la page refusée')

    # La page : rangée par observatoire (par nom), chaque chronique entre le titre du sien et le titre suivant. Les
    # titres sont les dernières adresses d'accueil d'un observatoire : le menu des observatoires, plus haut, a les mêmes
    starred = [*visible[:2], *([hidden] if hidden else []), *([other] if other else [])]
    statuses = [star(r, '1', token)[0] for r in starred]
    lines = page_lines(side.url, *client.get('/favorites'))
    titles = [(i, l[2:].split('/')[1]) for i, l in enumerate(lines)
              if re.fullmatch(r'A /[A-Z0-9_-]+/home', l)][-len({r[0] for r in starred}):]
    heads = [s for _, s in titles]
    bounds = [i for i, _ in titles] + [len(lines)]
    row = lambda r: next((i for i, l in enumerate(lines) if l.startswith(f'D input data-chronique={r[2]} ')), -1)
    placed = {r[2]: r[0] in heads and bounds[heads.index(r[0])] < row(r) < bounds[heads.index(r[0]) + 1] for r in starred}
    names = {r[0]: r[1] for r in starred}
    wanted = sorted(names, key=lambda s: names[s].casefold())
    check('page rangée par observatoire', statuses == [200] * len(starred) and heads == wanted and all(placed.values()),
          f'statuts {statuses}, observatoires {heads} au lieu de {wanted}, chroniques à leur place {placed}')

    # Le lien d'un favori vers sa page, seulement si elle s'ouvre au compte : une chronique cachée sans droit répond 403.
    # Avec un droit sur elle, son lien vient, sur la page des favoris qui n'a pas d'observatoire
    linked = lambda r, lines: f'A {page(r)}' in lines
    if hidden:
        role = q(f"""INSERT INTO role (id, utilisateur_id, chronique_id, valeur, dtype)
                     SELECT nextval('role_id_seq'), u.id, {hidden[2]}, 'utilisateur', 'chronique'
                       FROM utilisateur u WHERE u.email = '{plain[0]}' RETURNING id""")[0][0]
        granted = page_lines(side.url, *client.get('/favorites'))
        q(f'DELETE FROM role WHERE id = {role}')
        check('page : lien d’une chronique cachée seulement avec le droit de la consulter',
              all(linked(r, lines) for r in starred if r is not hidden) and not linked(hidden, lines)
              and linked(hidden, granted) and row(hidden) >= 0,
              f'liens sans droit : {[r[2] for r in starred if linked(r, lines)]}, avec : {linked(hidden, granted)}')
    else:
        none('page : lien d’une chronique cachée seulement avec le droit de la consulter')

    # Les étiquettes : posées sur les cochés (espaces resserrés), rangées, retirées ; chacune avec son nombre
    favorites = dict((int(r[1]), int(r[0])) for r in q(
        f"SELECT f.id, f.chronique_id FROM favorite f JOIN utilisateur u ON u.id = f.utilisateur_id WHERE u.email = '{plain[0]}'"))
    first, second = favorites[int(visible[0][2])], favorites[int(visible[1][2])]
    form_token = dict(form_of(client, '/favorites').fields).get('_token', '')
    act = lambda who, action, ids, label='': who.get('/favorites', urllib.parse.urlencode(
        [('_token', form_token if who is client else dict(form_of(who, '/favorites').fields).get('_token', '')),
         ('action', action), ('label', label), *[('favorites[]', i) for i in ids]]).encode())
    labels_of = lambda *ids: dict((int(r[0]), json.loads(r[1])) for r in q(
        f"SELECT id, labels FROM favorite WHERE id IN ({', '.join(map(str, ids))})"))
    act(client, 'addLabel', [first, second], '  Groupe   essai ')
    act(client, 'addLabel', [second], 'b')
    act(client, 'removeLabel', [first], 'Groupe essai')
    labels = labels_of(first, second)
    lines = page_lines(side.url, *client.get('/favorites'))
    chips = [l for l in lines if l.startswith('D button data-favorite-label=')]
    check('étiquettes posées, rangées et retirées',
          form_token != '' and labels == {first: [], second: ['b', 'Groupe essai']}
          and chips == ['D button data-favorite-label=b', 'D button data-favorite-label=Groupe essai'],
          f'jeton {form_token!r}, étiquettes {labels}, boutons {chips}')

    # Une étiquette qui contient du HTML : gardée telle quelle, mais échappée dans le message qui la cite, que toastr
    # insère en HTML (dev/decisions.md, « Pièges ») ; la page la montre en texte
    markup = '<img src=x onerror=alert(1)>'
    status = act(client, 'addLabel', [first], markup)[0]
    lines = page_lines(side.url, *client.get('/favorites'))
    notice = next((l for l in lines if l.startswith('D div data-notices=')), '')
    stored = labels_of(first)[first]
    act(client, 'removeLabel', [first], markup)
    check('étiquette en HTML échappée dans le message',
          status == 302 and stored == [markup] and '&lt;img src=x onerror=alert(1)&gt;' in notice and '<img' not in notice
          and f'D button data-favorite-label={markup}' in lines and not any(l.startswith('G x') for l in lines),
          f'statut {status}, gardée {stored}, message {notice}')

    # Ce que la page n'envoie pas, sans erreur du serveur : un identifiant au-delà des entiers de PostgreSQL, une
    # étiquette qui a un caractère de contrôle (jsonb refuse le caractère nul), réduit à une espace
    huge = '99999999999'
    status_form = act(client, 'remove', [huge])[0]
    status_export = client.get(f'/{slug}/favorites/export?' + urllib.parse.urlencode([('chroniques[]', huge)]))[0]
    status_label = act(client, 'addLabel', [first], 'a\x00b\x07c')[0]
    stored = labels_of(first)[first]
    act(client, 'removeLabel', [first], 'a b c')
    check('identifiant hors des entiers et étiquette à caractère de contrôle, sans erreur',
          [status_form, status_export, status_label] == [302, 200, 302] and stored == ['a b c'] and labels_of(first)[first] == [],
          f'statuts {[status_form, status_export, status_label]}, étiquettes {stored}')

    # Un autre compte, qui a son propre favori, ne voit pas ceux-ci, et ne peut ni les étiqueter ni les retirer : son
    # envoi, avec son propre jeton, n'atteint que le sien
    stranger = Client(side, plain[1], slug)
    stranger_token = token_of(stranger.get(page(visible[1]))[2].decode('utf-8', 'replace'))
    star(visible[1], '1', stranger_token, who=stranger)
    own = q(f"""SELECT f.id FROM favorite f JOIN utilisateur u ON u.id = f.utilisateur_id
                 WHERE u.email = '{plain[1]}' AND f.chronique_id = {visible[1][2]}""")
    own = int(own[0][0]) if own else None
    seen = [l for l in page_lines(side.url, *stranger.get('/favorites')) if l.startswith('D input data-chronique=')]
    stranger_form = dict(form_of(stranger, '/favorites').fields).get('_token', '')
    before = labels_of(first, second)
    act(stranger, 'addLabel', [first, second, *([own] if own else [])], 'intrus')
    act(stranger, 'remove', [first, second])
    after = labels_of(first, second)
    check('favoris d’un autre compte invisibles et intouchables',
          own is not None and stranger_form != '' and seen == [f'D input data-chronique={visible[1][2]} data-labels=[]']
          and after == before and labels_of(own)[own] == ['intrus'],
          f'favori propre {own}, jeton {stranger_form!r}, vus {seen}, avant {before}, après {after}, '
          f"le sien {labels_of(own) if own else None}")

    # La fenêtre d'export : les favoris exportables de l'observatoire, avec les rééchantillonnages et les pas que chacun
    # permet sur sa propre page ; une chronique cachée sans droit et une chronique qui n'est pas un favori n'y sont pas
    def modal_for(chosen):
        fragment = client.get(f'/{slug}/favorites/export?' + urllib.parse.urlencode([('chroniques[]', r[2]) for r in chosen]))
        modal = FormFields('/mesure/export')
        modal.feed(fragment[2].decode('utf-8', 'replace'))
        return fragment, modal

    def common_options(chosen):
        """Les types et les pas que la page de chacune propose ; sans pas commun, ni moyenne ni cumul."""
        own = [form_of(client, page(r), '/mesure/export') for r in chosen]
        common = lambda key: [v for v in own[0].choices(key) if all(v in f.choices(key) for f in own[1:])]
        steps = common('meanCumulStep')
        return [v for v in common('exportType') if steps or v not in ('mean', 'cumulative')], steps, own

    outsider = visible[2] if len(visible) > 2 else None
    fragment, modal = modal_for([*visible[:2], *([hidden] if hidden else []), *([outsider] if outsider else [])])
    types, steps_, _ = common_options(visible[:2])
    text = ' '.join(page_lines(side.url, *fragment))
    check('fenêtre d’export : les favoris exportables, rééchantillonnages et pas communs',
          fragment[0] == 200 and sorted(modal.choices('chroniques')) == sorted(r[2] for r in visible[:2])
          and modal.choices('exportType') == types and modal.choices('meanCumulStep') == steps_
          and (not hidden or f'{hidden[3]} / {hidden[4]}' in text),
          f"statut {fragment[0]}, chroniques {modal.choices('chroniques')}, types {modal.choices('exportType')} "
          f"au lieu de {types}, pas {modal.choices('meanCumulStep')} au lieu de {steps_}")
    if not hidden:
        none('fenêtre d’export : chronique cachée sans droit nommée')

    # Deux favoris dont chacun permet une option que l'autre n'a pas (rééchantillonnage ou pas de temps, lus sur sa
    # page) : la fenêtre n'offre que ce que les deux permettent, ce qui la distingue des options de l'une comme de
    # l'autre, quel que soit l'ordre où le contrôleur les prend
    def options(r):
        own = form_of(client, page(r), '/mesure/export')
        return set(own.choices('exportType')), set(own.choices('meanCumulStep'))
    known = [(r, options(r)) for r in continuous(by_slug[slug])[:15]]
    pair = next(([a, b] for (a, oa), (b, ob) in itertools.combinations(known, 2)
                 if not (oa[0] <= ob[0] and oa[1] <= ob[1]) and not (ob[0] <= oa[0] and ob[1] <= oa[1])), None)
    if pair:
        for r in pair:
            star(r, '1', token)
        fragment, modal = modal_for(pair)
        types, steps_, own = common_options(pair)
        apart = [(f.choices('exportType'), f.choices('meanCumulStep')) for f in own]
        check('fenêtre d’export : deux favoris d’options différentes, seules les options communes',
              fragment[0] == 200 and sorted(modal.choices('chroniques')) == sorted(r[2] for r in pair)
              and modal.choices('exportType') == types and modal.choices('meanCumulStep') == steps_
              and all((types, steps_) != a for a in apart),
              f"chroniques {modal.choices('chroniques')}, types {modal.choices('exportType')} au lieu de {types}, "
              f"pas {modal.choices('meanCumulStep')} au lieu de {steps_}, options de chacune {apart}")
    else:
        none('fenêtre d’export : deux favoris d’options différentes, seules les options communes')

    # Avec une discontinue : l'identique seul, aux formats BDOH et CSV (pas Qtvar, qui ne dit ni les périodes ni les
    # limites), comme sur sa propre page
    if discontinuous:
        star(discontinuous, '1', token)
        fragment, modal = modal_for([visible[0], discontinuous])
        alone = form_of(client, page(discontinuous), '/mesure/export')
        check('fenêtre d’export : avec une discontinue, l’identique aux formats BDOH et CSV',
              fragment[0] == 200 and sorted(modal.choices('chroniques')) == sorted([visible[0][2], discontinuous[2]])
              and modal.choices('exportType') == ['identical'] == alone.choices('exportType')
              and modal.choices('exportFormat') == ['Bdoh', 'Csv'] == alone.choices('exportFormat')
              and modal.choices('meanCumulStep') == [],
              f"types {modal.choices('exportType')}, formats {modal.choices('exportFormat')}, "
              f"pas {modal.choices('meanCumulStep')} ; sa page : {alone.choices('exportType')}, {alone.choices('exportFormat')}")
    else:
        none('fenêtre d’export : avec une discontinue, l’identique aux formats BDOH et CSV')

    # L'export d'une sélection : la fenêtre envoie au même export que la page d'une chronique, une tâche pour les deux
    fragment, modal = modal_for(visible[:2])
    last = int(q('SELECT coalesce(max(id), 0) FROM jms_jobs')[0][0])
    status, headers, _ = client.get(f'/{slug}/mesure/export', modal.filled({
        'exportFormat': 'Bdoh', 'beginDate': '2024-01-01T00:00:00Z', 'endDate': '2024-02-01T00:00:00Z'}),
        {'Referer': side.url + '/favorites'})
    jobs = q(f'SELECT command, args FROM jms_jobs WHERE id > {last} ORDER BY id')
    check('export d’une sélection : une tâche pour ces chroniques, retour à la page des favoris',
          status == 302 and headers.get('Location', '').endswith('/favorites') and len(jobs) == 1
          and jobs[0][0] == 'bdoh:export:identical'
          and {r[2] for r in visible[:2]} <= {str(a) for a in json.loads(jobs[0][1])},
          f"statut {status} vers {headers.get('Location', '')}, tâches {jobs}")

    # Supprimés avec leur compte ou leur chronique
    rules = sorted(r[0] for r in q("""SELECT confdeltype FROM pg_constraint
                                       WHERE conrelid = 'bdoh.favorite'::regclass AND contype = 'f'"""))
    check('supprimés avec leur compte ou leur chronique', rules == ['c', 'c'], f'règles {rules}')
    return results


def run_accounts(args):
    """Les parcours de comptes, par l'ancien code sur le nouveau serveur et par le nouveau, chacun sur sa
    copie de BASE : inscription (et ses refus), modification de son compte, demande d'accès,
    attribution de droits par un gestionnaire, création de comptes d'administration en ligne de
    commande ; les réponses, les courriels et l'état des tables de comptes.

    Le nouveau se connecte par un lien envoyé par courriel, sans mot de passe ni captcha : le nouveau
    compte, par le lien de son courriel de bienvenue ; les écarts qui en découlent sont admis
    (dev/differences.md, « Connexion par lien »)."""
    template = args.base
    first = lambda sql: query(template, sql, NEW_SERVER)[0]
    marks = {'historique': first('SELECT coalesce(max(id), 0) FROM historique')[0],
             'utilisateur': first('SELECT max(id) FROM utilisateur')[0],
             'besoin': first('SELECT coalesce(max(id), 0) FROM besoin')[0]}
    # Un observatoire qui a des gestionnaires (ils reçoivent les courriels) et des stations
    slug, manager = first("""
        SELECT o.slug, u.email FROM observatoire o JOIN role r ON r.observatoire_id = o.id
          JOIN utilisateur u ON u.id = r.utilisateur_id
         WHERE r.valeur = 'gestionnaire' AND (u.finacces IS NULL OR u.finacces > now())
         ORDER BY o.id, u.id LIMIT 1""")
    taken = first('SELECT email FROM utilisateur ORDER BY id LIMIT 1')[0]
    admin = first("""SELECT email FROM utilisateur WHERE roleadmin = 'FCT' AND (finacces IS NULL OR finacces > now())
                      ORDER BY id LIMIT 1""")[0]

    def play(side, console, base):
        steps = {}

        def post(name, client, path, data, then=None):
            """Envoie un formulaire et garde la réponse, puis la page où elle renvoie."""
            response = client.get(path, data, {'Referer': side.url + path})
            steps[name] = page_lines(side.url, *response)
            location = response[1].get('Location', '') if 300 <= response[0] < 400 else ''
            if location:
                steps[name] += ['== page suivante', *page_lines(side.url, *client.get(location.replace(side.url, '')))]

        new = f'/{slug}/user/new'
        good = {'[email]': NEW_EMAIL, '[password][main]': 'essai-2026', '[password][repeat]': 'essai-2026',
                '[prenom]': 'Camille', '[nom]': 'Essai', '[organisme]': 'INRAE', '[captcha]': CAPTCHA_BYPASS}
        # Ni téléphone ni adresse : le nouveau ne les demande plus (Lou, 2026-11-19 ; dev/differences.md, « Données
        # personnelles des comptes »), et l'ancien, qui les garde, ne doit pas en enregistrer que le nouveau n'aurait pas
        anonymous = Client(side, None, slug)
        for name, changes in [
            ('adresse sans MX', {'[email]': 'compte-essai@pas-de-courrier.example'}),
            ('adresse mal formée', {'[email]': 'pas-une-adresse'}),
            ('adresse déjà prise', {'[email]': taken}),
            ('nom manquant', {'[nom]': ''}),
            ('valide', {}),
        ]:
            form = form_of(anonymous, new)
            categorie = form.choices('[categorie]')[:1]
            post(f'inscription, {name}', anonymous, new, form.filled({**good, '[categorie]': categorie, **changes}))

        def login(name, email, password):
            try:
                client = Client(side, email, slug, password)
                steps[name] = ['connexion acceptée']
                return client
            except RuntimeError:
                steps[name] = ['connexion refusée']

        if side.login_link:
            # Par le lien du courriel de bienvenue, qui confirme l'adresse, dans le navigateur de l'inscription : il
            # ne vaut que là (Security/EmailLogin.php)
            user = anonymous
            status, _, body = user.get(link_path(mailed_link(NEW_EMAIL)))
            accepted = status == 200 and f'/{slug}/logout'.encode() in body
            steps['connexion du nouveau compte'] = ['connexion acceptée' if accepted else 'connexion refusée']
        else:
            user = login('connexion du nouveau compte', NEW_EMAIL, 'essai-2026')
        edit = f'/{slug}/user/edit'
        for name, changes in [('valide', {'[organisme]': 'INRAE, unité RiverLy'})]:
            post(f'modification du compte, {name}', user, edit, form_of(user, edit).filled(changes))
        login('connexion après la modification', NEW_EMAIL, 'essai-2026')  # l'ancien : mot de passe inchangé

        need = f'/{slug}/besoin/new'
        # La page elle-même, que seul un compte sans droit voit : pages n'en a pas (ses comptes y sont renvoyés à la
        # recherche), et elle dit désormais à qui la demande est réservée (expected.py, RESERVED_REQUEST)
        steps["demande d'accès, page"] = page_lines(side.url, *user.get(need))
        for name, changes in [('détails manquants', {'[details]': ''}), ('valide', {})]:
            form = form_of(user, need)
            post(f"demande d'accès, {name}", user, need, form.filled({
                '[stations]': form.choices('[stations]')[:2], '[objectif]': form.choices('[objectif]')[:1],
                '[type]': form.choices('[type]')[:1], '[parametres]': form.choices('[parametres]')[:2],
                '[duree]': '6 mois', '[details]': 'Essai de la comparaison.', **changes}))

        boss = Client(side, manager, slug)
        steps['liste des comptes'] = page_lines(side.url, *boss.get(f'/{slug}/user/all'))
        right = f'/{slug}/user/right/{NEW_EMAIL}'
        form = form_of(boss, right)
        post('droits', boss, right, form.filled({
            **{n: '1' for n in form.names if 'besoinATraiter' in n},
            '[dateFin][day]': '30', '[dateFin][month]': '6', '[dateFin][year]': '2027',
            '[utilisateurChronique]': form.choices('[utilisateurChronique]')[:3]}))
        steps['droits, page relue'] = page_lines(side.url, *boss.get(right))

        # Les rôles sur l'observatoire et ses sites, donnés puis retirés ; celui de gestionnaire de l'observatoire,
        # par un administrateur. Les rôles se relèvent après chaque envoi : retirés, ils ne laissent rien à la fin.
        def roles(name):
            steps[f'{name}, rôles'] = ['\t'.join(row) for row in query(base, f"""
                SELECT (to_jsonb(r) - 'id' - 'utilisateur_id')::text FROM role r JOIN utilisateur u ON u.id = r.utilisateur_id
                 WHERE u.email = '{NEW_EMAIL}' ORDER BY 1""", NEW_SERVER)]

        form, chief = form_of(boss, right), Client(side, admin, slug)
        given = {'[utilisateurObservatoire]': '1', '[gestionnaireSite]': form.choices('[gestionnaireSite]')[:2],
                 '[contributeurSite]': form.choices('[contributeurSite]')[-2:]}
        for name, values, client in [
            ("droits sur l'observatoire et ses sites, donnés", given, boss),
            ("droits sur l'observatoire et ses sites, retirés", {key: [] for key in given}, boss),
            ("gestionnaire de l'observatoire, donné", {'[gestionnaireObservatoire]': '1'}, chief),
            ("gestionnaire de l'observatoire, retiré", {'[gestionnaireObservatoire]': []}, chief),
        ]:
            post(name, client, right, form_of(client, right).filled(values))
            roles(name)

        for answer in ['y', 'non']:
            password = [] if side.login_link else ['admin-2026']  # le nouveau n'en demande plus
            r = subprocess.run([*console, 'security:users:create', 'Dominique', f'Admin-{answer}',
                                f'admin-{answer}@example.invalid', *password, 'FCT', answer, '-n', '--env=prod'],
                               capture_output=True, text=True)
            steps[f'commande security:users:create, {answer}'] = [f'code de sortie {r.returncode}',
                                                                  *r.stdout.splitlines()]
        return steps

    def snapshot(side, base):
        """Les courriels et les tables de comptes d'une copie, après les parcours. Deux courriels d'une
        même requête partent dans un ordre ou l'autre (l'ancien les met en file)."""
        mails = [MAILED_CODE.sub('<code>', LOGIN_LINK.sub('<lien de connexion>', line.replace(side.url, '<site>')))
                 for line in mail_lines(ordered=False)]
        return {'courriels': mails,
                **{table: ['\t'.join(row) for row in query(base, sql.format(**marks), NEW_SERVER)]
                   for table, sql in ACCOUNT_QUERIES.items()},
                'autres tables': other_tables_lines(base, ACCOUNT_QUERIES)}

    def new_only_checks(side, console, base):
        """Ce que seul le nouveau fait, sur sa copie, après la photo comparée à l'ancien : la relecture
        du module 5 (dev/plans/2026-10-26_comptes.md). Rend, pour chaque vérification, « conforme » ou
        ce qui ne l'est pas."""
        results = {}

        def check(name, ok, detail=''):
            results[f'nouveau seul : {name}'] = ['conforme' if ok else f'non conforme : {detail}']

        def ask_link(client, email, headers=None):
            """Demande un lien comme la page de connexion, jeton CSRF compris."""
            token = dict(form_of(client, f'/{slug}/login').fields).get('_csrf_token', '')
            return client.get(f'/{slug}/login', urllib.parse.urlencode({'email': email, '_csrf_token': token}).encode(),
                              headers)

        def notices(client):
            return next((l for l in page_lines(side.url, *client.get(f'/{slug}/login')) if 'data-notices' in l), '')

        # La page qui attend le code cite l'adresse saisie, échappée
        anonymous = Client(side, None, slug)
        ask_link(anonymous, '<b>x</b>@example.invalid')
        shown = anonymous.get(f'/{slug}/login')[2].decode('utf-8', 'replace')
        check("adresse échappée dans la page qui attend le code", '&lt;b&gt;x&lt;/b&gt;' in shown and '<b>x</b>' not in shown)

        # La connexion par le lien ou le code d'une demande (Security/EmailLogin.php, 2026-12-14). Le lien ne connecte
        # que le navigateur de la demande ; ailleurs, il ne connecte rien et le code, tapé dans la page de départ, le
        # fait ; 5 essais par code ; le lien ou le code servi ne sert plus ; la page de départ apprend la connexion
        # par /login/wait ; une adresse sans compte reçoit le même accueil, sans courriel.
        page = f'/{slug}/login'
        wait = lambda client: json.loads(client.get(f'/{slug}/login/wait')[2])
        connected = lambda client: f'/{slug}/logout'.encode() in client.get(f'/{slug}/')[2]
        asker, stranger = Client(side, None, slug), Client(side, None, slug)
        status, headers, _ = ask_link(asker, manager)
        link, code = mailed_link(manager), mailed_code(manager)
        check('demande : la page attend le code', status == 302 and b'name="code"' in asker.get(page)[2]
              and wait(asker) == {'connected': False, 'pending': True}, f'statut {status}, attente {wait(asker)}')
        status, _, body = stranger.get(link_path(link))
        check('lien ouvert dans un autre navigateur : rien de connecté', status == 200 and not connected(stranger)
              and "ne s'ouvre pas ici" in html.unescape(body.decode('utf-8', 'replace')) and wait(asker)['pending'], f'statut {status}')
        wrong = '000000' if code != '000000' else '111111'
        send_code(asker, slug, wrong, page)
        told = notices(asker)
        check('code faux : refusé, essais restants dits', not connected(asker) and 'il reste 4 essais' in html.unescape(told), told)
        status, headers, _ = send_code(asker, slug, code, page)
        check('code juste, dans la page de départ : connecté', status == 302 and connected(asker), f'statut {status}')
        status, _, body = Client(side, None, slug).get(link_path(link))
        check('lien après le code : ne sert plus', status == 200 and "ne s'ouvre pas ici" in html.unescape(body.decode('utf-8', 'replace')))
        same = Client(side, None, slug)
        ask_link(same, manager)
        link = mailed_link(manager)
        status, _, body = same.get(link_path(link))
        check('lien ouvert dans le navigateur de la demande : connecté, et la page de départ le sait',
              status == 200 and connected(same) and wait(same)['connected'], f'statut {status}')
        guesser = Client(side, None, slug)
        ask_link(guesser, manager)
        code = mailed_code(manager)
        for _ in range(5):
            send_code(guesser, slug, '000000' if code != '000000' else '111111', page)
        status = send_code(guesser, slug, code, page)[0]
        check('5 codes faux : la demande ne vaut plus, même avec le bon code', not connected(guesser), f'statut {status}')
        before = len(mail_messages())
        nobody = Client(side, None, slug)
        ask_link(nobody, 'personne-sans-compte@example.invalid')
        time.sleep(2)
        check('adresse sans compte : la même page, aucun courriel', b'name="code"' in nobody.get(page)[2]
              and wait(nobody)['pending'] and len(mail_messages()) == before, f'{len(mail_messages()) - before} courriel(s)')
        limiter = lambda: subprocess.run([*console, 'cache:pool:clear', 'cache.rate_limiter', '--env=prod'], check=True, capture_output=True)
        limiter()

        # Un nom d'hôte que BDOH ne connaît pas : 400, et pas de lien à ce nom
        status = Client(side, None, slug).get(f'/{slug}/login', None, {'Host': 'piege.invalid'})[0]
        check("hôte inconnu refusé", status == 400, f'statut {status}')

        # Les liens sont limités par adresse et adresse IP : 3 par quart d'heure
        client = Client(side, None, slug)
        for _ in range(3):
            ask_link(client, NEW_EMAIL)
        ask_link(client, NEW_EMAIL)
        shown = notices(client)
        check("quatrième lien refusé", 'Trop de demandes' in shown, shown)

        # Le courriel de bienvenue échappe les noms (il part en HTML)
        signup = Client(side, None, slug)
        form = form_of(signup, f'/{slug}/user/new')
        signup.get(f'/{slug}/user/new', form.filled({
            '[email]': 'compte-html@example.invalid', '[prenom]': '<b>Camille</b>', '[nom]': 'Essai',
            '[organisme]': 'INRAE', '[categorie]': form.choices('[categorie]')[:1]}))
        html_mail = last_mail('compte-html@example.invalid')['HTML']
        check("noms échappés dans le courriel de bienvenue",
              '&lt;b&gt;Camille' in html_mail and '<b>Camille' not in html_mail, html_mail[:200])

        # Une panne du serveur de courriel ne fait échouer ni l'inscription ni la demande de lien
        ENV_LOCAL.write_text(f'DATABASE_URL="{NEW_URL.format(base)}"\nMAILER_DSN=smtp://mailpit:1\n')
        down = Client(side, None, slug)
        form = form_of(down, f'/{slug}/user/new')
        status = down.get(f'/{slug}/user/new', form.filled({
            '[email]': 'compte-panne@example.invalid', '[prenom]': 'Camille', '[nom]': 'Panne',
            '[organisme]': 'INRAE', '[categorie]': form.choices('[categorie]')[:1]}))[0]
        created = query(base, "SELECT count(*) FROM utilisateur WHERE email = 'compte-panne@example.invalid'",
                        NEW_SERVER)[0][0]
        link_status = ask_link(down, manager)[0]
        ENV_LOCAL.write_text(f'DATABASE_URL="{NEW_URL.format(base)}"\nMAILER_DSN=smtp://mailpit:1025\n')
        check("panne du courriel sans erreur", status == 302 and created == '1' and link_status == 302,
              f'inscription {status}, compte créé {created}, demande de lien {link_status}')

        # Pendant les essais : tout part à l'adresse de détournement, et seule une adresse de la liste reçoit le sien
        # (dev/plans/2026-10-26_deployment.md). La liste, écrite comme make test-contacts, et en majuscules : la casse ne compte pas.
        kept, diverted = [row[0] for row in query(base, f"""SELECT email FROM utilisateur WHERE (finacces IS NULL OR finacces > now())
                                                             AND email <> '{manager}' ORDER BY id LIMIT 2""", NEW_SERVER)]
        allowed = f"(?i){kept.upper().replace('.', '[.]')},(?i)personne[.]absente@example[.]invalid"
        ENV_LOCAL.write_text(f'DATABASE_URL="{NEW_URL.format(base)}"\nMAILER_DSN=smtp://{SINK_HOST}:{SINK_PORT}\n'
                             f'MAILER_DIVERT_TO=essais@example.invalid\nMAILER_ALLOWED_RECIPIENTS={allowed}\n')
        with smtp_sink() as received:
            ask_link(down, kept)
            ask_link(down, diverted)
            for _ in range(40):
                if len(received) == 2:
                    break
                time.sleep(0.25)
        ENV_LOCAL.write_text(f'DATABASE_URL="{NEW_URL.format(base)}"\nMAILER_DSN=smtp://mailpit:1025\n')
        check('courriels détournés pendant les essais, sauf la liste',
              len(received) == 2 and sorted(received[0][0]) == sorted(['essais@example.invalid', kept])
              and received[1][0] == ['essais@example.invalid'], f'reçus : {received}')
        # L'objet le dit quand un destinataire n'est pas dans la liste, pour que la copie d'un courriel retenu se
        # distingue de celle d'un courriel arrivé (TrialMailMarker)
        check("objet d'un courriel retenu marqué, pendant les essais",
              len(received) == 2 and not received[0][1].startswith('[ESSAIS')
              and received[1][1].startswith(f'[ESSAIS : NON ENVOYÉ À {diverted}] '), f'objets : {[r[1] for r in received]}')

        # Changer d'adresse ne déconnecte pas : un lien et un code partent vers la nouvelle, que le compte ne prend qu'une
        # fois le lien ouvert dans ce navigateur (Lou, 2026-12-14 ; dev/differences.md, "Connexion par un lien ou un code")
        user = Client(side, NEW_EMAIL, slug)
        changed = 'compte-essai-2@example.invalid'
        user.get(f'/{slug}/user/edit', form_of(user, f'/{slug}/user/edit').filled({'[email]': changed}))
        status, _, body = user.get(f'/{slug}/user/edit')
        stored = lambda: query(base, f"SELECT email FROM utilisateur WHERE email IN ('{NEW_EMAIL}', '{changed}')", NEW_SERVER)[0][0]
        before = stored()
        try:
            link = mailed_link(changed)
        except RuntimeError:
            link = ''
        check("changer d'adresse attend la confirmation, connecté",
              status == 200 and before == NEW_EMAIL and link and 'email-change-pending' in body.decode('utf-8', 'replace'),
              f"statut {status}, adresse en base {before}, lien {'envoyé' if link else 'absent'}")
        if link:
            user.get(link_path(link))
        after, status = stored(), user.get(f'/{slug}/user/edit')[0]
        check("le lien de la nouvelle adresse l'écrit, connecté", after == changed and status == 200,
              f'adresse en base {after}, statut {status}')

        # Le cookie de 30 jours, seul, reconnecte et note la dernière connexion
        boss = Client(side, manager, slug)
        query(base, f"UPDATE utilisateur SET derniereconnection = '2000-01-01' WHERE email = '{manager}'", NEW_SERVER)
        for cookie in [c for c in boss.jar if c.name != 'REMEMBERME']:
            boss.jar.clear(cookie.domain, cookie.path, cookie.name)
        status = boss.get(f'/{slug}/user/edit')[0]
        recent = query(base, f"""SELECT derniereconnection > now() - interval '5 minutes' FROM utilisateur
                                 WHERE email = '{manager}'""", NEW_SERVER)[0][0]
        check("le cookie reconnecte et note la connexion", status == 200 and recent == 't',
              f'statut {status}, date récente {recent}')

        # Depuis le portail, sans observatoire (dev/differences.md, « Connexion et inscription depuis le portail ») :
        # l'inscription crée le compte et son historique, sans observatoire, et son courriel porte un lien vers la
        # connexion du portail ; ce lien y ramène, connecté partout, sans prévenir aucun gestionnaire ; la
        # déconnexion du portail vaut partout ; une demande de lien depuis le portail y ramène aussi.
        email, guest = 'compte-portail@example.invalid', Client(side, None, slug)
        last = query(base, 'SELECT coalesce(max(id), 0) FROM historique', NEW_SERVER)[0][0]
        form = form_of(guest, '/user/new')
        status = guest.get('/user/new', form.filled({
            '[email]': email, '[prenom]': 'Camille', '[nom]': 'Portail', '[organisme]': 'INRAE',
            '[categorie]': form.choices('[categorie]')[:1]}))[0]
        logged = query(base, f"""SELECT count(*) FILTER (WHERE observatoire_id IS NULL), count(*) FROM historique
                                 WHERE id > {last}""", NEW_SERVER)[0]
        try:
            link = mailed_link(email)
        except RuntimeError:
            link = ''
        check('inscription depuis le portail', status == 302 and logged == ['1', '1'] and
              urllib.parse.urlsplit(link).path == '/login/link',
              f'statut {status}, historique sans observatoire {logged}, lien {urllib.parse.urlsplit(link).path or "absent"}')
        before = len(mail_messages())
        # Le lien, dans le navigateur de l'inscription, où il vaut ; sa page propose de continuer vers le portail
        user = guest
        status, _, body = user.get(link_path(link)) if link else (0, {}, b'')
        time.sleep(2)  # les courriels partent après la réponse (DeferredMailer)
        sent = len(mail_messages()) - before
        portal, home = page_lines(side.url, *user.get('/')), page_lines(side.url, *user.get(f'/{slug}/'))
        check('connexion depuis le portail, partout, sans prévenir de gestionnaire',
              status == 200 and b'href="/"' in body and sent == 0
              and {'T Camille Portail', 'A /logout'} <= set(portal) and f'A /{slug}/logout' in home,
              f"statut {status}, {sent} courriel(s), portail "
              f"{[l for l in portal if 'logout' in l or 'login' in l]}, observatoire {[l for l in home if 'logout' in l]}")
        user.get('/logout')
        home = page_lines(side.url, *user.get(f'/{slug}/'))
        # (le lien de connexion porte la page où revenir : ReturnPath, 2026-12-12)
        check('déconnexion depuis le portail, partout', any(l.startswith(f'A /{slug}/login') for l in home) and f'A /{slug}/logout' not in home,
              str([l for l in home if 'login' in l or 'logout' in l]))
        asker = Client(side, None, slug)
        token = dict(form_of(asker, '/login').fields).get('_csrf_token', '')
        status, headers, _ = asker.get('/login', urllib.parse.urlencode({'email': manager, '_csrf_token': token}).encode())
        try:
            link = mailed_link(manager)
        except RuntimeError:
            link = ''
        check('lien demandé depuis le portail', status == 302 and headers.get('Location', '').endswith('/login')
              and urllib.parse.urlsplit(link).path == '/login/link',
              f"statut {status} vers {headers.get('Location', '')}, lien {urllib.parse.urlsplit(link).path or 'absent'}")

        # Reconnecté par le cookie, une page refusée répond 403, sans renvoyer à la connexion
        plain = Client(side, NEW_EMAIL.replace('compte-essai', 'compte-html'), slug)
        for cookie in [c for c in plain.jar if c.name != 'REMEMBERME']:
            plain.jar.clear(cookie.domain, cookie.path, cookie.name)
        status = plain.get(f'/{slug}/admin/mesure/import')[0]
        check("page refusée par le cookie : 403", status == 403, f'statut {status}')

        # Les rôles suivent l'observatoire : gestionnaire ici, pas ailleurs (un gestionnaire qui n'administre
        # pas tous les observatoires). OTHU n'a qu'un observatoire, dont les gestionnaires sont administrateurs.
        local = query(base, f"""
            SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
              JOIN observatoire o ON o.id = r.observatoire_id
             WHERE r.valeur = 'gestionnaire' AND o.slug = '{slug}' AND u.roleadmin IS NULL
               AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""", NEW_SERVER)
        elsewhere = local and query(base, f"""
            SELECT o.slug FROM observatoire o WHERE NOT EXISTS (
                SELECT 1 FROM role r JOIN utilisateur u ON u.id = r.utilisateur_id
                 WHERE u.email = '{local[0][0]}' AND r.valeur = 'gestionnaire'
                   AND (r.observatoire_id = o.id OR r.site_id IN (SELECT id FROM siteexperimental
                                                                   WHERE observatoire_id = o.id)))
             ORDER BY o.id LIMIT 1""", NEW_SERVER)
        if elsewhere:
            boss = Client(side, local[0][0], slug)
            statuses = [boss.get(f'/{s}/admin/mesure/import')[0] for s in (slug, elsewhere[0][0], slug)]
            check("les rôles suivent l'observatoire", statuses == [200, 403, 200], f'statuts {statuses}')
        else:
            results["nouveau seul : les rôles suivent l'observatoire"] = [NO_CASE]

        # Un compte créé en console ne prévient pas les gestionnaires à sa première connexion
        subprocess.run([*console, 'security:users:create', 'Dominique', 'Console', 'console@example.invalid',
                        'FCT', 'non', '-n', '--env=prod'], capture_output=True)
        urllib.request.urlopen(urllib.request.Request(MAILPIT + '/api/v1/messages', method='DELETE'), timeout=60)
        Client(side, 'console@example.invalid', slug)
        time.sleep(2)
        subjects = [m['Subject'] for m in mail_messages()]
        check("compte créé en console : pas de courriel aux gestionnaires", not subjects, f'courriels {subjects}')

        # Les droits ne s'appliquent pas avec un jeton CSRF invalide
        boss = Client(side, manager, slug)
        right = f'/{slug}/user/right/{changed}'
        form = form_of(boss, right)
        before = query(base, "SELECT count(*) FROM role", NEW_SERVER)[0][0]
        status = boss.get(right, form.filled({'[_token]': 'faux', '[utilisateurChronique]': form.choices('[utilisateurChronique]')[:5]}))[0]
        after = query(base, "SELECT count(*) FROM role", NEW_SERVER)[0][0]
        check("droits sans jeton CSRF valide : rien ne change", before == after and status == 200,
              f'rôles {before} puis {after}, statut {status}')

        # La commande refuse un observatoire inconnu
        r = subprocess.run([*console, 'security:users:login-link', manager, 'INCONNU', '--env=prod'], capture_output=True)
        check("commande : observatoire inconnu refusé", r.returncode != 0, f'code {r.returncode}')

        results.update(favorite_checks(side, base))
        return results

    sides, checks = {}, {}
    for name, base in [('ancien', 'bdoh_accounts_old'), ('nouveau', 'bdoh_accounts_new')]:
        copy_base(template, base)
        urllib.request.urlopen(urllib.request.Request(MAILPIT + '/api/v1/messages', method='DELETE'), timeout=60)
        if name == 'ancien':
            side = SIDES['reference-17']
            with old_17_on(base, mailer_transport='smtp', mailer_host='mailpit', mailer_port='1025') as console:
                sides[name] = {**play(side, console, base), **snapshot(side, base)}
        else:
            side = SIDES['new']
            # Les limites de fréquence repartent de zéro : d'une comparaison à l'autre, elles compteraient
            subprocess.run([*side.console, 'cache:pool:clear', 'cache.rate_limiter'], check=True, capture_output=True)
            with new_on(base, template, 'MAILER_DSN=smtp://mailpit:1025') as console:
                sides[name] = {**play(side, console, base), **snapshot(side, base)}
                checks = new_only_checks(side, console, base)

    report = Report('accounts')
    # Les comptes créés, lus dans la copie de l'ancien (le nouveau change ensuite l'adresse du compte d'essai) : le
    # compte d'essai, puis les deux comptes de la console
    report.rules += expected.account_rules([row[0] for row in query('bdoh_accounts_old', f"""
        SELECT id FROM utilisateur WHERE email IN ('{NEW_EMAIL}', 'admin-y@example.invalid', 'admin-non@example.invalid')
         ORDER BY id""", NEW_SERVER)])
    for part in sides['ancien']:
        report.add(part, sides['ancien'][part], sides['nouveau'].get(part, []))
    for part, lines in checks.items():
        report.add(part, ['conforme'], lines)
    report.close()
    print(f'Les instances lisent de nouveau {template}. Les deux copies restent pour examen :'
          ' bdoh_accounts_old et bdoh_accounts_new.')


# --- Administration --------------------------------------------------------------------------------

FIRST = object()  # la première des valeurs que propose la liste du formulaire
OBSERVATORY_PICK = '''SELECT min(t.id) FROM {table} t JOIN observatoire o ON o.id = t.observatoire_id
                       WHERE o.slug = '{{slug}}' '''

# Les administrations portées, dans l'ordre du menu, sous le nom qui fait leurs adresses : la table
# qu'elles écrivent, les champs changés à l'édition et remplis à la création (la fin de leur nom,
# sans l'identifiant de formulaire de Sonata), et la requête qui choisit l'entité dont on ouvre les
# pages ({slug} : l'observatoire de la page), par défaut la première de la table. Sans « change »,
# l'édition n'est que renvoyée telle quelle ; sans « create », ni création ni suppression (routes
# retirées par l'administration) ; « nodelete » : création sans suppression ; « state » : la requête
# qui lit la table, quand elle a des colonnes que les deux côtés écrivent autrement (dates du moment,
# mots de passe) ; « also » : ses tables de liaison ; « more » : d'autres éditions, après « change ».
STATION_PICK = '''SELECT min(s.id) FROM station s JOIN stations_sites ss ON ss.station_id = s.id
                   JOIN siteexperimental se ON se.id = ss.site_id JOIN observatoire o ON o.id = se.observatoire_id
                  WHERE o.slug = '{slug}' '''

CHRONIQUE_PICK = "SELECT min(c.id) FROM (" + CHRONIQUES.replace('{', '{{').replace('}', '}}') + \
                 ") c WHERE c.slug = '{{slug}}' AND c.dtype LIKE '{dtype}'"

ADMINS = {
    'observatoire': {'table': 'observatoire', 'also': ['observatoires_data_manager'],
                     'pick': "SELECT id FROM observatoire WHERE slug = '{slug}'",
                     'change': {'[titreEn]': 'Observatory (test)'},
                     'more': [('lien sans protocole', {'[lien]': 'www.inrae.fr'})]},
    'siteexperimental': {'table': 'siteexperimental', 'pick': OBSERVATORY_PICK.format(table='siteexperimental'),
                         'change': {'[descriptionEn]': '<p>Site (test)</p>'}, 'create': {'[nom]': 'Site d’essai'}},
    'station': {'table': 'station', 'also': ['stations_sites'], 'pick': STATION_PICK,
                'change': {'[commentaireEn]': 'Station (test)'},
                'create': {'[nom]': 'Station d’essai', '[code]': 'ESSAI', '[sites]': FIRST, '[altitude]': '123.4567',
                           '[latitude]': '45.1', '[longitude]': '4.9'}},
    'chronique': {'table': 'chronique', 'state': STATE_QUERIES['chronique'], 'pick': CHRONIQUE_PICK.format(dtype='%')},
    'chroniquecontinue': {'table': 'chronique', 'state': STATE_QUERIES['chronique'],
                          'also': ['echantillonnagesortielicite_chronique', 'optionechantillonnagesortie_chronique'],
                          'pick': CHRONIQUE_PICK.format(dtype='continue'), 'change': {'[libelleEn]': 'Time series (test)'},
                          'create': {'[station]': FIRST, '[parametre]': FIRST, '[code]': 'ESSAI', '[libelle]': 'Essai',
                                     '[libelleEn]': 'Test', '[genealogie]': 'Essai', '[genealogieEn]': 'Test',
                                     '[milieu]': FIRST, '[unite]': FIRST, '[echantillonnage]': FIRST}},
    'chroniquediscontinue': {'table': 'chronique', 'state': STATE_QUERIES['chronique'],
                             'pick': CHRONIQUE_PICK.format(dtype='discontinue'),
                             'change': {'[libelleEn]': 'Time series (test)'}},
    'chroniquecalculee': {'table': 'chronique', 'state': STATE_QUERIES['chronique'],
                          'pick': CHRONIQUE_PICK.format(dtype='calculee'), 'change': {'[libelleEn]': 'Time series (test)'}},
    'chroniqueconvertie': {'table': 'chronique', 'state': STATE_QUERIES['chronique'],
                           'pick': CHRONIQUE_PICK.format(dtype='convertie'), 'change': {'[libelleEn]': 'Time series (test)'}},
    'dataset': {'table': 'dataset', 'pick': OBSERVATORY_PICK.format(table='dataset'),
                'also': ['topic_category_dataset', 'criteria_geology_dataset', 'criteria_climat_dataset',
                         'data_manager_dataset', 'principal_investigator_dataset', 'data_collector_dataset',
                         'project_member_dataset'],
                'change': {'[titreEn]': 'Dataset (test)'}},
    'bareme': {'table': 'bareme', 'pick': OBSERVATORY_PICK.format(table='bareme')},
    'jeuqualite': {'table': 'jeuqualite'},
    'echantillonnage': {'table': 'echantillonnage'},
    'pasechantillonnage': {'table': 'pasechantillonnage'},
    'familleparametres': {'table': 'familleparametres', 'change': {'[nomEn]': 'Family (test)'},
                          'create': {'[nom]': 'Famille d’essai', '[nomEn]': 'Test family', '[prefix]': 'ESS'}},
    'typeparametre': {'table': 'typeparametre', 'also': ['parametres_unites'], 'change': {'[nomEn]': 'Type (test)'},
                      'create': {'[nom]': 'Type d’essai', '[nomEn]': 'Test type', '[code]': 'ESSAI',
                                 '[familleParametres]': FIRST}},
    'unite': {'table': 'unite', 'change': {'[libelleEn]': 'unit (test)'},
              'create': {'[libelle]': 'unité d’essai', '[libelleEn]': 'test unit'}},
    'typefunding': {'table': 'typefunding', 'change': {'[nom]': 'Financeur (essai)'},
                    'create': {'[nom]': 'Financeur d’essai'}},
    'dataconstraint': {'table': 'dataconstraint', 'change': {'[nom]': 'Contrainte (essai)'},
                       'create': {'[nom]': 'Contrainte d’essai'}},
    'criteriaclimat': {'table': 'criteriaclimat', 'change': {'[nom]': 'Climat (essai)'},
                       'create': {'[nom]': 'Climat d’essai'}},
    'criteriageology': {'table': 'criteriageology', 'change': {'[nom]': 'Géologie (essai)'},
                        'create': {'[nom]': 'Géologie d’essai'}},
    'bassin': {'table': 'bassin', 'pick': OBSERVATORY_PICK.format(table='bassin'), 'change': {'[nom]': 'Bassin (essai)'}},
    'courseau': {'table': 'courseau', 'pick': OBSERVATORY_PICK.format(table='courseau'),
                 'change': {'[nom]': 'Cours d’eau (essai)'}},
    'commune': {'table': 'commune', 'change': {'[nom]': 'Commune (essai)'},
                'create': {'[nom]': 'Commune d’essai', '[codePostal]': '00000', '[codeInsee]': '00000'}},
    'doi': {'table': 'doi', 'pick': OBSERVATORY_PICK.format(table='doi'), 'change': {'[descriptionEn]': 'DOI (test)'},
            'create': {'[identifiant]': '10.0000/essai', '[description]': 'DOI d’essai', '[descriptionEn]': 'test DOI'}},
    'milieu': {'table': 'milieu', 'change': {'[nom]': 'Milieu (essai)'}, 'create': {'[nom]': 'Milieu d’essai'}},
    'topiccategory': {'table': 'topiccategory', 'change': {'[nom]': 'Catégorie (essai)'},
                      'create': {'[nom]': 'Catégorie d’essai'}},
    'inspiretheme': {'table': 'inspiretheme', 'change': {'[nom]': 'Thème (essai)'}, 'create': {'[nom]': 'Thème d’essai'}},
    'theiacategories': {'table': 'theiacategories', 'change': {'[nom]': 'Correspondance (essai)'},
                        'create': {'[milieu]': FIRST, '[familleParametre]': FIRST, '[nom]': 'Correspondance d’essai',
                                   '[uriOzcarTheia]': 'https://w3id.org/ozcar-theia/essai'}},
    'personnetheia': {'table': 'personnetheia', 'change': {'[prenom]': 'Camille'},
                      'create': {'[nom]': 'Essai', '[prenom]': 'Camille', '[email]': 'personne-essai@example.invalid',
                                 '[partenaire]': FIRST}},
    'partenaire': {'table': 'partenaire', 'pick': OBSERVATORY_PICK.format(table='partenaire'),
                   'change': {'[scanR]': 'essai'},
                   'more': [('lien sans protocole', {'[lien]': 'www.inrae.fr'}),
                            ('lien en javascript', {'[lien]': 'javascript:alert(1)'})],
                   'create': {'[nom]': 'Partenaire d’essai', '[iso]': 'FR', '[estFinanceur]': '0',
                              '[typeFundings]': FIRST}},
    # Un compte que l'administrateur peut modifier : pas un compte technique (OTHU en a dès son premier compte)
    'utilisateur': {'table': 'utilisateur', 'state': ACCOUNT_QUERIES['utilisateur'], 'nodelete': True,
                    'pick': "SELECT min(id) FROM utilisateur WHERE roleadmin IS DISTINCT FROM 'TECH'",
                    # Ni téléphone ni adresse dans le nouveau (Lou, 2026-11-23) : l'organisme, que les deux ont
                    'change': {'[organisme]': 'INRAE, RiverLy'},
                    'create': {'[email]': 'compte-admin@example.invalid', '[prenom]': 'Camille', '[nom]': 'Essai',
                               '[organisme]': 'INRAE', '[categorie]': FIRST}},
    'categorie': {'table': 'categorie'},
    'objectifrecherche': {'table': 'objectifrecherche'},
    'typetravaux': {'table': 'typetravaux'},
}


def admin_profiles(base):
    """Les comptes des pages de l'administration, chacun avec les observatoires où il est gestionnaire
    (ses rôles ne donnent de droits sur les données que là), du plus fourni au moins fourni : un
    administrateur fonctionnel, et un gestionnaire qui n'est que gestionnaire (celui de « pages » est
    aussi administrateur), sur un seul observatoire ; enfin un administrateur technique, à qui tout est
    permis, sur les observatoires du premier. Les bases de production n'en ont pas : run_admin donne ce
    rôle, dans ses deux copies, au deuxième administrateur fonctionnel. Une base dont les gestionnaires
    d'observatoire sont tous administrateurs (OTHU) n'a pas de profil « gestionnaire »."""
    active = "(u.finacces IS NULL OR u.finacces > now())"
    tables = ['bassin', 'courseau', 'doi', 'partenaire', 'siteexperimental', 'dataset', 'bareme']
    richness = ' + '.join([*(f'(SELECT count(*) FROM {t} WHERE observatoire_id = o.id)' for t in tables),
                           f"(SELECT count(*) FROM ({CHRONIQUES}) c WHERE c.slug = o.slug)"])
    admin, uid = query(base, f"""SELECT u.email, u.id FROM utilisateur u WHERE u.roleadmin = 'FCT' AND {active}
                                  ORDER BY u.id LIMIT 1""", NEW_SERVER)[0]
    slugs = [r[0] for r in query(base, f"""
        SELECT o.slug FROM observatoire o JOIN role r ON r.observatoire_id = o.id
         WHERE r.utilisateur_id = {uid} AND r.valeur = 'gestionnaire' ORDER BY {richness} DESC, o.id""", NEW_SERVER)]
    managers = query(base, f"""
        SELECT u.email, o.slug FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
          JOIN observatoire o ON o.id = r.observatoire_id
         WHERE u.roleadmin IS NULL AND {active} AND r.valeur = 'gestionnaire' ORDER BY u.id, o.id LIMIT 1""",
                     NEW_SERVER)
    tech, = query(base, f"""SELECT u.email FROM utilisateur u WHERE u.roleadmin = 'FCT' AND {active}
                             ORDER BY u.id OFFSET 1 LIMIT 1""", NEW_SERVER)[0]
    found = {'administrateur': (admin, slugs)}
    if managers:
        found['gestionnaire'] = (managers[0][0], [managers[0][1]])
    found['administrateur technique'] = (tech, slugs)
    return found


# Une station de plusieurs sites, et un compte actif qui ne gère que l'un d'eux (ni les autres, ni
# l'observatoire), avec l'observatoire de la page : le formulaire ne lui propose pas les autres sites.
SITE_MANAGER_OF_ONE = """
    SELECT ss.station_id, u.email, o.slug FROM stations_sites ss
      JOIN siteexperimental s ON s.id = ss.site_id JOIN observatoire o ON o.id = s.observatoire_id
      JOIN role r ON r.site_id = ss.site_id AND r.dtype = 'site' AND r.valeur = 'gestionnaire'
      JOIN utilisateur u ON u.id = r.utilisateur_id AND (u.finacces IS NULL OR u.finacces > now())
     WHERE ss.station_id IN (SELECT station_id FROM stations_sites GROUP BY 1 HAVING count(*) > 1)
       AND NOT EXISTS (SELECT 1 FROM role r2 WHERE r2.utilisateur_id = u.id AND r2.valeur = 'gestionnaire'
                         AND (r2.observatoire_id = o.id OR r2.site_id IN (
                              SELECT site_id FROM stations_sites WHERE station_id = ss.station_id AND site_id <> ss.site_id)))
     ORDER BY 1, 2 LIMIT 1"""


# Les contrôleurs à part de l'administration, sous le nom que --only reconnaît dans leurs adresses,
# et les tables qu'ils écrivent (lues par la requête de STATE_QUERIES ou d'OTHER_STATE).
OTHERS = {'colors': ['jeuqualite', 'qualite'],
          'conversion': ['chronique', 'conversion', 'jeuconversion', 'jms_jobs', 'jms_job_related_entities'],
          'fillingrate': ['jms_jobs', 'jms_job_related_entities'],
          'historique': [],
          # Pages d'autres modules, ouvertes ici pour chaque profil (voir GUARDED)
          'mesure': [], 'controle': [], 'transformation': [], 'shape': [], 'user': []}
# Les premières pages des contrôleurs gardés par une expression (#[IsGranted]) : l'ancien @Security
# l'évaluait sans les voteurs, et le super administrateur ne passait pas outre (SuperAdminVoter).
GUARDED = ['/admin/mesure/import', '/admin/controle/import', '/admin/transformation', '/admin/shape/import',
           '/user/all']
OTHER_STATE = {
    'jeuqualite': "SELECT to_jsonb(j)::text FROM jeuqualite j ORDER BY j.id",
    'qualite': "SELECT to_jsonb(q)::text FROM qualite q ORDER BY q.id",
    'conversion': "SELECT to_jsonb(c)::text FROM conversion c ORDER BY c.id",
    'jeuconversion': "SELECT (to_jsonb(j) - 'datecreation')::text FROM jeuconversion j ORDER BY j.id",
}
# Les chroniques converties qu'ouvre la page de la conversion : sans conversion (configuration
# incomplète relevée par l'inspection des bases), avec une chronique fille, sans fille.
CONVERTED = {
    'sans conversion': "NOT EXISTS (SELECT 1 FROM conversion cv WHERE cv.sortie_id = c.id)",
    'avec fille': """EXISTS (SELECT 1 FROM conversion cv WHERE cv.sortie_id = c.id)
                     AND EXISTS (SELECT 1 FROM transformation t WHERE t.entree_id = c.id)""",
    'sans fille': """EXISTS (SELECT 1 FROM conversion cv WHERE cv.sortie_id = c.id)
                     AND NOT EXISTS (SELECT 1 FROM transformation t WHERE t.entree_id = c.id)""",
}


def converted(base, rule):
    """La première chronique convertie qui suit la règle, avec son observatoire."""
    rows = query(base, f"SELECT c.id, c.slug FROM ({CHRONIQUES}) c WHERE c.dtype = 'convertie' AND {CONVERTED[rule]}"
                       " ORDER BY c.id LIMIT 1", NEW_SERVER)
    return rows[0] if rows else (None, None)


def other_pages(base, slugs):
    """Les pages des contrôleurs à part pour un compte dont slugs sont les observatoires, en (observatoire
    de la page, adresse sous l'observatoire) : les couleurs, sans jeu de qualité puis de chacun ; la
    conversion, sans chronique puis de chaque chronique de CONVERTED, ouverte dans son observatoire s'il
    est du compte, comme l'édition des chroniques à configuration incomplète ; l'historique de l'année la plus récente, des deux derniers mois, de l'année la plus
    ancienne et d'une année que la liste n'a pas."""
    slug = slugs[0]
    pages = [(slug, '/admin/colors')]
    pages += [(slug, f'/admin/colors/{j}') for j, in query(base, 'SELECT id FROM jeuqualite ORDER BY id', NEW_SERVER)]
    pages.append((slug, '/admin/conversion'))
    pages += [(slug, path) for path in GUARDED]
    for rule in CONVERTED:
        cid, cslug = converted(base, rule)
        if cid:
            pages.append((cslug if cslug in slugs else slug, f'/admin/conversion/{cid}'))
    # Le formulaire d'édition des configurations incomplètes (voir page_cases)
    for cid, cslug, dtype in query(base, f"""
            SELECT DISTINCT ON (c.dtype) c.id, c.slug, c.dtype FROM ({CHRONIQUES}) c JOIN chronique ch ON ch.id = c.id
             WHERE (c.dtype = 'calculee' AND ch.premiereentree_id IS NULL)
                OR (c.dtype = 'convertie' AND ch.conversion_id IS NULL) ORDER BY c.dtype, c.id""", NEW_SERVER):
        pages.append((cslug if cslug in slugs else slug, f'/admin/chronique{dtype}/{cid}/edit'))
    oldest = query(base, f"""SELECT coalesce(min(extract(year FROM h.date))::int, 2000) FROM historique h
                              JOIN observatoire o ON o.id = h.observatoire_id WHERE o.slug = '{slug}'""",
                   NEW_SERVER)[0][0]
    pages += [(slug, '/historique'), (slug, '/historique/recent'), (slug, f'/historique?year={oldest}'),
              (slug, '/historique?year=1899')]
    return pages


def today_lines(lines):
    """Les dates du jour dans une page de l'historique : celles des connexions de la comparaison elle-même,
    et la date de début d'un barème qui n'en a pas, que Twig remplace par celle du moment (filtre date
    d'une valeur nulle). Aucune date de la base n'est du jour."""
    days = {datetime.date.today(), datetime.datetime.now(datetime.timezone.utc).date()}
    marks = [d.strftime('%d/%m/%Y') for d in days] + [d.isoformat() for d in days]
    out, time_follows = [], False
    for line in lines:
        if time_follows and re.fullmatch(r'T \d\d:\d\d:\d\d', line):
            line = 'T <heure>'
        time_follows = False
        if any(mark in line for mark in marks):
            line = re.sub(r'\d\d:\d\d:\d\d', '<heure>', re.sub(r'data-order=\d+', 'data-order=<date>', line))
            for mark in marks:
                line = line.replace(mark, '<aujourd’hui>')
            time_follows = line == 'T <aujourd’hui>'
        out.append(line)
    return out


def redirect_lines(site, status, headers):
    """Le statut d'une réponse et l'adresse où elle renvoie, sous la forme des pages. Sonata 4 renvoie
    à une liste avec ses filtres du moment, Sonata 3 sans eux (dev/differences.md, « Administration
    sur Sonata 4 ») : ils ne comptent pas."""
    location = headers.get('Location', '').replace(site, '<site>')
    for pattern, repl in NORMALIZE:
        location = pattern.sub(repl, location)
    location = QUERY.sub(lambda m: m.group(1) + canonical_query(m.group(2)), location)
    location = re.sub(r'(/list)\?(filter%5B\w+%5D=[^&]*&?)+$', r'\1', location)
    return [f'statut {status}', f'redirection {location}']


# Les fichiers joints que cite la base (logos, photos, conditions d'utilisation) : la base vient de la production, pas ses fichiers,
# et un formulaire qui cite un fichier absent est refusé (« Le fichier n'a pas été trouvé »), des deux
# côtés : l'enregistrement d'un observatoire ou d'un partenaire n'était pas joué.
WEB_ROOTS = [OUT.parent / 'app-17' / 'web', HERE.parent.parent / 'public']
ATTACHED_FILES = '''
    SELECT DISTINCT path FROM (SELECT unnest(ARRAY[pathlogo, pathphotoprincipale, pathphotosecondaire,
                                                  conditionsutilisation]) AS path
                                 FROM observatoire UNION ALL SELECT pathlogo FROM partenaire) p
     WHERE path LIKE 'uploads/%' AND path NOT LIKE '%..%' '''
PDF = b'%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n'
GIF = b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'


# Ce que l'administration écrit à côté du code : les fichiers joints, et les thèmes compilés des observatoires
WRITTEN_DIRS = ['uploads', 'css/themes']


@contextlib.contextmanager
def attached_files(base):
    """Un fichier de remplacement (une image GIF d'un pixel, ou un PDF vide pour les conditions
    d'utilisation, dont le formulaire vérifie le type) pour chaque fichier joint de la base qui manque,
    dans les deux instances, le temps du bloc. À la fin, les dossiers que l'administration écrit
    (WRITTEN_DIRS) redeviennent ce qu'ils étaient : ce qu'elle a téléversé part, ce qu'elle a effacé
    revient, et un thème recompilé aux couleurs d'une copie de la base reprend celles d'avant."""
    before = {}
    for root in WEB_ROOTS:
        for folder in WRITTEN_DIRS:
            for target in (root / folder).rglob('*'):
                if target.is_file():
                    before[target] = target.read_bytes()
    for path, in query(base, ATTACHED_FILES, NEW_SERVER):
        for root in WEB_ROOTS:
            target = root / path
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(PDF if path.endswith('.pdf') else GIF)
    try:
        yield
    finally:
        for root in WEB_ROOTS:
            for folder in WRITTEN_DIRS:
                for target in sorted((root / folder).rglob('*'), reverse=True):
                    if target.is_file() and target not in before:
                        target.unlink()
                    elif target.is_dir():
                        with contextlib.suppress(OSError):  # le dossier, s'il est vide
                            target.rmdir()
        for target, content in before.items():
            if not target.is_file() or target.read_bytes() != content:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)


NAMED_COLORS = {'white': '#ffffff', 'black': '#000000'}


def css_lines(text):
    """Une feuille de style, une règle par ligne, sous une écriture commune : less.php 5.5 écrit autrement
    que less.php 1.7 la même règle (espaces, casse et forme courte des couleurs, zéro avant la virgule,
    « white » pour #fff ; dev/differences.md, « Thèmes des observatoires »)."""
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r' ?([:;,>{}()]) ?', r'\1', text).replace(';}', '}')
    text = re.sub(r'#[0-9A-Fa-f]{3,8}\b', lambda m: m.group(0).lower(), text)
    text = re.sub(r'#([0-9a-f])([0-9a-f])([0-9a-f])\b', r'#\1\1\2\2\3\3', text)
    text = re.sub(r'(?<![\w.])0\.(\d)', r'.\1', text)
    text = re.sub(r'(?<=[:\s,(])(white|black)\b', lambda m: NAMED_COLORS[m.group(1)], text)
    return [f'{m.group(1).strip()} {{{m.group(2)}}}' for m in re.finditer(r'([^{}]+)\{([^{}]*)\}', text)]


def palette(color):
    """Les couleurs d'un thème tirées de sa couleur primaire, comme CssManager::palette, écrit à part pour le vérifier :
    la couleur assombrie jusqu'au contraste de 4,5 sur blanc (WCAG 2), une teinte pâle, un filet."""
    rgb = [int(color.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)]
    if color.lower() == '#003a80':
        rgb = [0x27, 0x56, 0x62]
    mix = lambda a, b, t: [x * (1 - t) + y * t for x, y in zip(a, b)]
    lin = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    lum = lambda c: sum(k * lin(v / 255) for k, v in zip((0.2126, 0.7152, 0.0722), c))
    ink = rgb
    while (1.05) / (lum(ink) + 0.05) < 4.5:
        ink = mix(ink, [0, 0, 0], 0.06)
    hexa = lambda c: '#' + ''.join(f'{int(v + 0.5):02x}' for v in c)  # arrondi de PHP, au plus loin de zéro
    return {'ink': hexa(ink), 'tint': hexa(mix(rgb, [255] * 3, 0.9)), 'line': hexa(mix(rgb, [255] * 3, 0.6))}


def theme_verdict(rules, color):
    """Ce qui manque à une feuille de thème (css_lines) pour appliquer la couleur choisie partout."""
    want = palette(color)
    expected = {'.navbar-default': f"background-color:{want['ink']}", '.navbar-inverse': f"background-color:{want['tint']}",
                'h1,.sonata-bc h1': f"color:{want['ink']}", '.box': f"border:1px solid {want['line']}",
                '#footer': f"border-top:1px solid {want['line']}", 'a,.btn-link': f"color:{want['ink']}",
                'a.bdoh-brand': f"color:{want['ink']}"}
    found = {}
    for rule in rules:
        selector, _, body = rule.partition(' {')
        found.setdefault(selector, []).append(body)
    return [f'{selector} : {wanted} attendu' for selector, wanted in expected.items()
            if not any(wanted in body for body in found.get(selector, []))]


def run_admin(args):
    """L'administration (module 6), par l'ancien code sur le nouveau serveur et par le nouveau, chacun sur
    sa copie de BASE. Pour chaque administration portée (ADMINS), au nom d'un administrateur et d'un
    gestionnaire : la liste, la création, l'édition et la suppression de son entité, sans rien
    envoyer ; puis, au nom de l'administrateur, l'édition renvoyée telle quelle, une édition qui
    change un champ, une création et la suppression de ce qui a été créé, avec les pages où elles
    renvoient ; enfin l'état des tables écrites et l'historique."""
    template = args.base
    historique = query(template, 'SELECT coalesce(max(id), 0) FROM historique', NEW_SERVER)[0][0]
    admins = {name: spec for name, spec in ADMINS.items() if args.only in name}
    others = [name for name in OTHERS if args.only in name]
    accounts = admin_profiles(template)
    bases = {'ancien': 'bdoh_admin_old', 'nouveau': 'bdoh_admin_new'}
    for base in bases.values():
        copy_base(template, base)
        query(base, f"UPDATE utilisateur SET roleadmin = 'TECH' WHERE email = '{accounts['administrateur technique'][0]}'",
              NEW_SERVER)

    def first(base, spec, slugs):
        """L'observatoire de la page et l'entité à ouvrir : le premier des observatoires du compte qui en
        a une, sinon le premier, sans entité."""
        for slug in slugs:
            sql = spec.get('pick', f"SELECT min(id) FROM {spec['table']}").format(slug=slug)
            cid = query(base, sql, NEW_SERVER)[0][0]
            if cid:
                return slug, cid
        return slugs[0], ''

    def play(side, base):
        parts = {}
        urllib.request.urlopen(urllib.request.Request(MAILPIT + '/api/v1/messages', method='DELETE'), timeout=60)
        clients = {}

        def client_for(email, slug):
            """Un navigateur par compte et par observatoire : l'ancien fige les rôles de la session sur
            l'observatoire de la connexion."""
            if (email, slug) not in clients:
                clients[email, slug] = Client(side, email, slug)
            return clients[email, slug]

        if 'gestionnaire' not in accounts:
            parts['gestionnaire : pages de l’administration'] = [NO_CASE]
        for profile, (email, slugs) in accounts.items():
            client = client_for(email, slugs[0])
            parts[f'{profile} /{slugs[0]}/admin/dashboard'] = page_lines(side.url, *client.get(f'/{slugs[0]}/admin/dashboard'))
            # Pas d'export dans l'administration (Extension/NoExportExtension)
            if 'utilisateur' in admins:
                path = f'/{slugs[0]}/admin/utilisateur/export?format=csv'
                parts[f'{profile} {path}'] = redirect_lines(side.url, *client.get(path)[:2])
            for name, spec in admins.items():
                slug, cid = first(base, spec, slugs)
                client = client_for(email, slug)
                root = f'/{slug}/admin/{name}'
                paths = [f'{root}/list', f'{root}/create']
                if cid:
                    paths += [f'{root}/{cid}/edit', f'{root}/{cid}/delete']
                for path in paths:
                    parts[f'{profile} {path}'] = page_lines(side.url, *client.get(path))
            for slug, path in other_pages(base, slugs):
                if any(f'/{name}/' in path + '/' or f'/{name}?' in path for name in [*others, *admins]):
                    lines = page_lines(side.url, *client_for(email, slug).get(f'/{slug}{path}'))
                    parts[f'{profile} /{slug}{path}'] = today_lines(lines) if path.startswith('/historique') else lines

        email, slugs = accounts['administrateur']

        def send(path, action, values, button, token=True, who=None):
            """Un formulaire de la page, envoyé comme par un navigateur, et la page où il renvoie. Sans
            button, aucun bouton n'est envoyé ; sans token, le formulaire part sans le
            jeton CSRF que les couleurs et la conversion tirent eux-mêmes ; who : un autre compte que
            l'administrateur."""
            client = client_for(who or email, path.split('/')[1])
            form = form_of(client, path, action)
            if form.url is None:
                return [f'pas de formulaire {action} : {path}']
            if not token:
                form.fields = [f for f in form.fields if not f[0].startswith('CSRFToken')]
            values = {k: (form.choices(k)[:1] or [''])[0] if v is FIRST else v for k, v in values.items()}
            body = form.filled(values)
            # Le bouton qu'un navigateur enverrait : aucun si ceux du formulaire n'ont pas de nom (Sonata 4 décide de la page
            # suivante d'après ce nom : sans lui, une suppression renvoyait à l'édition de l'entité supprimée)
            if button and form.buttons:
                button = button if button in form.buttons else form.buttons[0]
                body += b'&' + urllib.parse.urlencode({button: ''}).encode()
            status, headers, _ = client.get(form.url, body, {'Referer': side.url + path})
            lines = redirect_lines(side.url, status, headers)
            location = headers.get('Location', '').replace(side.url, '')
            return lines + (['== page suivante', *page_lines(side.url, *client.get(location))] if location else [])

        def send_files(path, action, values, files, button, who=None):
            """Comme send, avec des fichiers, en multipart/form-data : files, {fin du nom du champ : (nom, contenu)}."""
            client = client_for(who or email, path.split('/')[1])
            form = form_of(client, path, action)
            if form.url is None:
                return [f'pas de formulaire {action} : {path}']
            values = {k: (form.choices(k)[:1] or [''])[0] if v is FIRST else v for k, v in values.items()}
            fields = urllib.parse.parse_qsl(form.filled(values).decode(), keep_blank_values=True)
            names = {key: next(n for n in sorted(form.names) if FormFields.match(n, key)) for key in files}
            fields = [f for f in fields if f[0] not in names.values()]
            if button and form.buttons:
                fields.append((button if button in form.buttons else form.buttons[0], ''))
            body, kind = multipart(fields, {names[key]: content for key, content in files.items()})
            status, headers, _ = client.get(form.url, body, {'Content-Type': kind, 'Referer': side.url + path})
            lines = redirect_lines(side.url, status, headers)
            location = headers.get('Location', '').replace(side.url, '')
            return lines + (['== page suivante', *page_lines(side.url, *client.get(location))] if location else [])

        for name, spec in admins.items():
            slug, cid = first(base, spec, slugs)
            root = f'/{slug}/admin/{name}'
            if not cid:
                continue
            parts[f'{name} : édition renvoyée telle quelle'] = send(
                f'{root}/{cid}/edit', f'/{name}/{cid}/edit', {}, 'btn_update_and_edit')
            if 'change' in spec:
                parts[f'{name} : édition'] = send(f'{root}/{cid}/edit', f'/{name}/{cid}/edit', spec['change'],
                                                 'btn_update_and_edit')
            for label, values in spec.get('more', []):
                parts[f'{name} : {label}'] = send(f'{root}/{cid}/edit', f'/{name}/{cid}/edit', values,
                                                 'btn_update_and_edit')
            if 'create' in spec:
                parts[f'{name} : création'] = send(f'{root}/create', f'/{name}/create', spec['create'],
                                                  'btn_create_and_edit')
                if not spec.get('nodelete'):
                    created = query(base, f"SELECT max(id) FROM {spec['table']}", NEW_SERVER)[0][0]
                    parts[f'{name} : suppression'] = send(f'{root}/{created}/delete', f'/{name}/{created}/delete',
                                                         {}, 'btn_delete')
        parts.update(other_writes(send, base, client_for(email, slugs[0]), slugs))
        parts.update(file_writes(send, send_files, base, side, slugs[0]))
        parts.update(theme_writes(send, base, side, client_for(email, slugs[0]), slugs[0]))
        parts.update(limit_writes(send, base, client_for, slugs))
        parts.update(geography_writes(send, base, side, client_for))
        time.sleep(2)  # les courriels du nouveau partent après la réponse (DeferredMailer)
        parts['courriels'] = [line.replace(side.url, '<site>') for line in mail_lines()]
        for name, spec in sorted(admins.items(), key=lambda item: item[1]['table']):
            sql = spec.get('state', f"SELECT to_jsonb(t)::text FROM {spec['table']} t ORDER BY t.id")
            # Symfony 7 écrit les fins de ligne des champs de texte long en \n, Symfony 2 telles que le
            # navigateur les envoie, en \r\n (dev/differences.md, « Fins de ligne des textes longs »)
            parts[f"état {spec['table']}"] = ['\t'.join(row).replace('\\r\\n', '\\n')
                                             for row in query(base, sql, NEW_SERVER)]
        for table in sorted({t for spec in admins.values() for t in spec.get('also', [])}):
            parts[f'état {table}'] = ['\t'.join(row) for row in query(
                base, f"SELECT to_jsonb(t)::text FROM {table} t ORDER BY 1", NEW_SERVER)]
        for table in sorted({t for name in others for t in OTHERS[name]} - {f[5:] for f in parts if f.startswith('état ')}):
            parts[f'état {table}'] = (['\t'.join(row) for row in query(base, OTHER_STATE[table], NEW_SERVER)]
                                      if table in OTHER_STATE else state_lines(base, historique, [table])[table])
        parts['état historique'] = state_lines(base, historique, ['historique'])['historique']
        parts['état des autres tables'] = other_tables_lines(base, {f[5:] for f in parts if f.startswith('état ')})
        if side.login_link:
            checks.update(new_only(send, send_files, base, client_for))
        return parts

    def other_writes(send, base, client, slugs):
        """Les écritures des contrôleurs à part, au nom de l'administrateur : les couleurs du premier jeu
        de qualité affectable, enregistrées telles quelles, changées (dont des valeurs refusées, que le
        contrôleur remplace par les valeurs par défaut), sans jeton CSRF, pour un simple changement de
        jeu, pour un jeu non affectable ; la conversion de chaque chronique de CONVERTED de ses
        observatoires ; le taux de remplissage d'une chronique continue, sans chronique, d'une chronique
        inconnue."""
        parts = {}
        slug = slugs[0]
        if 'colors' in others:
            jeu = query(base, 'SELECT min(id) FROM jeuqualite WHERE estaffectable', NEW_SERVER)[0][0]
            qualite = query(base, f"SELECT min(id) FROM qualite WHERE jeu_id = {jeu} AND code <> 'gap'", NEW_SERVER)[0][0]
            other = query(base, 'SELECT min(id) FROM jeuqualite WHERE NOT estaffectable', NEW_SERVER)[0][0]
            page, action = f'/{slug}/admin/colors/{jeu}', '/admin/colors'
            for label, values, token in [
                ('telles quelles', {}, True),
                ('changées', {f'colorId_{qualite}': '#12ab34', f'thicknessId_{qualite}': '3',
                              f'checkpointColorId_{jeu}': '#00FF00', f'discontinuousSizeId_{jeu}': '7',
                              f'checkpointShapeId_{jeu}': 'triangle', f'checkpointSizeId_{jeu}': '99'}, True),
                ('sans jeton CSRF', {f'colorId_{qualite}': '#000000'}, False),
                ('changement de jeu seulement', {'jeuQualiteChanged': 'jeuQualiteChanged',
                                                 f'colorId_{qualite}': '#000000'}, True),
                ('jeu non affectable', {'jeuQualiteId': str(other)}, True),
            ]:
                parts[f'couleurs : {label}'] = send(page, action, values, None, token)
        if 'conversion' in others:
            for rule, cases in {
                'sans conversion': [('création', {'chroniqueMereId': FIRST, 'paramConversion': '60'}, True)],
                'avec fille': [('telle quelle', {}, True)],
                'sans fille': [('telle quelle', {}, True),
                               ('changée', {'paramConversion': '1234', 'genealogie': 'Généalogie (essai)'}, True),
                               ('paramètre invalide', {'paramConversion': 'abc'}, True),
                               ('paramètre vide', {'paramConversion': ''}, True),
                               ('sans jeton CSRF', {'paramConversion': '30'}, False)],
            }.items():
                cid, cslug = converted(base, rule)
                if not cid:
                    parts[f'conversion, {rule}'] = [NO_CASE]
                elif cslug in slugs:
                    for label, values, token in cases:
                        parts[f'conversion, {rule} : {label}'] = send(
                            f'/{cslug}/admin/conversion/{cid}', '/admin/conversion', values, None, token)
        if 'fillingrate' in others:
            cid = query(base, CHRONIQUE_PICK.format(dtype='continue').format(slug=slug), NEW_SERVER)[0][0]
            for label, params in [('chronique continue', f'?id={cid}'), ('sans chronique', ''),
                                  ('chronique inconnue', '?id=999999999')]:
                status, headers, _ = client.get(f'/{slug}/admin/fillingrate{params}')
                parts[f'taux de remplissage : {label}'] = redirect_lines(client.side.url, status, headers)
        return parts

    def recorded(base, table, column, oid):
        """Le chemin qu'une fiche enregistre pour un fichier joint."""
        return query(base, f"SELECT coalesce({column}, '<nul>') FROM {table} WHERE id = {oid}", NEW_SERVER)[0][0]

    def file_writes(send, send_files, base, side, slug):
        """Les fichiers joints (DocumentedEntityListener), au nom de l'administrateur : un partenaire créé avec son
        logo, le logo remplacé par une image d'un autre type, retiré, puis le partenaire supprimé avec un logo ; le
        logo d'un observatoire remplacé, sa photo secondaire retirée. Pour chacun, la page où il renvoie, le chemin
        enregistré, et les fichiers sur le disque de l'instance : présents ou non, et leur empreinte."""
        parts = {}
        root = WEB_ROOTS[1] if side.login_link else WEB_ROOTS[0]

        def files(*paths):
            return [f'fichier {path} : ' + (f'présent, {hashlib.sha256((root / path).read_bytes()).hexdigest()[:16]}'
                                            if path.startswith('uploads/') and (root / path).is_file() else 'absent')
                    for path in paths]

        if 'partenaire' in admins:
            create = (f'/{slug}/admin/partenaire/create', '/partenaire/create')
            values = dict(ADMINS['partenaire']['create'], **{'[nom]': 'Partenaire à logo'})
            lines = send_files(*create, values, {'[pathLogo][new]': ('logo.gif', GIF)}, 'btn_create_and_edit')
            pid = query(base, 'SELECT max(id) FROM partenaire', NEW_SERVER)[0][0]
            first = recorded(base, 'partenaire', 'pathlogo', pid)
            parts['fichiers joints : partenaire créé avec un logo'] = [*lines, f'chemin {first}', *files(first)]
            edit = (f'/{slug}/admin/partenaire/{pid}/edit', f'/partenaire/{pid}/edit')
            lines = send_files(*edit, {}, {'[pathLogo][new]': ('logo.png', png_pixel())}, 'btn_update_and_edit')
            second = recorded(base, 'partenaire', 'pathlogo', pid)
            parts['fichiers joints : logo remplacé par une image d’un autre type'] = [
                *lines, f'chemin {second}', *files(first, second)]
            lines = send(*edit, {'[pathLogo][current]': ''}, 'btn_update_and_edit')
            parts['fichiers joints : logo retiré'] = [*lines, f"chemin {recorded(base, 'partenaire', 'pathlogo', pid)}",
                                                      *files(second)]
            send_files(*edit, {}, {'[pathLogo][new]': ('logo.gif', GIF)}, 'btn_update_and_edit')
            third = recorded(base, 'partenaire', 'pathlogo', pid)
            lines = send(f'/{slug}/admin/partenaire/{pid}/delete', f'/partenaire/{pid}/delete', {}, 'btn_delete')
            parts['fichiers joints : partenaire supprimé avec son logo'] = [*lines, f'chemin avant {third}', *files(third)]
        if 'observatoire' in admins:
            oid = query(base, f"SELECT id FROM observatoire WHERE slug = '{slug}'", NEW_SERVER)[0][0]
            edit = (f'/{slug}/admin/observatoire/{oid}/edit', f'/observatoire/{oid}/edit')
            logo, photo = (recorded(base, 'observatoire', column, oid) for column in ('pathlogo', 'pathphotosecondaire'))
            lines = send_files(*edit, {}, {'[pathLogo][new]': ('logo.gif', GIF)}, 'btn_update_and_edit')
            new_logo = recorded(base, 'observatoire', 'pathlogo', oid)
            parts['fichiers joints : logo d’un observatoire remplacé'] = [*lines, f'chemin {new_logo}', *files(logo, new_logo)]
            lines = send(*edit, {'[pathPhotoSecondaire][current]': ''}, 'btn_update_and_edit')
            parts['fichiers joints : photo secondaire d’un observatoire retirée'] = [
                *lines, f"chemin {recorded(base, 'observatoire', 'pathphotosecondaire', oid)}", *files(photo)]
        return parts

    def theme_writes(send, base, side, client, slug):
        """Les couleurs d'un observatoire changées : sa feuille de style se recompile (ObservatoireStylesheetListener,
        CssManager). Elle se lit à l'adresse que donnent ses pages, règle par règle (css_lines)."""
        if 'observatoire' not in admins:
            return {}
        oid = query(base, f"SELECT id FROM observatoire WHERE slug = '{slug}'", NEW_SERVER)[0][0]
        lines = send(f'/{slug}/admin/observatoire/{oid}/edit', f'/observatoire/{oid}/edit',
                     {'[couleurPrimaire]': '#12AB34', '[couleurSecondaire]': '#AB1234'}, 'btn_update_and_edit')
        home = client.get(f'/{slug}/')[2].decode('utf-8', 'replace')
        found = re.search(r'href="(/[^"]*css/themes/[^"?]+)', home)
        if not found:
            return {'observatoire : couleurs changées': lines, 'observatoire : thème recompilé': ['pas de feuille de thème']}
        status, _, body = client.get(found.group(1))
        # Le nouveau habille autrement (2026-11-11, dev/differences.md, « Habillage sur la charte d'INRAE ») : sa feuille
        # ne se compare plus règle à règle à l'ancienne. Les deux se recompilent à la même adresse ; celle du nouveau
        # applique les couleurs tirées de la couleur choisie.
        verdict = ['conforme']
        if side is SIDES['new']:
            verdict = theme_verdict(css_lines(body.decode('utf-8', 'replace')), '#12AB34') or ['conforme']
        return {'observatoire : couleurs changées': lines,
                'observatoire : thème recompilé': [f'adresse {found.group(1)}', f'statut {status}'],
                'nouveau seul : thème aux couleurs choisies': verdict}

    def limit_writes(send, base, client_for, slugs):
        """La fiche d'une chronique dont des mesures sont déjà des limites (Admin/Data/Chronique.php : la case des
        limites forcée, ou seulement montrée pour une convertie), ouverte puis enregistrée telle quelle par
        l'administrateur : une discontinue qui en a, une continue et une convertie dont une mesure le devient ici,
        de la même façon dans les deux copies (la base réduite n'en a pas)."""
        parts = {}
        if not any(name.startswith('chronique') for name in admins):
            return parts
        in_slugs = ', '.join(f"'{s}'" for s in slugs)
        limit = query(base, f"""SELECT q.id FROM qualite q JOIN observatoire o ON o.jeu_id = q.jeu_id
                                 WHERE o.slug = '{slugs[0]}' AND q.ordre = 600 ORDER BY q.id LIMIT 1""", NEW_SERVER)
        cases = {'discontinue': f"""c.dtype = 'discontinue' AND c.slug IN ({in_slugs}) AND EXISTS (
                                     SELECT 1 FROM plage p JOIN qualite q ON q.id = p.qualite_id
                                      WHERE p.chronique_id = c.id AND q.ordre IN (600, 700))"""}
        if limit:
            for dtype in ('continue', 'convertie'):
                picked = query(base, CHRONIQUE_PICK.format(dtype=dtype).format(slug=slugs[0]), NEW_SERVER)[0][0] or 0
                cases[dtype] = f"""c.dtype = '{dtype}' AND c.slug = '{slugs[0]}' AND c.id <> {picked}
                                   AND EXISTS (SELECT 1 FROM mesure m WHERE m.chronique_id = c.id)"""
        for dtype, where in cases.items():
            rows = query(base, f'SELECT c.id, c.slug FROM ({CHRONIQUES}) c WHERE {where} ORDER BY c.id LIMIT 1', NEW_SERVER)
            if not rows:
                parts[f'chronique {dtype} qui a déjà des limites'] = [NO_CASE]
                continue
            cid, cslug = rows[0]
            if dtype != 'discontinue':
                query(base, f"""UPDATE mesure SET qualite_id = {limit[0][0]}
                                 WHERE id = (SELECT min(id) FROM mesure WHERE chronique_id = {cid}) RETURNING 1""", NEW_SERVER)
            path = f'/{cslug}/admin/chronique{dtype}/{cid}/edit'
            client = client_for(accounts['administrateur'][0], cslug)
            parts[f'chronique {dtype} qui a déjà des limites : page'] = page_lines(client.side.url, *client.get(path))
            parts[f'chronique {dtype} qui a déjà des limites : enregistrée telle quelle'] = send(
                path, f'/chronique{dtype}/{cid}/edit', {}, 'btn_update_and_edit')
        return parts

    def geography_writes(send, base, side, client_for):
        """Un bassin modifié puis supprimé, un cours d'eau supprimé (l'administration n'en crée pas : ils viennent
        des shapefiles), au nom d'un gestionnaire de leur observatoire, puis l'historique récent de celui-ci. Une
        seconde entre deux écritures : l'historique les date à la seconde, et sa page ne trie que sur la date."""
        parts = {}
        rows = query(base, """SELECT o.slug, (SELECT min(id) FROM bassin WHERE observatoire_id = o.id),
                                     (SELECT min(id) FROM courseau WHERE observatoire_id = o.id)
                                FROM observatoire o WHERE EXISTS (SELECT 1 FROM bassin WHERE observatoire_id = o.id)
                               ORDER BY o.id LIMIT 1""", NEW_SERVER)
        if not ({'bassin', 'courseau'} & set(admins)):
            return parts
        managers = rows and query(base, f"""SELECT u.email FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
                                             JOIN observatoire o ON o.id = r.observatoire_id
                                            WHERE r.valeur = 'gestionnaire' AND o.slug = '{rows[0][0]}' AND u.roleadmin IS NULL
                                              AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""", NEW_SERVER)
        if not managers:  # OTHU : ni bassin, ni gestionnaire qui ne soit qu'un gestionnaire
            return {'bassin et cours d’eau, par un gestionnaire': [NO_CASE]}
        slug, bassin, courseau = rows[0]
        manager = managers[0][0]
        if 'bassin' in admins:
            root = f'/{slug}/admin/bassin/{bassin}'
            parts['bassin : édition, par un gestionnaire'] = send(f'{root}/edit', f'/bassin/{bassin}/edit',
                                                                 {'[nom]': 'Bassin (essai)'}, 'btn_update_and_edit', who=manager)
            time.sleep(1.1)
            parts['bassin : suppression, par un gestionnaire'] = send(f'{root}/delete', f'/bassin/{bassin}/delete', {},
                                                                     'btn_delete', who=manager)
        if 'courseau' in admins and courseau:
            time.sleep(1.1)
            parts['cours d’eau : suppression, par un gestionnaire'] = send(
                f'/{slug}/admin/courseau/{courseau}/delete', f'/courseau/{courseau}/delete', {}, 'btn_delete', who=manager)
        lines = page_lines(side.url, *client_for(manager, slug).get(f'/{slug}/historique/recent'))
        parts['bassin et cours d’eau : historique après les suppressions'] = today_lines(lines)
        return parts

    def account_rights(send, base, client_for):
        """Modifier le compte d'un autre est réservé aux administrateurs, et un compte technique à un
        compte technique ; un gestionnaire garde la liste, la création et la page des droits, sans
        pouvoir y poser de fin d'accès sur un compte d'administration (dev/differences.md)."""
        results = {}
        admin, (slug, *_) = accounts['administrateur']
        tech = accounts['administrateur technique'][0]
        manager, (manager_slug,) = accounts.get('gestionnaire', ('', ['']))
        account = lambda email: query(base, f"SELECT id, coalesce(finacces::date::text, '') FROM utilisateur WHERE email = '{email}'",
                                      NEW_SERVER)[0]
        plain, plain_email = query(base, f"""SELECT id, email FROM utilisateur WHERE roleadmin IS NULL AND email <> '{manager}'
                                              AND (finacces IS NULL OR finacces > now()) ORDER BY id LIMIT 1""", NEW_SERVER)[0]
        admin_id, tech_id = account(admin)[0], account(tech)[0]

        def edit_status(who, who_slug, target):
            return client_for(who, who_slug).get(f'/{who_slug}/admin/utilisateur/{target}/edit')[0]

        def rights_end_date(who, who_slug, target_email):
            """Envoie la page des droits d'un compte avec une fin d'accès, le champ fût-il désactivé, et
            rend la date enregistrée."""
            client = client_for(who, who_slug)
            path = f'/{who_slug}/user/right/{target_email}'
            form = form_of(client, path)
            date = {'form[dateFin][day]': '30', 'form[dateFin][month]': '6', 'form[dateFin][year]': '2027'}
            kept = [(n, v) for n, v in form.fields if n not in date]
            client.get(path, urllib.parse.urlencode([*kept, *date.items()]).encode(), {'Referer': client.side.url + path})
            return account(target_email)[1]

        expected = {}
        if manager:
            expected = {'gestionnaire sur un administrateur': (edit_status(manager, manager_slug, admin_id), 403),
                        'gestionnaire sur un compte sans rôle': (edit_status(manager, manager_slug, plain), 403)}
        expected.update({'administrateur sur un compte sans rôle': (edit_status(admin, slug, plain), 200),
                         'administrateur sur un compte technique': (edit_status(admin, slug, tech_id), 403),
                         'compte technique sur un administrateur': (edit_status(tech, slug, admin_id), 200),
                         'compte technique sur le sien': (edit_status(tech, slug, tech_id), 200)})
        results['nouveau seul : modifier le compte d’un autre'] = (
            [f'{name} : statut {got}, attendu {want}' for name, (got, want) in expected.items() if got != want]
            or ['conforme'])

        # Un envoi fabriqué, sans passer par la page refusée
        label = 'nouveau seul : envoi du formulaire d’un compte par un gestionnaire, refusé'
        if manager:
            path = f'/{manager_slug}/admin/utilisateur/{admin_id}/edit'
            status = client_for(manager, manager_slug).get(path, b'x=1', {'Referer': SIDES['new'].url + path})[0]
            email_after = query(base, f'SELECT email FROM utilisateur WHERE id = {admin_id}', NEW_SERVER)[0][0]
            results[label] = (['conforme'] if status == 403 and email_after == admin
                              else [f'statut {status}, adresse changée : {email_after != admin}'])

        # L'administrateur corrige une adresse
        new_email = 'adresse-corrigee@example.invalid'
        send(f'/{slug}/admin/utilisateur/{plain}/edit', f'/utilisateur/{plain}/edit', {'[email]': new_email}, 'btn_update_and_edit')
        got = query(base, f'SELECT email FROM utilisateur WHERE id = {plain}', NEW_SERVER)[0][0]
        results['nouveau seul : un administrateur corrige une adresse'] = (
            ['conforme'] if got == new_email else ['adresse inchangée'])

        # Le gestionnaire crée toujours un compte, et revient à la liste
        if manager:
            lines = send(f'/{manager_slug}/admin/utilisateur/create', '/utilisateur/create',
                         {'[email]': 'cree-par-gestionnaire@example.invalid', '[prenom]': 'Camille', '[nom]': 'Essai',
                          '[organisme]': 'INRAE', '[categorie]': FIRST}, 'btn_create_and_edit', who=manager)
            created = query(base, "SELECT count(*) FROM utilisateur WHERE email = 'cree-par-gestionnaire@example.invalid'", NEW_SERVER)[0][0]
            next_status = next((line for line in lines if line.startswith('statut ')), '')
            results['nouveau seul : un gestionnaire crée un compte'] = (
                ['conforme'] if created == '1' and lines[0].startswith('statut 302') and '/utilisateur/list' in ' '.join(lines[:3]) and next_status
                else [f'{created} compte, réponse : {lines[:3]}'])

        # La fin d'accès sur la page des droits
        if manager:
            results['nouveau seul : fin d’accès d’un compte d’administration, refusée à un gestionnaire'] = (
                ['conforme'] if rights_end_date(manager, manager_slug, admin) == '' else ['date enregistrée'])
        results['nouveau seul : fin d’accès d’un compte technique, refusée à un administrateur'] = (
            ['conforme'] if rights_end_date(admin, slug, tech) == '' else ['date enregistrée'])
        if manager:
            results['nouveau seul : fin d’accès d’un compte sans rôle, gardée au gestionnaire'] = (
                ['conforme'] if rights_end_date(manager, manager_slug, got) == '2027-06-30' else ['date non enregistrée'])
        else:
            # Sans gestionnaire qui ne soit qu'un gestionnaire (OTHU), ses vérifications ne se jouent pas
            results['nouveau seul : comptes, ce que peut un gestionnaire'] = [NO_CASE]
        return results

    def new_only(send, send_files, base, client_for):
        """Ce que seul le nouveau fait (dev/differences.md, dev/local/security.md) : chaque vérification
        rend « conforme » ou ce qui ne l'est pas. Après l'état des tables : ces écritures n'y comptent pas."""
        results = {}
        if 'utilisateur' in admins:
            results.update(account_rights(send, base, client_for))
        if 'partenaire' in admins:
            email, slugs = accounts['administrateur']
            slug, pid = first(base, admins['partenaire'], slugs)
            path, action = f'/{slug}/admin/partenaire/{pid}/edit', f'/partenaire/{pid}/edit'
            logo = lambda: query(base, f"SELECT coalesce(pathlogo, '') FROM partenaire WHERE id = {pid}", NEW_SERVER)[0][0]
            before = logo()
            send(path, action, {'[pathLogo][current]': '../../config/bundles.php'}, 'btn_update_and_edit')
            results['nouveau seul : chemin fabriqué du fichier enregistré, ignoré'] = (
                ['conforme'] if logo() == before else [f'chemin enregistré : {logo()}'])
            # Une image GIF valide, suivie de PHP, sous un nom en .php
            gif = GIF + b'<?php echo 1; ?>'
            client = client_for(email, slug)
            form = form_of(client, path, action)
            field = next(n for n in form.names if n.endswith('[pathLogo][new]'))
            body, kind = multipart([*[f for f in form.fields if f[0] != field], ('btn_update_and_edit', '')],
                                   {field: ('logo.php', gif)})
            status, _, _ = client.get(form.url, body, {'Content-Type': kind, 'Referer': client.side.url + path})
            results['nouveau seul : extension d’un fichier téléversé tirée de son contenu'] = (
                ['conforme'] if status == 302 and logo().endswith('.gif') else [f'statut {status}, chemin : {logo()}'])
            # Deux partenaires de même nom dans deux observatoires, chacun avec son logo du même type : chacun garde
            # le sien (dev/differences.md, « Logos de partenaires de même nom »)
            label = 'nouveau seul : logos de deux partenaires de même nom, dans deux observatoires, gardés chacun'
            if len(slugs) > 1:
                twins = []
                for twin_slug, content in zip(slugs[:2], (GIF, GIF + b'\x00')):
                    send_files(f'/{twin_slug}/admin/partenaire/create', '/partenaire/create',
                               dict(ADMINS['partenaire']['create'], **{'[nom]': 'Partenaire jumeau'}),
                               {'[pathLogo][new]': ('logo.gif', content)}, 'btn_create_and_edit')
                    twin = query(base, 'SELECT max(id) FROM partenaire', NEW_SERVER)[0][0]
                    twins.append((recorded(base, 'partenaire', 'pathlogo', twin), content))
                own = [path.startswith(f'uploads/{twin_slug}_') for (path, _), twin_slug in zip(twins, slugs)]
                kept = [(WEB_ROOTS[1] / path).is_file() and (WEB_ROOTS[1] / path).read_bytes() == content
                        for path, content in twins]
                results[label] = (['conforme'] if all(own) and all(kept)
                                  else [f'chemins : {[path for path, _ in twins]}, fichiers gardés : {kept}'])
            else:
                results[label] = [NO_CASE]  # un seul observatoire pour ce compte (OTHU)
            # Un gestionnaire supprime un partenaire de son observatoire qui ne produit aucune chronique et ne porte
            # aucune personne Theia, pas un autre (BdohRightVoter::canDelete ; retour d'Oracle, 10 décembre 2026)
            label = 'nouveau seul : partenaire supprimé par un gestionnaire, s’il ne sert à rien'
            unused = """NOT EXISTS (SELECT 1 FROM chronique c WHERE c.producteur_id = p.id)
                        AND NOT EXISTS (SELECT 1 FROM personnetheia t WHERE t.partenaire_id = p.id)"""
            pick = lambda condition: query(base, f"""SELECT o.slug, p.id, u.email FROM partenaire p
                JOIN observatoire o ON o.id = p.observatoire_id JOIN role r ON r.observatoire_id = o.id AND r.valeur = 'gestionnaire'
                JOIN utilisateur u ON u.id = r.utilisateur_id
                WHERE u.roleadmin IS NULL AND (u.finacces IS NULL OR u.finacces > now()) AND {condition}
                ORDER BY o.id, p.id, u.id LIMIT 1""", NEW_SERVER)
            free, busy = pick(unused), pick(f'NOT ({unused})')
            exists = lambda pid: query(base, f'SELECT count(*) FROM partenaire WHERE id = {pid}', NEW_SERVER)[0][0] == '1'
            if free and busy:
                for pslug, pid, manager in (busy[0], free[0]):
                    send(f'/{pslug}/admin/partenaire/{pid}/delete', f'/partenaire/{pid}/delete', {}, 'btn_delete', who=manager)
                kept, gone = exists(busy[0][1]), not exists(free[0][1])
                results[label] = ['conforme'] if kept and gone else [f'partenaire utile gardé : {kept}, inutile supprimé : {gone}']
            else:
                results[label] = [NO_CASE]
        label = 'nouveau seul : chronique cachée, page et mesures refusées sans compte'
        rows = query(base, f"""SELECT c.id, c.slug, c.station, c.code FROM ({CHRONIQUES}) c
                                 WHERE NOT c.estvisible ORDER BY c.id LIMIT 1""", NEW_SERVER)
        if rows:
            hid, hslug, hstation, hcode = rows[0]
            guest = Client(client_for(accounts['administrateur'][0], hslug).side, None, hslug)
            statuses = [guest.get(f'/{hslug}/{hstation}/{hcode}')[0],
                        guest.get(f'/{hslug}/chronique/{hid}/measures?beginDate=2000-01-01T00:00:00Z&endDate=2030-01-01T00:00:00Z')[0]]
            results[label] = ['conforme'] if all(s in (401, 403) or s == 302 for s in statuses) else [f'statuts {statuses}']
        else:
            results[label] = [NO_CASE]
        # Un observatoire entièrement caché : sans compte, aucune chronique n'est annoncée avec des mesures
        label = 'nouveau seul : observatoire caché, aucune chronique annoncée avec des mesures'
        rows = query(base, f"""SELECT c.slug FROM ({CHRONIQUES}) c GROUP BY 1
                                 HAVING count(*) FILTER (WHERE c.estvisible) = 0 ORDER BY 1 LIMIT 1""", NEW_SERVER)
        if rows:
            guest = Client(client_for(accounts['administrateur'][0], rows[0][0]).side, None, rows[0][0])
            status, _, body = guest.get(f'/{rows[0][0]}/viewer/load?start=2000-01-01T00:00:00Z&end=2030-01-01T00:00:00Z')
            results[label] = ['conforme'] if status == 200 and b'"hasMeasures":true' not in body else [f'statut {status}']
        else:
            results[label] = [NO_CASE]
        if 'personnetheia' in admins:
            # La base refuse la suppression (responsable d'un observatoire) : l'historique n'en dit rien
            label = 'nouveau seul : suppression refusée par la base, historique muet'
            email, slugs = accounts['administrateur']
            rows = query(base, 'SELECT projectleader_id FROM observatoire WHERE projectleader_id IS NOT NULL ORDER BY 1 LIMIT 1', NEW_SERVER)
            if rows:
                pid = rows[0][0]
                removed = lambda: query(base, "SELECT count(*) FROM historique WHERE action = 'historique.actions.PersonneTheiaRemove'", NEW_SERVER)[0][0]
                before = removed()
                lines = send(f'/{slugs[0]}/admin/personnetheia/{pid}/delete', f'/personnetheia/{pid}/delete', {}, 'btn_delete')
                still = query(base, f'SELECT count(*) FROM personnetheia WHERE id = {pid}', NEW_SERVER)[0][0]
                results[label] = (['conforme'] if lines[0] == 'statut 302' and still == '1' and removed() == before
                                  else [lines[0], f'personne présente : {still}, suppressions notées : {before}, puis {removed()}'])
            else:
                results[label] = [NO_CASE]
        if 'utilisateur' in admins and 'station' in admins:
            # Les aides de Sonata demandent le droit du formulaire qui les appelle (dev/local/security.md)
            email, slugs = accounts['administrateur']
            manager, (mslug,) = accounts.get('gestionnaire', ('', ['']))
            target = query(base, "SELECT id FROM utilisateur WHERE roleadmin = 'FCT' ORDER BY id LIMIT 1", NEW_SERVER)[0][0]
            code = 'irstea_bdoh_admin.admin.'
            helper = lambda who, slug, name, oid, field: client_for(who, slug).get(
                f'/{slug}/admin/core/get-form-field-element?' + urllib.parse.urlencode(
                    {'_sonata_admin': code + name, 'objectId': oid, 'uniqid': 'x', 'elementId': f'x_{field}'}),
                b'', {'X-Requested-With': 'XMLHttpRequest'})[0]
            short = lambda who, slug, name, oid: client_for(who, slug).get(
                f'/{slug}/admin/core/get-short-object-description.html?' + urllib.parse.urlencode(
                    {'_sonata_admin': code + name, 'objectId': oid}))[0]
            slug, sid = first(base, admins['station'], slugs)
            observed = {}
            if manager:
                observed['champ du compte d’un autre, pour un gestionnaire'] = (helper(manager, mslug, 'utilisateur', target, 'email'), 403)
            else:
                results['nouveau seul : aides de Sonata, pour un gestionnaire'] = [NO_CASE]
            observed.update({'champ d’un compte, pour un administrateur': (helper(email, slug, 'utilisateur', target, 'email'), 200),
                             'champ d’une station, pour un administrateur': (helper(email, slug, 'station', sid, 'nom'), 200),
                             'description courte, pour un administrateur': (short(email, slug, 'station', sid), 200)})
            # Ce que les formulaires d'un gestionnaire demandent : le bouton d'ajout d'un producteur, le choix d'un DOI
            own = manager and query(base, f"""SELECT c.id FROM ({CHRONIQUES}) c WHERE c.slug = '{mslug}' AND c.dtype = 'continue'
                                                ORDER BY c.id LIMIT 1""", NEW_SERVER)
            doi = manager and query(base, f"""SELECT d.id FROM doi d JOIN observatoire o ON o.id = d.observatoire_id
                                                WHERE o.slug = '{mslug}' ORDER BY d.id LIMIT 1""", NEW_SERVER)
            if own:
                observed['producteur d’une chronique, pour un gestionnaire'] = (helper(manager, mslug, 'chronique_continue', own[0][0], 'producteur'), 200)
            if doi:
                observed['description d’un DOI, pour un gestionnaire'] = (short(manager, mslug, 'doi', doi[0][0]), 200)
            rows = query(base, """SELECT u.email, o.slug FROM utilisateur u JOIN role r ON r.utilisateur_id = u.id
                                     JOIN siteexperimental s ON s.id = r.site_id JOIN observatoire o ON o.id = s.observatoire_id
                                    WHERE r.valeur = 'contributeur' AND u.roleadmin IS NULL
                                      AND (u.finacces IS NULL OR u.finacces > now()) ORDER BY u.id LIMIT 1""", NEW_SERVER)
            if rows:
                observed['champ du compte d’un autre, pour un contributeur'] = (helper(rows[0][0], rows[0][1], 'utilisateur', target, 'email'), 403)
            for name, (status, expected) in observed.items():
                results[f'nouveau seul : aides de Sonata, {name}'] = ['conforme'] if status == expected else [f'statut {status}']
        if 'station' in admins:
            slug, sid = first(base, admins['station'], accounts['administrateur'][1])
            # Un nom fait de HTML s'affiche échappé dans l'historique (dev/local/security.md)
            email = accounts['administrateur'][0]
            send(f'/{slug}/admin/station/{sid}/edit', f'/station/{sid}/edit', {'[nom]': 'Essai <b id="brut">gras</b>'},
                 'btn_update_and_edit')
            body = client_for(email, slug).get(f'/{slug}/historique/recent')[2].decode('utf-8', 'replace')
            results['nouveau seul : nom fait de HTML, échappé dans l’historique'] = (
                ['conforme'] if '<b id="brut">' not in body and 'id=&quot;brut&quot;' in body
                else ['écrit tel quel' if '<b id="brut">' in body else 'absent de la page'])
            home = client_for(email, slug).get(f'/{slug}/')[2].decode('utf-8', 'replace')
            # La licence et le code source, à la ligne des liens du pied de page (Lou, 2026-11-16) ; le texte de la
            # licence est sur /legal (« nouveau seul : mentions légales et accessibilité », de pages)
            results['nouveau seul : licence et lien vers le code source'] = (
                ['conforme'] if 'AGPL-3.0' in home and 'href="https://github.com/bdoh-inrae/bdoh-legacy"' in home else ['absents de la page'])
            # Le point d'une station créée (dev/differences.md, « Point d'une station créée »)
            send(f'/{slug}/admin/station/create', '/station/create',
                 dict(admins['station']['create'], **{'[code]': 'ESSAI2'}), 'btn_create_and_edit')
            value, = query(base, "SELECT coalesce(ST_AsText(point), '') FROM station WHERE code = 'ESSAI2'", NEW_SERVER)[0]
            results['nouveau seul : point calculé à la création d’une station'] = (
                ['conforme'] if value == 'POINT(45.1 4.9)' else [f'point : {value}'])
            send(f'/{slug}/admin/station/{sid}/edit', f'/station/{sid}/edit', {'[latitude]': '45,1234567'},
                 'btn_update_and_edit')
            value, = query(base, f'SELECT latitude FROM station WHERE id = {sid}', NEW_SERVER)[0]
            results['nouveau seul : latitude d’une station gardée à 7 décimales'] = (
                ['conforme'] if value == '45.1234567' else [f'valeur enregistrée : {value}'])
            # Une station de deux sites, enregistrée telle quelle par un gestionnaire de l'un seulement
            label = 'nouveau seul : sites d’une station que le compte ne gère pas, gardés'
            rows = query(base, SITE_MANAGER_OF_ONE, NEW_SERVER)
            if rows:
                sid, manager, mslug = rows[0]
                sites = lambda: query(base, f"SELECT string_agg(site_id::text, ',' ORDER BY site_id) FROM stations_sites"
                                            f" WHERE station_id = {sid}", NEW_SERVER)[0][0]
                before = sites()
                lines = send(f'/{mslug}/admin/station/{sid}/edit', f'/station/{sid}/edit', {}, 'btn_update_and_edit',
                             who=manager)
                results[label] = (['conforme'] if lines[0] == 'statut 302' and sites() == before
                                  else [lines[0], f'sites avant : {before}, après : {sites()}'])
            else:
                results[label] = [NO_CASE]
        if 'observatoire' in admins:
            # Un observatoire qui a des gestionnaires de données, ouvert depuis la page d'un autre : renvoyé
            # vers la sienne, où il s'enregistre tel quel
            label = 'nouveau seul : responsable et gestionnaires de données d’un observatoire modifié ailleurs, gardés'
            email, slugs = accounts['administrateur']
            rows = query(base, f"""SELECT o.id, o.slug FROM observatoire o WHERE o.slug <> '{slugs[0]}' AND EXISTS (
                                     SELECT 1 FROM observatoires_data_manager d WHERE d.observatoire_id = o.id)
                                   ORDER BY o.id LIMIT 1""", NEW_SERVER)
            if rows:
                oid, slug = rows[0]
                status, headers, _ = client_for(email, slugs[0]).get(f'/{slugs[0]}/admin/observatoire/{oid}/edit')
                moved = status == 302 and headers.get('Location', '').endswith(f'/{slug}/admin/observatoire/{oid}/edit')
                people = lambda: query(base, f"""SELECT o.projectleader_id, string_agg(d.personnetheia_id::text, ','
                                                  ORDER BY d.personnetheia_id) FROM observatoire o
                                                  LEFT JOIN observatoires_data_manager d ON d.observatoire_id = o.id
                                                 WHERE o.id = {oid} GROUP BY o.id""", NEW_SERVER)[0]
                before = people()
                lines = send(f'/{slug}/admin/observatoire/{oid}/edit', f'/observatoire/{oid}/edit', {},
                             'btn_update_and_edit')
                results[label] = (['conforme'] if moved and lines[0] == 'statut 302' and people() == before
                                  else [f'renvoi : {status} {headers.get("Location")}', lines[0],
                                        f'avant : {before}, après : {people()}'])
            else:
                results[label] = [NO_CASE]
        if 'chroniquecontinue' in admins:
            slug, cid = first(base, admins['chroniquecontinue'], accounts['administrateur'][1])
            status = client_for(accounts['administrateur'][0], slug).get(
                f'/{slug}/admin/chroniquecontinue/999999999/clone')[0]
            results['nouveau seul : clonage d’une chronique inconnue, 404'] = (
                ['conforme'] if status == 404 else [f'statut {status}'])
            # Le formulaire du clonage, envoyé à la création, sans choix du jeu de données (500 dans l'ancien
            # quand on en choisissait un)
            lines = send(f'/{slug}/admin/chroniquecontinue/{cid}/clone', '/chroniquecontinue/create',
                         {'[code]': 'CLONE'}, 'btn_create_and_edit')
            results['nouveau seul : clonage d’une chronique enregistré'] = (
                ['conforme'] if lines[0] == 'statut 302' else lines[:2])
            send(f'/{slug}/admin/chroniquecontinue/{cid}/edit', f'/chroniquecontinue/{cid}/edit',
                 {'[minimumValide]': '0,12345'}, 'btn_update_and_edit')
            value, = query(base, f'SELECT minimumvalide FROM chronique WHERE id = {cid}', NEW_SERVER)[0]
            results['nouveau seul : seuil de validité gardé à 5 décimales'] = (
                ['conforme'] if value == '0.12345' else [f'valeur enregistrée : {value}'])
        return results

    sides, checks = {}, {}
    with old_17_on(bases['ancien'], mailer_transport='smtp', mailer_host='mailpit', mailer_port='1025'), \
            new_on(bases['nouveau'], template, 'MAILER_DSN=smtp://mailpit:1025'), attached_files(template):
        sides['ancien'] = play(SIDES['reference-17'], bases['ancien'])
        sides['nouveau'] = play(SIDES['new'], bases['nouveau'])
    report = Report('admin')
    # Ce que la base admet, lu dans les copies de l'ancien (expected.admin_rules) : comptes techniques propres à la base,
    # station créée sur la première page de sa liste
    created = query(bases['ancien'], "SELECT coalesce(max(id), 0) FROM utilisateur WHERE email = 'compte-admin@example.invalid'",
                    NEW_SERVER)[0][0]
    native = int(query(template, "SELECT count(*) FROM utilisateur WHERE roleadmin = 'TECH'", NEW_SERVER)[0][0])
    technical = [row[0] for row in query(bases['ancien'], "SELECT id FROM utilisateur WHERE roleadmin = 'TECH' ORDER BY id",
                                         NEW_SERVER)] if native else []
    stations = int(query(template, 'SELECT count(*) FROM station', NEW_SERVER)[0][0])
    report.rules += expected.admin_rules(created, technical, stations < 32)
    for part in sides['ancien']:
        report.add(part, sides['ancien'][part], sides['nouveau'].get(part, []))
    for part, lines in checks.items():
        report.add(part, ['conforme'], lines)
    report.close()
    print(f'Les instances lisent de nouveau {template}. Les deux copies restent pour examen :'
          f' {bases["ancien"]} et {bases["nouveau"]}.')


# --- Envoi vers Theia/OZCAR (module 7) ------------------------------------------------------------

# Les schémas du format pivot (celui de Theia, et celui de GeoJSON qu'il cite), copiés du portail (pas
# d'accès à l'extérieur), hors du dépôt ; ils sont servis aux deux instances par le nouveau, à son adresse,
# avec le récepteur qui tient lieu de Theia.
THEIA_PORTAL = 'https://in-situ.theia-land.fr/json-schema/'
THEIA_SCHEMAS = OUT.parent / 'theia'
THEIA_RECEIVED = HERE.parent.parent / 'var' / 'theia-receiver'
THEIA_PASSWORD = 'theia-essai'


@contextlib.contextmanager
def theia_stand_in(served):
    """Les schémas (public/theia-schema/) et le récepteur dans public/ du nouveau, le temps du bloc."""
    public = HERE.parent.parent / 'public'
    (public / 'theia-schema').mkdir(exist_ok=True)
    for schema in THEIA_SCHEMAS.glob('*.json'):
        (public / 'theia-schema' / schema.name).write_text(
            schema.read_text().replace(THEIA_PORTAL, f'{served}/theia-schema/'))
    (public / 'theia-receiver.php').write_bytes((HERE / 'theia-receiver.php').read_bytes())
    try:
        yield
    finally:
        for schema in (public / 'theia-schema').glob('*.json'):
            schema.unlink()
        (public / 'theia-schema').rmdir()
        (public / 'theia-receiver.php').unlink(missing_ok=True)


def without_extents(value):
    """Un JSON du format pivot sans les coordonnées de l'emprise des jeux de données : le nouveau écrit
    l'emprise réelle, l'ancien le point d'une station (dev/differences.md, « Emprise d'un jeu de données »)."""
    if isinstance(value, list):
        return [without_extents(item) for item in value]
    if isinstance(value, dict):
        return {key: ('<emprise>' if key == 'spatialExtent' else without_extents(item)) for key, item in value.items()}
    return value


def extents_hold_points(data):
    """Les jeux de données d'une fiche dont l'emprise ne contient pas tous les points de ses chroniques ;
    et le nombre de jeux à plusieurs points, dont l'emprise doit avoir une largeur ou une hauteur."""
    wrong, wide = [], 0
    def walk(value):
        nonlocal wide
        if isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            metadata = value.get('metadata')
            if isinstance(metadata, dict) and 'spatialExtent' in metadata:
                ring = metadata['spatialExtent']['geometry']['coordinates'][0]
                xs, ys = [p[0] for p in ring], [p[1] for p in ring]
                # (0, 0) : une station sans point, que l'emprise ne compte pas (dev/differences.md)
                points = {tuple(o['featureOfInterest']['samplingFeature']['geometry']['coordinates'])
                          for o in value.get('observations', [])} - {(0, 0)}
                if any(not (min(xs) - 1e-9 <= x <= max(xs) + 1e-9 and min(ys) - 1e-9 <= y <= max(ys) + 1e-9) for x, y in points):
                    wrong.append(metadata.get('title') or '?')
                if len(points) > 1:
                    wide += 1
                    if min(xs) == max(xs) and min(ys) == max(ys):
                        wrong.append(metadata.get('title') or '?')
            for item in value.values():
                walk(item)
    walk(data)
    return wrong, wide


def theia_lines(text, *sites):
    """Un JSON du format pivot en lignes, lisibles ; l'adresse des instances devient <site>. Les fins de
    ligne des textes longs que le nouveau a enregistrés sont en \\n (dev/differences.md, « Fins de ligne
    des textes longs »)."""
    try:
        text = json.dumps(without_extents(json.loads(text)), indent=1, ensure_ascii=False)
    except ValueError:
        # Le JSON cité dans une ligne de page
        text = re.sub(r'"spatialExtent":\{"geometry":\{.*?\]\]\}', '"spatialExtent":{"geometry":"<emprise>"', text)
    text = text.replace('\\r\\n', '\\n')
    for site in sites:
        text = text.replace(site, '<site>')
    return text.splitlines()


def theia_received(*sites):
    """Ce que le récepteur a reçu, envoi par envoi, et le vide."""
    lines = []
    for record in sorted(THEIA_RECEIVED.glob('*.json')):
        sent = json.loads(record.read_text())
        lines += [f"{sent['method']} {sent['path']}", f"type {sent['content_type']}",
                  f"authentification {sent['authorization'][:16]}"]
        for name, content in sent['files'].items():
            lines += [f'fichier {name}', *theia_lines(content, *sites)]
        record.unlink()
    return lines or ['rien reçu']


def run_theia(args):
    """L'envoi des fiches vers Theia/OZCAR (module 7), par l'ancien code sur le nouveau serveur et par le
    nouveau, chacun sur sa copie de BASE. Pour chaque observatoire qui a un code Theia, au nom d'un de
    ses gestionnaires : le JSON téléchargé et la page de son contrôle ; puis un mot de passe Theia
    enregistré par le formulaire, l'envoi mené par la file et reçu par le récepteur, et un envoi refusé
    (401). L'état des tâches et de la mise à jour automatique. Sur la base réduite, les envois échouent au
    contrôle du schéma (chroniques sans mesures) : --base bdoh pour les jouer jusqu'au récepteur."""
    template = args.base
    cases = query(template, """
        SELECT DISTINCT ON (o.id) o.id, o.slug, u.email FROM observatoire o
          JOIN role r ON r.observatoire_id = o.id AND r.valeur = 'gestionnaire'
          JOIN utilisateur u ON u.id = r.utilisateur_id AND (u.finacces IS NULL OR u.finacces > now())
         WHERE o.theiacode IS NOT NULL ORDER BY o.id, u.id""", NEW_SERVER)
    cases = [c for c in cases if args.only in c[1]]
    bases = {'ancien': 'bdoh_theia_old', 'nouveau': 'bdoh_theia_new'}
    for base in bases.values():
        copy_base(template, base)
    served = SIDES['new'].url

    def play(side, console, runner, base):
        parts = {}
        # Les adresses du format pivot : celle de la page, ou celle de la console pour l'envoi
        # (router.request_context de l'ancien, DEFAULT_URI du nouveau)
        # et celle des schémas, servis par le nouveau, dont page_lines a déjà fait <site>
        sites = [f'{served}/theia-schema/', '<site>/theia-schema/', f'{served}/theia-receiver.php', side.url,
                 'http://bdoh.dvp', 'http://localhost']
        sites += [site.replace('/', '\\/') for site in sites]
        for oid, slug, email in cases:
            client = Client(side, email, slug)
            status, _, body = client.get(f'/{slug}/observatoire/{oid}/downloadJson')
            parts[f'JSON {slug}'] = [f'statut {status}', *theia_lines(body.decode('utf-8', 'replace'), *sites)]
            if side.login_link:
                wrong, wide = extents_hold_points(json.loads(body))
                checks[f'nouveau seul : emprise des jeux de données de {slug}'] = (
                    ['conforme'] if not wrong else [f'{len(wrong)} jeux sur {wide} à plusieurs points : emprise fausse'])
            lines = page_lines(side.url, *client.get(f'/{slug}/observatoire/{oid}/jsonValidator'))
            parts[f'contrôle {slug}'] = [theia_lines(line, *sites)[0] if line else line for line in lines]
            path = f'/{slug}/admin/observatoire/{oid}/edit'
            form = form_of(client, path, f'/observatoire/{oid}/edit')
            body = form.filled({'[theiaPassword]': THEIA_PASSWORD}) + b'&btn_update_and_edit='
            status = client.get(form.url, body, {'Referer': side.url + path})[0]
            parts[f'mot de passe Theia {slug}'] = [f'statut {status}']
            for label, refuse in [('envoi', False), ('envoi refusé', True)]:
                (THEIA_RECEIVED / 'refuse').unlink(missing_ok=True)
                if refuse:
                    (THEIA_RECEIVED / 'refuse').touch()
                parts[f'{label} {slug}'] = redirect_lines(side.url, *client.get(f'/{slug}/observatoire/{oid}/envoieJson')[:2])
                drain(console, runner, base)
                parts[f'{label} {slug}'] += ['== reçu', *theia_received(*sites)]
            (THEIA_RECEIVED / 'refuse').unlink(missing_ok=True)
        parts['tâches'] = [line for row in query(base, """
            SELECT state, args::text, coalesce(exitcode::text, ''), coalesce(output, '') FROM jms_jobs
             WHERE command = 'theia:send:json:data' ORDER BY id""", NEW_SERVER) for line in theia_lines('\t'.join(row), *sites)]
        parts['mise à jour automatique'] = ['\t'.join(row) for row in query(
            base, 'SELECT slug, miseajourautomatique FROM observatoire ORDER BY id', NEW_SERVER)]
        # L'observatoire change par la fiche enregistrée ; les tâches, par leurs dates et leur ordre
        parts['autres tables'] = other_tables_lines(base, {'observatoire', 'jms_jobs', 'jms_job_related_entities',
                                                           'historique'})
        if side.login_link and len(cases) > 1:
            # Les pages Theia d'un autre observatoire que celui de la page (dev/local/security.md)
            (oid, _, _), (_, slug, email) = cases[0], cases[1]
            client = Client(side, email, slug)
            statuses = [client.get(f'/{slug}/observatoire/{oid}/{action}')[0]
                        for action in ('downloadJson', 'jsonValidator', 'envoieJson')]
            checks['nouveau seul : pages Theia d’un autre observatoire, 404'] = (
                ['conforme'] if statuses == [404, 404, 404] else [f'statuts {statuses}'])
        # Une fiche qui passe le contrôle du schéma, seule à aller jusqu'à l'envoi
        sendable = [c for c in cases if query(base, f"""SELECT count(*) FROM jms_jobs j, observatoire o WHERE o.id = {c[0]}
                                                         AND j.command = 'theia:send:json:data' AND j.state = 'finished'
                                                         AND j.args::text LIKE '%' || o.theiacode || '%'""", NEW_SERVER)[0][0] != '0']
        if side.login_link and sendable:
            # Ce que seul le nouveau fait d'un envoi (dev/differences.md, « Envoi vers Theia/OZCAR ») ; la dernière
            # tâche : son état, son code de sortie, sa sortie, et la mise à jour automatique coupée
            oid, slug, email = sendable[0]
            client = Client(side, email, slug)
            set_auto = lambda: query(base, f'UPDATE observatoire SET miseajourautomatique = true WHERE id = {oid} RETURNING id', NEW_SERVER)
            last = lambda: query(base, f"""SELECT j.state, coalesce(j.exitcode::text, ''),
                                               translate(coalesce(j.output, ''), chr(10) || chr(9), '  '),
                                               (SELECT o.miseajourautomatique::text FROM observatoire o WHERE o.id = {oid})
                                          FROM jms_jobs j WHERE j.command = 'theia:send:json:data' ORDER BY j.id DESC LIMIT 1""",
                                 NEW_SERVER)[0]
            def failed_send(label, expected, run_console):
                set_auto()
                client.get(f'/{slug}/observatoire/{oid}/envoieJson')
                drain(run_console, runner, base)
                state, code, output, auto = last()
                ok = state == 'failed' and code == '1' and expected in output and auto == 'false'
                checks[label] = ['conforme'] if ok else [f'état {state}, code {code}, mise à jour {auto}', output[:300]]
            (THEIA_RECEIVED / 'redirige').touch()
            failed_send('nouveau seul : envoi redirigé, en échec', 'Réponse inattendue du serveur : 302', console)
            (THEIA_RECEIVED / 'redirige').unlink(missing_ok=True)
            # La sortie d'une tâche va en base : une réponse qui n'est pas en UTF-8 ne doit pas faire tomber l'exécuteur
            (THEIA_RECEIVED / 'latin1').touch()
            failed_send('nouveau seul : réponse en Latin-1, en échec, exécuteur debout', 'Body response : ', console)
            (THEIA_RECEIVED / 'latin1').unlink(missing_ok=True)
            # Un port fermé : la console de la file lit l'adresse d'envoi dans l'environnement
            dead = [x.replace(f'THEIA_SEND_URI={served}/theia-receiver.php/', 'THEIA_SEND_URI=http://172.30.26.10:9/') for x in console]
            failed_send('nouveau seul : serveur de Theia qui ne répond pas, en échec', 'Message : ', dead)
            # Sans mot de passe : un message, et aucune tâche
            jobs = lambda: query(base, "SELECT count(*) FROM jms_jobs WHERE command = 'theia:send:json:data'", NEW_SERVER)[0][0]
            query(base, f'UPDATE observatoire SET theiapassword = NULL WHERE id = {oid} RETURNING id', NEW_SERVER)
            before = jobs()
            status, headers, _ = client.get(f'/{slug}/observatoire/{oid}/envoieJson')
            ok = status == 302 and headers.get('Location', '').endswith(f'/{slug}/admin/observatoire/{oid}/edit') and jobs() == before
            checks['nouveau seul : envoi sans mot de passe, un message et aucune tâche'] = (
                ['conforme'] if ok else [f'statut {status}, {headers.get("Location")}, {before} tâches avant, {jobs()} après'])
        return parts

    THEIA_RECEIVED.mkdir(parents=True, exist_ok=True)
    for stale in THEIA_RECEIVED.glob('*'):
        stale.unlink()
    sides, checks = {}, {}
    with theia_stand_in(served), attached_files(template):
        with old_17_on(bases['ancien'], uri_theia_send_data=f"'{served}/theia-receiver.php/'",
                       uri_theia_ozcar_schema_json=f"'{served}/theia-schema/pivotSchemaDraft7.json'") as console:
            sides['ancien'] = play(SIDES['reference-17'], console, 'jms-job-queue:run', bases['ancien'])
        with new_on(bases['nouveau'], template, f'THEIA_SEND_URI={served}/theia-receiver.php/',
                    f'THEIA_SCHEMA_URI={served}/theia-schema/pivotSchemaDraft7.json') as console:
            sides['nouveau'] = play(SIDES['new'], console, 'bdoh:jobs:run', bases['nouveau'])
    report = Report('theia')
    for part in sides['ancien']:
        report.add(part, sides['ancien'][part], sides['nouveau'].get(part, []))
    for part, lines in checks.items():
        report.add(part, ['conforme'], lines)
    report.close()
    print(f'Les instances lisent de nouveau {template}. Les deux copies restent pour examen :'
          f' {bases["ancien"]} et {bases["nouveau"]}.')


# --- L'outil éprouvé ---------------------------------------------------------------------------------

# Des erreurs inventées, une par une, sur une copie de la base : (table comparée où elle doit se voir,
# nom, requête). Le comparateur doit les classer « différents », jamais « à un arrondi près ». Les premières
# lignes de la copie préparée portent les cas que les données n'ont pas forcément (selftest_rows).
SELFTEST_FIRST = {
    'mesure': "(SELECT min(id) FROM mesure WHERE valeur > 1 AND valeur * (1 + 2.3e-16) <> valeur)",
    'plage': "(SELECT min(id) FROM plage WHERE valeur > 1 AND valeur * (1 + 2.3e-16) <> valeur)",
    'pointcontrole': "(SELECT min(id) FROM pointcontrole WHERE valeur > 1 AND valeur * (1 + 2.3e-16) <> valeur)",
    'tauxremplissage': "(SELECT min(id) FROM tauxremplissage WHERE taux > 0.1 AND taux * (1 + 2.3e-16) <> taux)",
    'chronique': "(SELECT min(id) FROM chronique WHERE nbmesures > 0)",
    'bareme': "(SELECT min(id) FROM bareme WHERE valeurs[2][2] > 1 AND valeurs[2][2] * (1 + 2.3e-16) <> valeurs[2][2])",
}
SELFTEST_ROWS = {
    'une borne': "(SELECT min(id) FROM mesure WHERE valeur > 1)",
    'deux bornes': "(SELECT min(id) FROM mesure WHERE valeur > 1 AND id > (SELECT min(id) FROM mesure WHERE valeur > 1))",
    'lacune': "(SELECT max(id) FROM mesure WHERE valeur > 1)",
}
SELFTEST = [
    ('mesure', "un bit d'une valeur", f"UPDATE mesure SET valeur = valeur * (1 + 2.3e-16) WHERE id = {SELFTEST_FIRST['mesure']}"),
    ('mesure', 'une ligne en moins', f"DELETE FROM mesure WHERE id = {SELFTEST_FIRST['mesure']}"),
    ('mesure', 'une ligne en plus', f"""INSERT INTO mesure (id, qualite_id, chronique_id, date, valeur, minimum, maximum, estcalculee)
        SELECT nextval('mesure_id_seq'), qualite_id, chronique_id, date + interval '1 second', valeur, minimum, maximum, estcalculee
          FROM mesure WHERE id = {SELFTEST_FIRST['mesure']}"""),
    ('mesure', "une heure de décalage", """UPDATE mesure SET date = date + interval '1 hour'
        WHERE id = (SELECT id FROM mesure ORDER BY chronique_id, date DESC LIMIT 1)"""),
    ('mesure', 'minimum et maximum échangés, un NULL', f"UPDATE mesure SET minimum = maximum, maximum = minimum WHERE id = {SELFTEST_ROWS['une borne']}"),
    ('mesure', 'minimum et maximum échangés', f"UPDATE mesure SET minimum = maximum, maximum = minimum WHERE id = {SELFTEST_ROWS['deux bornes']}"),
    ('mesure', 'une autre qualité', f"""UPDATE mesure m SET qualite_id = (SELECT min(q.id) FROM qualite q WHERE q.id <> m.qualite_id)
        WHERE id = {SELFTEST_FIRST['mesure']}"""),
    ('mesure', 'marquée calculée', f"UPDATE mesure SET estcalculee = NOT estcalculee WHERE id = {SELFTEST_FIRST['mesure']}"),
    ('mesure', '-9999 devenu NULL', f"UPDATE mesure SET valeur = NULL WHERE id = {SELFTEST_ROWS['lacune']}"),
    ('plage', "un bit d'une valeur", f"UPDATE plage SET valeur = valeur * (1 + 2.3e-16) WHERE id = {SELFTEST_FIRST['plage']}"),
    ('plage', 'une seconde de plus à la fin', f"UPDATE plage SET fin = fin + interval '1 second' WHERE id = {SELFTEST_FIRST['plage']}"),
    ('plage', 'une ligne en moins', f"DELETE FROM plage WHERE id = {SELFTEST_FIRST['plage']}"),
    ('pointcontrole', "un bit d'une valeur", f"UPDATE pointcontrole SET valeur = valeur * (1 + 2.3e-16) WHERE id = {SELFTEST_FIRST['pointcontrole']}"),
    ('tauxremplissage', "un bit d'un taux", f"UPDATE tauxremplissage SET taux = taux * (1 + 2.3e-16) WHERE id = {SELFTEST_FIRST['tauxremplissage']}"),
    ('chronique', 'nombre de mesures, +1', f"UPDATE chronique SET nbmesures = nbmesures + 1 WHERE id = {SELFTEST_FIRST['chronique']}"),
    ('chronique', "date de début, une heure", f"UPDATE chronique SET datedebutmesures = datedebutmesures + interval '1 hour' WHERE id = {SELFTEST_FIRST['chronique']}"),
    ('station', "point déplacé d'un millimètre", "UPDATE station SET point = ST_Translate(point, 0.001, 0) WHERE id = (SELECT min(id) FROM station WHERE point IS NOT NULL)"),
    ('station', 'latitude', "UPDATE station SET latitude = latitude + 0.001 WHERE id = (SELECT min(id) FROM station WHERE latitude IS NOT NULL)"),
    ('bareme', "un bit d'un point d'une courbe", f"UPDATE bareme SET valeurs[2][2] = valeurs[2][2] * (1 + 2.3e-16) WHERE id = {SELFTEST_FIRST['bareme']}"),
    ('transformation', "une autre entrée", """UPDATE transformation t SET entree_id = (SELECT min(c.id) FROM chronique c WHERE c.id <> t.entree_id)
        WHERE id = (SELECT min(id) FROM transformation)"""),
    ('jeubareme', 'délai de propagation', "UPDATE jeubareme SET delaipropagation = coalesce(delaipropagation, 0) + 1 WHERE id = (SELECT min(id) FROM jeubareme)"),
    ('baremejeubareme', 'début de validité, une seconde', "UPDATE baremejeubareme SET debutvalidite = debutvalidite + interval '1 second' WHERE id = (SELECT min(id) FROM baremejeubareme)"),
    ('bassin', "périmètre déplacé d'un millimètre", "UPDATE bassin SET perimetre = ST_Translate(perimetre, 0.001, 0) WHERE id = (SELECT min(id) FROM bassin)"),
    ('courseau', "tracé déplacé d'un millimètre", "UPDATE courseau SET trace = ST_Translate(trace, 0.001, 0) WHERE id = (SELECT min(id) FROM courseau)"),
    ('historique', 'une entrée changée', "UPDATE historique SET description = coalesce(description, '') || ' essai' WHERE id = (SELECT max(id) FROM historique)"),
    ('jms_jobs', 'une tâche de plus', """INSERT INTO jms_jobs (id, state, queue, priority, createdat, executeafter, command, args, maxruntime, maxretries)
        VALUES (nextval('jms_jobs_id_seq'), 'pending', 'essai', 0, now(), now(), 'essai', '[]', 0, 0)"""),
    ('autres tables', 'une unité renommée', "UPDATE unite SET libelle = libelle || ' essai' WHERE id = (SELECT min(id) FROM unite)"),
    ('autres tables', 'un droit retiré', "DELETE FROM role WHERE id = (SELECT min(id) FROM role)"),
    ('autres tables', "le téléphone d'un compte", "UPDATE utilisateur SET telephone = '0102030405' WHERE id = (SELECT min(id) FROM utilisateur)"),
    ('autres tables', 'une table laissée dans temp', "CREATE TABLE temp.tmp_essai (a int)"),
]


def run_selftest(args):
    """Le comparateur voit-il les erreurs ? Chaque erreur de SELFTEST sur une copie fraîche de BASE, puis
    la comparaison de cette copie à la copie intacte, par les requêtes et le verdict des autres modes.
    Le rapport n'écrit que le nom des erreurs : aucune donnée, aucune ligne de la base."""
    prepared, altered = 'bdoh_selftest_base', 'bdoh_selftest'
    copy_base(args.base, prepared)
    # Des lignes qu'une base n'a pas forcément : une seule borne, deux bornes, une lacune à -9999
    query(prepared, f"UPDATE mesure SET minimum = NULL, maximum = valeur + 1 WHERE id = {SELFTEST_ROWS['une borne']}", NEW_SERVER)
    query(prepared, f"UPDATE mesure SET minimum = valeur - 1, maximum = valeur + 1 WHERE id = {SELFTEST_ROWS['deux bornes']}", NEW_SERVER)
    query(prepared, f"UPDATE mesure SET valeur = -9999 WHERE id = {SELFTEST_ROWS['lacune']}", NEW_SERVER)
    # La dernière entrée de l'historique compte dans ce que lit sa requête
    historique = int(query(prepared, 'SELECT max(id) FROM historique', NEW_SERVER)[0][0]) - 1

    def lines(base, part):
        if part == 'autres tables':
            return other_tables_lines(base, STATE_QUERIES)
        return state_lines(base, historique, [part])[part]

    report = Report('selftest')
    for part, name, sql in SELFTEST:
        if args.only not in name:
            continue
        copy_base(prepared, altered)
        tag = query(altered, sql, NEW_SERVER)
        if not tag or tag[0][0].split()[-1] == '0':
            report.add(f'{part} : {name}', ['vue'], ['sans effet : aucune ligne touchée, cas à revoir'])
            continue
        verdict = classify(lines(prepared, part), lines(altered, part), exact=True)[0]
        report.add(f'{part} : {name}', ['vue'], ['vue' if verdict == 'différents' else f'classée « {verdict} »'])
    report.close()
    query_postgres = ['docker', 'exec', NEW_SERVER, 'psql', '-U', 'postgres', '-qc']
    for base in (prepared, altered):
        subprocess.run([*query_postgres, f'DROP DATABASE IF EXISTS {base}'], check=True, capture_output=True)


# --- La fusion d'OTHU ----------------------------------------------------------------------------------

# Les libellés des listes communes qu'OTHU prend de la production (dev/merge-othu/merge.sql) : table, colonnes
MERGED_LABELS = {'unite': ('libelle', 'libelleen'), 'typeparametre': ('nom', 'nomen'),
                 'familleparametres': ('nom', 'nomen'), 'commune': ('nom',)}


def run_merge(args):
    """La fusion d'OTHU (dev/plans/2026-11-13_othu-merge.md) : le nouveau BDOH sur la base d'OTHU (--base), contre le
    même code sur la base fusionnée (--merged). Une seule chose change ainsi, la base : le code a déjà été comparé à
    l'ancien sur OTHU. Les pages d'OTHU, sans compte, et les exports de ses chroniques ; les identifiants de la base
    fusionnée se traduisent par fusion_othu.id_map, et ce qui change avec la fusion est au registre (mode merge)."""
    slug = query(args.base, "SELECT slug FROM observatoire")[0][0]
    ids = {(t, int(o)): int(n) for t, o, n in query(args.merged, "SELECT tab, old_id, new_id FROM fusion_othu.id_map",
                                                    NEW_SERVER)}
    back = {(t, n): o for (t, o), n in ids.items()}
    chronique = re.compile(r'(?<=/chronique/)(\d+)|(?<=get-chronique-calculee\?id=)(\d+)|(?<="chronicleId": )(\d+)')
    qualite = re.compile(r'(?<="qualiteId": )(\d+)')

    def merged_path(path):
        return chronique.sub(lambda m: str(ids[('chronique', int(m[0]))]), path)

    def unmerged_line(line):
        line = chronique.sub(lambda m: str(back.get(('chronique', int(m[0])), m[0])), line)
        return qualite.sub(lambda m: str(back.get(('qualite', int(m[0])), m[0])), line)

    # Les libellés d'OTHU rapprochés d'un autre libellé de la production : réécrits dans les lignes de l'ancienne base
    renamed = {}
    for table, columns in MERGED_LABELS.items():
        cols = ', '.join(columns)
        before = {int(r[0]): r[1:] for r in query(args.base, f"SELECT id, {cols} FROM {table}", NEW_SERVER)}
        after = {int(r[0]): r[1:] for r in query(args.merged, f"""SELECT t.id, {cols} FROM {table} t
            WHERE t.id IN (SELECT new_id FROM fusion_othu.id_map WHERE tab = '{table}' AND NOT added)""", NEW_SERVER)}
        for (t, old), new in ids.items():
            if t == table and old in before and new in after:
                renamed.update({a: b for a, b in zip(before[old], after[new]) if a and b and a != b})
    # Sans tolérance d'arrondi : même code, même PostgreSQL, mêmes mesures
    report = Report('merge', exact=True)
    # Les familles des paramètres d'OTHU rapprochés d'un paramètre de la production rangé dans une autre famille
    family = "SELECT t.id, f.nom FROM typeparametre t JOIN familleparametres f ON f.id = t.familleparametres_id"
    before = dict(map(tuple, query(args.base, family, NEW_SERVER)))
    after = dict(map(tuple, query(args.merged, family, NEW_SERVER)))
    families = sorted({name for (t, old), new in ids.items() if t == 'typeparametre'
                       and before.get(str(old)) != after.get(str(new)) for name in (before[str(old)], after[str(new)])})
    # Les anciens administrateurs d'OTHU, sous le nom de leur compte dans la base fusionnée (celui de la production pour
    # un compte rapproché)
    merged_admins = [str(ids[('utilisateur', int(r[0]))]) for r in query(args.base, "SELECT id FROM utilisateur WHERE roleadmin IS NOT NULL", NEW_SERVER)]
    admins = query(args.merged, f"SELECT prenom, nom FROM utilisateur WHERE id IN ({', '.join(merged_admins)})", NEW_SERVER) if merged_admins else []
    report.rules += [rule for rule in expected.merge_rules(
        renamed, query(args.merged, f"SELECT slug, nom FROM observatoire WHERE slug <> '{slug}'", NEW_SERVER), families,
        admins) if rule]

    def fetch(paths):
        client = Client(SIDES['new'], None, slug)
        return [page_lines(client.side.url, *client.get(path), strip_managers=False) for path in paths]

    paths = [p for p in page_cases(args.base) if p.startswith(f'/{slug}/') and args.only in p]
    cases, _ = export_cases(args.base)
    cases = [c for c in cases if args.only in ' '.join(c)]

    def exports(console, translate):
        out = []
        for case in cases:
            # Les chroniques, entre la fin de la période et les options : une ou plusieurs
            first, last = max(i for i, a in enumerate(case) if 'T' in a and ':' in a) + 1, case.index('--format')
            case = [str(ids[('chronique', int(a))]) if translate and first <= i < last else a for i, a in enumerate(case)]
            r = subprocess.run([*console, *case, '--env=prod'], capture_output=True, text=True)
            out.append([export_line(line) for line in [f'code de sortie {r.returncode}', *r.stdout.splitlines(),
                                                       *r.stderr.splitlines()] if not line.startswith('# Printing ')])
        return out

    with new_on(args.base, args.base) as console:
        old_pages, old_exports = fetch(paths), exports(console, False)
    with new_on(args.merged, args.base) as console:
        new_pages, new_exports = fetch([merged_path(p) for p in paths]), exports(console, True)
    for path, old, new in zip(paths, old_pages, new_pages):
        report.add(f'anonyme {path}', old, [unmerged_line(line) for line in new])
    for case, old, new in zip(cases, old_exports, new_exports):
        report.add(' '.join(case), old, new)
    report.close()


def run_fingerprints(args):
    """Deux empreintes de make fingerprint, table par table, en comptes seulement : rien de ce qui nomme
    une chronique n'est écrit."""
    def load(path):
        return {tuple(fields[:2]): tuple(fields[2:]) for fields in (line.strip().split(';') for line in open(path))
                if len(fields) == 4}

    if len(args.files) != 2:
        sys.exit('Il faut deux fichiers : compare.py fingerprints A B')
    a, b = load(args.files[0]), load(args.files[1])
    for table in sorted({key[0] for key in {*a, *b}}):
        ka, kb = {k for k in a if k[0] == table}, {k for k in b if k[0] == table}
        same = sum(a[k] == b[k] for k in ka & kb)
        counts = sum(a[k][0] != b[k][0] for k in ka & kb)
        print(f"{table} : {len(ka)} et {len(kb)} chroniques, {same} identiques, {counts} de compte différent,"
              f" {len(ka & kb) - same - counts} de même compte et d'empreinte différente, {len(ka ^ kb)} d'un seul côté ;"
              f" {sum(int(a[k][0]) for k in ka)} et {sum(int(b[k][0]) for k in kb)} lignes")
        Report.failed = Report.failed or same != len(ka) or same != len(kb)


def main():
    global CASES_SERVER
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('what', choices=['pages', 'exports', 'state', 'queue', 'imports', 'accounts', 'admin',
                                         'theia', 'merge', 'fingerprints', 'selftest'])
    parser.add_argument('files', nargs='*', help='pour fingerprints : les deux empreintes à comparer')
    parser.add_argument('--old', default='reference', choices=SIDES)
    parser.add_argument('--new', default='reference', choices=SIDES)
    parser.add_argument('--base', default='bdoh_small', help='base où tirer les cas')
    parser.add_argument('--merged', help="merge : la base où OTHU a été fondu (dev/merge-othu/merge.sh)")
    parser.add_argument('--server', default=CASES_SERVER, help='conteneur du serveur de cette base')
    parser.add_argument('--only', default='', help='ne garder que les cas qui contiennent ce texte')
    parser.add_argument('--jobs', type=int, default=6, help='requêtes menées en parallèle')
    parser.add_argument('--profile', help='un seul profil (anonyme, utilisateur, gestionnaire, administrateur)')
    parser.add_argument('--same', action='store_true', help="state : l'ancien contre lui-même, pour mesurer le bruit")
    parser.add_argument('--inject-sql', metavar='FICHIER', help='state, exports : du SQL à jouer sur la copie du nouveau (mutants.py)')
    parser.add_argument('--random', type=int, default=0, metavar='N', help='exports : N exports de plus, tirés au hasard')
    parser.add_argument('--seed', type=int, default=1, help='exports : la graine de ces tirages, à noter avec le rapport')
    args = parser.parse_args()
    if args.inject_sql and args.what not in ('state', 'exports'):
        parser.error('--inject-sql ne vaut que pour state et exports')
    CASES_SERVER = args.server
    {'pages': run_pages, 'exports': run_exports, 'state': run_state, 'queue': run_queue, 'imports': run_imports,
     'accounts': run_accounts, 'admin': run_admin, 'theia': run_theia, 'merge': run_merge,
     'fingerprints': run_fingerprints, 'selftest': run_selftest}[args.what](args)
    return 1 if Report.failed else 0


if __name__ == '__main__':
    sys.exit(main())
