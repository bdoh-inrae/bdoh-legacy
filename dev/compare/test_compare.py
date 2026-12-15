"""Les fonctions de compare.py, sans base ni instance : éprouve-t-il ce qu'il prétend voir ?

    python3 -m unittest discover -s dev/compare

Chaque cas part d'une erreur qu'un portage peut faire, et vérifie qu'elle n'est pas prise pour un
arrondi ni effacée par une normalisation. Les erreurs sur les données elles-mêmes se jouent sur une
copie de base : compare.py selftest.
"""

import datetime
import importlib.util
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('compare', Path(__file__).with_name('compare.py'))
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


class Rounding(unittest.TestCase):
    """same_but_rounding : seuls les nombres décimaux s'arrondissent."""

    def test_admitted(self):
        for name, old, new in [
            ('dernier chiffre, en trois décimales', '20/01/2024 12:00:00;9.938;v;;', '20/01/2024 12:00:00;9.939;v;;'),
            ('une retenue', 'valeur 9.999', 'valeur 10.000'),
            ('-0 et 0', 'valeur -0.000', 'valeur 0.000'),
            ('virgule de l\'ancien, même valeur', 'altitude 3,34', 'altitude 3.34'),
            ('zéros de fin', 'valeur 1.50', 'valeur 1.5'),
            ('15 et 17 chiffres, PostgreSQL 11 et 17', 'valeur 2.8675', 'valeur 2.8674999999999998'),
            ('15 et 17 chiffres, entier apparent', 'valeur 100', 'valeur 100.00000000000001'),
            ('notation scientifique, même valeur', 'valeur 1.0E-5', 'valeur 1.0e-5'),
        ]:
            with self.subTest(name):
                self.assertTrue(compare.same_but_rounding(old, new))

    def test_refused(self):
        for name, old, new in [
            ('heure décalée d\'une heure', '05/01/2024 12:00:00;3.500;v', '05/01/2024 13:00:00;3.500;v'),
            ('jour décalé', '05/01/2024 12:00:00;3.500;v', '06/01/2024 12:00:00;3.500;v'),
            ('année décalée', '05/01/2024;3.5', '05/01/2025;3.5'),
            ('date ISO décalée', '2024-01-05 12:00:00;3.5', '2024-01-06 12:00:00;3.5'),
            ('date ISO, une heure', '2024-01-05T12:00:00+01:00', '2024-01-05T13:00:00+01:00'),
            ('fuseau d\'une date', '2024-01-05T12:00:00+01:00', '2024-01-05T12:00:00+00:00'),
            ('minutes', 'à 12:30', 'à 12:31'),
            ('deux unités du dernier chiffre', 'valeur 3.500', 'valeur 3.502'),
            ('nombre de mesures', 'nbmesures 1000', 'nbmesures 1001'),
            ('compteur en JSON', '{"id": 7, "nbmesures": 1000}', '{"id": 7, "nbmesures": 1001}'),
            ('identifiant dans une adresse', '/obs/chronique/1234/measures', '/obs/chronique/1235/measures'),
            ('code de sortie', 'code de sortie 0', 'code de sortie 1'),
            ('statut', 'statut 500', 'statut 501'),
            ('qualité dans une ligne d\'état', '7\t1000\t2024;3.5;12', '7\t1000\t2024;3.5;13'),
            ('virgule décimale, autre valeur', 'altitude 3,34', 'altitude 4,30'),
            ('virgule contre point, autre valeur', 'altitude 3,34', 'altitude 3.35'),
            ('entier devenu décimal', 'valeur 100', 'valeur 100.9'),
            ('autres décimales, autre valeur', 'valeur 3.5', 'valeur 3.51'),
            ('liste d\'entiers', '{1,2}', '{1,3}'),
            ('nombre dans un mot', 'chronique Q12', 'chronique Q13'),
            ('empreinte', '7\t10\tabc123', '7\t10\tabc124'),
            ('signe', 'valeur 1.000', 'valeur -1.000'),
            ('texte', 'valeur 3.5 m', 'valeur 3.5 cm'),
        ]:
            with self.subTest(name):
                self.assertFalse(compare.same_but_rounding(old, new))


class Verdict(unittest.TestCase):
    """classify : la catégorie du rapport."""

    def test_categories(self):
        lines = ['statut 200', 'T Une ligne', 'T 3.500']
        self.assertEqual(compare.classify(lines, lines)[0], 'identiques')
        self.assertEqual(compare.classify(lines, [*lines[:2], 'T 3.501'])[0], 'à un arrondi près')
        self.assertEqual(compare.classify(lines, [*lines[:2], 'T 3.502'])[0], 'différents')
        self.assertEqual(compare.classify(lines, [lines[1], lines[0], lines[2]])[0], 'même contenu, autre ordre')
        self.assertEqual(compare.classify(lines, lines[:2])[0], 'différents')
        self.assertEqual(compare.classify(lines, [])[0], 'différents')
        self.assertEqual(compare.classify(['conforme'], ['non conforme : 2 au lieu de 3'])[0], 'différents')

    def test_a_database_state_has_no_tolerance(self):
        self.assertEqual(compare.classify(['{"a": 3.500}'], ['{"a": 3.501}'], exact=True)[0], 'différents')
        self.assertEqual(compare.classify(['{"a": 3.500}'], ['{"a": 3.501}'])[0], 'à un arrondi près')

    def test_a_shifted_export_is_a_difference(self):
        # Toute la chronique décalée d'une heure : la plus coûteuse des erreurs de fuseau
        old = [f'05/01/2024 {h:02}:00:00;1.000;v;;' for h in range(8)]
        new = [f'05/01/2024 {h + 1:02}:00:00;1.000;v;;' for h in range(8)]
        self.assertEqual(compare.classify(old, new)[0], 'différents')

    def test_lengths_differ_and_rounding(self):
        old = ['T a', 'T 3.500', 'T b']
        new = ['T a', 'T 3.501', 'T b', 'T c']
        self.assertEqual(compare.classify(old, new)[0], 'différents')


class Pages(unittest.TestCase):
    """page_lines : une normalisation ne doit pas effacer ce qu'une page montre."""

    @staticmethod
    def lines(body, status=200, kind='text/html'):
        return compare.page_lines('http://site', status, {'Content-Type': kind}, body.encode())

    def test_shown_content_counts(self):
        for name, old, new in [
            ('texte', '<p>12 mesures</p>', '<p>13 mesures</p>'),
            ('lien', '<a href="/a/1">x</a>', '<a href="/a/2">x</a>'),
            ('champ', '<input name="a" value="1">', '<input name="a" value="2">'),
            ('champ coché', '<input type="checkbox" name="a" checked>', '<input type="checkbox" name="a">'),
            ('option choisie', '<select><option value="1" selected></select>', '<select><option value="1"></select>'),
            ('option', '<select><option value="1"></select>', '<select><option value="2"></select>'),
            ('attribut de données', '<div data-valeur="1"></div>', '<div data-valeur="2"></div>'),
            ('image', '<img src="/a.png">', '<img src="/b.png">'),
            ('image datée, autre fichier', '<img src="/a.png?v=1">', '<img src="/b.png?v=1">'),
            ('paramètre qui ressemble à la date', '<a href="/a?view=1">x</a>', '<a href="/a?view=2">x</a>'),
            ('formulaire', '<form action="/a"></form>', '<form action="/b"></form>'),
            ('script', '<script>var a = 1;</script>', '<script>var a = 2;</script>'),
        ]:
            with self.subTest(name):
                self.assertNotEqual(self.lines(old), self.lines(new))

    def test_status_and_redirect_count(self):
        self.assertNotEqual(self.lines('x', 200), self.lines('x', 500))
        a = compare.page_lines('http://site', 302, {'Content-Type': 'text/html', 'Location': 'http://site/a'}, b'')
        b = compare.page_lines('http://site', 302, {'Content-Type': 'text/html', 'Location': 'http://site/b'}, b'')
        self.assertNotEqual(a, b)

    def test_markup_and_wiring_do_not_count(self):
        for name, old, new in [
            ('balisage', '<div class="a"><p>x</p></div>', '<section class="b"><p>x</p></section>'),
            ('empreinte d\'un fichier', '<script src="/assets/a.0123456789abcdef.js"></script>',
             '<script src="/assets/a.fedcba9876543210.js"></script>'),
            ("date d'un fichier", '<link rel="stylesheet" href="/css/themes/A.min.css">',
             '<link rel="stylesheet" href="/css/themes/A.min.css?v=1794485348">'),
            ("date d'une image, avant son texte", '<img src="/uploads/A-logo.png" alt="A">',
             '<img src="/uploads/A-logo.png?v=1794485348" alt="A">'),
            ('jeton CSRF', '<input type="hidden" name="_csrf_token" value="a">',
             '<input type="hidden" name="_csrf_token" value="b">'),
            ('câblage de Stimulus', '<div data-controller="a"></div>', '<div></div>'),
            ('paramètres dans un autre ordre', '<a href="/x?b=2&a=1"></a>', '<a href="/x?a=1&b=2"></a>'),
            ('espace codée autrement', '<a href="/x?a=b+c"></a>', '<a href="/x?a=b%20c"></a>'),
        ]:
            with self.subTest(name):
                self.assertEqual(self.lines(old), self.lines(new))

    def test_json_values_count(self):
        self.assertNotEqual(self.lines('{"a": 1}', kind='application/json'), self.lines('{"a": 2}', kind='application/json'))
        self.assertEqual(self.lines('{"a": 1, "b": 2}', kind='application/json'),
                         self.lines('{"b": 2, "a": 1}', kind='application/json'))


class Reserved(unittest.TestCase):
    """reserved_problems : une chronique en accès restreint ne se propose plus « sur demande »."""

    def test_the_old_wording_is_seen(self):
        old = "Leurs métadonnées restent visibles, leurs valeurs sont fournies sur demande : créez un compte."
        self.assertEqual(compare.reserved_problems('fr', '/terms_of_use', old, ['réservées aux membres']),
                         ['fr /terms_of_use : « réservées aux membres » absent', 'fr /terms_of_use : « sur demande » encore écrit'])
        self.assertEqual(compare.reserved_problems('en', '/', 'closed data on access request.', []),
                         ['en / : « closed data » encore écrit', 'en / : « on access request » encore écrit'])

    def test_the_request_of_a_member_stays(self):
        new = "Elles sont réservées aux membres de leur observatoire. Un membre en demande l'accès depuis son compte."
        self.assertEqual(compare.reserved_problems('fr', '/terms_of_use', new, ['réservées aux membres']), [])


class Moments(unittest.TestCase):
    """Les masques du moment : ce qui change d'une exécution à l'autre, et rien d'autre."""

    def test_the_day_of_a_qtvar_header(self):
        today, yesterday = compare.recent_days()
        line = 'DEB;EXP-HYDRO;"EXPORT DE DONNEES A PARTIR DE BDOH";{};IRSTEA;1997-1;;;'
        self.assertEqual(compare.export_line(line.format(f'{today:%Y%m%d}')),
                         compare.export_line(line.format(f'{yesterday:%Y%m%d}')))
        self.assertNotEqual(compare.export_line(line.format(f'{today:%Y%m%d}')), compare.export_line(line.format('20240105')))

    def test_a_measure_of_the_same_day_stays(self):
        today = compare.recent_days()[0]
        line = f'01;X;{today:%Y%m%d};1200;3.500;;'
        self.assertEqual(compare.export_line(line), line)

    def test_the_head_of_an_export(self):
        self.assertEqual(compare.export_line('Export du 05/01/2024 12:00 au format Bdoh'),
                         compare.export_line('Export du 06/01/2024 13:00 au format Bdoh'))

    def test_moments_of_a_job(self):
        mask = compare.moment_mask()
        today, yesterday = compare.recent_days()
        a = f'bdoh:compute:filling_rates ["12", "{today}T00:01:02+00:00"]'
        b = f'bdoh:compute:filling_rates ["12", "{yesterday}T23:59:02+00:00"]'
        self.assertEqual(mask.sub('<m>', a), mask.sub('<m>', b))
        for kept in ['["12", "2024-01-05T00:01:02+00:00"]',
                     f'["13", "{today}T00:01:02+00:00"]']:
            with self.subTest(kept):
                self.assertNotEqual(mask.sub('<m>', a), mask.sub('<m>', kept))

    def test_two_days_only(self):
        old = datetime.date.today() - datetime.timedelta(days=2)
        self.assertEqual(compare.moment_mask().sub('<m>', f'{old}T00:00:00'), f'{old}T00:00:00')


class Reports(unittest.TestCase):
    """Report : un fichier d'écarts par cas, même quand leurs noms se confondent."""

    def test_two_names_that_look_alike(self):
        with tempfile.TemporaryDirectory() as out:
            compare.OUT = Path(out)
            report = compare.Report('essai')
            with redirect_stdout(io.StringIO()):
                report.add("export 12 '+01:00'", ['a'], ['b'])
                report.add("export 12 '-01:00'", ['a'], ['c'])
            self.assertEqual(len(list(report.dir.glob('*.diff'))), 2)

    def test_the_same_name_keeps_its_file(self):
        with tempfile.TemporaryDirectory() as out:
            compare.OUT = Path(out)
            names = []
            for kind in ('un', 'deux'):
                report = compare.Report(kind)
                with redirect_stdout(io.StringIO()):
                    report.add('un cas', ['a'], ['b'])
                names.append(next(report.dir.glob('*.diff')).name)
            self.assertEqual(*names)


class Register(unittest.TestCase):
    """Le registre des écarts admis : ce qu'il admet, et surtout ce qu'il n'admet pas."""

    RULE = compare.expected.Rule('essai', r'page .*', 'essai', lines=('-T ancien', '+T nouveau', compare.expected.RX(r'\+T \d+ points?')))

    @staticmethod
    def rule(**fields):
        return compare.expected.Rule('essai', r'page .*', 'essai', **fields)

    def verdict(self, rules, name, old, new, exact=False):
        key, _, rounding = compare.classify(old, new, exact)
        return compare.registered(rules, name, key, old, new, exact, rounding)[0]

    def test_a_value_that_changes_is_never_admitted(self):
        # 3.500 et 3.501 : la comparaison le range à un arrondi près, le registre ne l'admet pas
        old, new = ['T a', 'T 3.500'], ['T a', 'T 3.501']
        self.assertEqual(self.verdict([], 'page x', old, new), 'différents')
        # Seule l'écriture change : la virgule de l'ancien, un zéro négatif, un zéro final
        for before, after in (('T 3,500', 'T 3.500'), ('T -0.000', 'T 0.000'), ('T 3.5', 'T 3.500')):
            with self.subTest(before=before):
                self.assertEqual(self.verdict([], 'page x', ['T a', before], ['T a', after]), 'à un arrondi près')

    def test_the_listed_lines_and_no_other(self):
        self.assertEqual(self.verdict([self.RULE], 'page a', ['T ancien'], ['T nouveau', 'T 3 points']), 'écarts admis')
        self.assertEqual(self.verdict([self.RULE], 'page a', ['T ancien', 'T x'], ['T nouveau', 'T y']), 'différents')

    def test_the_report_names_the_rules_that_explain(self):
        # Une règle de toute page (le menu des favoris) ne nomme pas un écart qu'une autre règle explique seule
        broad = compare.expected.Rule('essai', r'.*', 'toute page', lines=('+A /favorites',))
        old, new = ['T ancien'], ['T nouveau']
        key, _, rounding = compare.classify(old, new)
        self.assertEqual(compare.registered([broad, self.RULE], 'page a', key, old, new, False, rounding),
                         ('écarts admis', [self.RULE]))
        old, new = ['T ancien'], ['T nouveau', 'A /favorites']
        key, _, rounding = compare.classify(old, new)
        self.assertEqual(compare.registered([broad, self.RULE], 'page a', key, old, new, False, rounding),
                         ('écarts admis', [broad, self.RULE]))

    def test_an_expression_covers_the_whole_line(self):
        self.assertEqual(self.verdict([self.RULE], 'page a', [], ['T 3 points de plus']), 'différents')

    def test_a_rule_only_for_its_cases(self):
        self.assertEqual(self.verdict([self.RULE], 'autre page', ['T ancien'], ['T nouveau']), 'différents')
        self.assertEqual(self.verdict([self.RULE], 'une page a', ['T ancien'], ['T nouveau']), 'différents')

    def test_a_mask_admits_one_field_only(self):
        rule = self.rule(masks=((r'^(\{"id": 8, .*"a": )\d+', r'\1<m>'),))
        admitted = ['{"id": 8, "a": 1, "b": 2}'], ['{"id": 8, "a": 5, "b": 2}']
        self.assertEqual(self.verdict([rule], 'page a', *admitted, exact=True), 'écarts admis')
        for name, old, new in [('un autre champ', '{"id": 8, "a": 1, "b": 2}', '{"id": 8, "a": 5, "b": 3}'),
                               ('une autre ligne', '{"id": 9, "a": 1, "b": 2}', '{"id": 9, "a": 5, "b": 2}')]:
            with self.subTest(name):
                self.assertEqual(self.verdict([rule], 'page a', [old], [new], exact=True), 'différents')

    def test_what_must_be_there(self):
        rule = compare.expected.replaced('essai', r'page .*', 'essai', 301, '+redirection /a')
        self.assertEqual(self.verdict([rule], 'page a', ['statut 200', 'T x'], ['statut 301', 'redirection /a']), 'écarts admis')
        # La page a perdu une ligne, sans être remplacée : ce n'est pas l'écart admis
        self.assertEqual(self.verdict([rule], 'page a', ['statut 200', 'T x'], ['statut 200']), 'différents')
        self.assertEqual(self.verdict([rule], 'page a', ['statut 200'], ['statut 500']), 'différents')

    def test_another_order_needs_a_named_list(self):
        old, new = ['T a', 'T b'], ['T b', 'T a']
        self.assertEqual(self.verdict([], 'page a', old, new), 'différents')
        self.assertEqual(self.verdict([self.RULE], 'page a', old, new), 'différents')
        self.assertEqual(self.verdict([self.rule(order=True)], 'page a', old, new), 'même contenu, autre ordre')

    def test_a_named_list_admits_the_order_only(self):
        self.assertEqual(self.verdict([self.rule(order=True)], 'page a', ['T a'], ['T b']), 'différents')

    def test_a_report_fails_on_what_is_not_admitted(self):
        with tempfile.TemporaryDirectory() as out:
            compare.OUT = Path(out)
            compare.Report.failed = False
            report = compare.Report('essai')
            report.rules = [self.RULE]
            with redirect_stdout(io.StringIO()):
                report.add('page a', ['T ancien'], ['T nouveau'])
                report.close()
            self.assertEqual(report.counts['écarts admis'], 1)
            self.assertFalse(compare.Report.failed)
            # Un écart admis garde son fichier : il se relit, et mutants.py en lit l'empreinte
            self.assertEqual(len(list(report.dir.glob('*.diff'))), 1)
            with redirect_stdout(io.StringIO()):
                report.add('page b', ['T x'], ['T y'])
                report.close()
            self.assertTrue(compare.Report.failed)
            compare.Report.failed = False

    def test_a_report_says_what_no_rule_admits(self):
        # En tête du fichier d'un cas différent : la ligne qu'aucune règle n'admet, pas celles que la règle admet
        with tempfile.TemporaryDirectory() as out:
            compare.OUT = Path(out)
            report = compare.Report('essai')
            report.rules = [self.RULE]
            with redirect_stdout(io.StringIO()):
                report.add('page a', ['T ancien', 'T x'], ['T nouveau', 'T y'])
            text = next(report.dir.glob('*.diff')).read_text().split('\n')
            self.assertEqual(text[1:4], ["Lignes qu'aucune règle n'admet :", '-T x', '+T y'])
            compare.Report.failed = False

    def test_a_report_names_the_rules_that_served_nothing(self):
        with tempfile.TemporaryDirectory() as out:
            compare.OUT = Path(out)
            report = compare.Report('essai')
            report.rules = [self.RULE]
            with redirect_stdout(io.StringIO()):
                report.close()
            self.assertIn('Règle sans écart', (report.dir / 'rapport.txt').read_text())

    def test_each_rule_says_why_in_the_differences(self):
        text = (Path(__file__).resolve().parent.parent / 'differences.md').read_text()
        for rule in [*compare.expected.RULES, *compare.expected.qjo_rules(['9', '936']), *compare.expected.account_rules(['800', '801', '802']),
                     *compare.expected.admin_rules('800', ['1'], True), *compare.expected.portal_rules({'utilisateur': 'Camille Essai'}),
                     *compare.expected.description_rules([(['T a', 'T b'], ['T a b'])])]:
            with self.subTest(rule.case):
                self.assertIn(f'**{rule.why}', text)

    def test_each_rule_reads(self):
        for rule in [*compare.expected.RULES, *compare.expected.qjo_rules(['9', '936']), *compare.expected.account_rules(['800', '801', '802']),
                     *compare.expected.admin_rules('800', ['1'], True), *compare.expected.portal_rules({'utilisateur': 'Camille Essai'}),
                     *compare.expected.description_rules([(['T a', 'T b'], ['T a b'])])]:
            with self.subTest(rule.case):
                re.compile(rule.case)
                for pattern, _ in rule.masks:
                    re.compile(pattern)
                self.assertTrue(rule.lines or rule.masks or rule.order or rule.rewrite)

    def test_a_faulty_export_is_not_admitted(self):
        # Une valeur fausse à côté de l'écart admis des licences : le mode échoue
        rules = [r for r in compare.expected.RULES if r.mode == 'exports']
        old = ['code de sortie 0', '# Ignoring ConditionsGeneralesUtilisation.pdf', '01/01/2024;1.500;v']
        licence = ['# Ignoring Licence-Ouverte-2.0-fr.pdf', '# Ignoring Open-Licence-2.0-en.pdf']
        name = 'bdoh:export:identical x'
        self.assertEqual(self.verdict(rules, name, old, ['code de sortie 0', *licence, '01/01/2024;1.500;v']), 'écarts admis')
        self.assertEqual(self.verdict(rules, name, old, ['code de sortie 0', *licence, '01/01/2024;2.500;v']), 'différents')
        # Une valeur arrondie autrement, loin de l'écart admis des licences : l'arrondi ne se cache plus derrière lui.
        # La virgule de l'ancien (l'en-tête Qtvar d'une station), elle, n'est qu'une écriture.
        head = ['code de sortie 0', '# Ignoring ConditionsGeneralesUtilisation.pdf', 'Station X', '950;X;Y;3,34;;;;']
        new_head = ['code de sortie 0', *licence, 'Station X', '950;X;Y;3.34;;;;']
        self.assertEqual(self.verdict(rules, name, [*head, '01/01/2024;1.500;v'], [*new_head, '01/01/2024;1.500;v']), 'écarts admis')
        self.assertEqual(self.verdict(rules, name, [*head, '01/01/2024;1.500;v'], [*new_head, '01/01/2024;1.501;v']), 'différents')
        # La licence perdue : pas davantage
        self.assertEqual(self.verdict(rules, name, old, ['code de sortie 0', '01/01/2024;1.500;v']), 'différents')

    def test_a_faulty_import_on_another_chronique_is_not_admitted(self):
        rules = [r for r in compare.expected.RULES if r.mode == 'imports'] + compare.expected.qjo_rules(['9', '936'])
        self.assertEqual(self.verdict(rules, 'état mesure', ['mesure\t9\t10\t111'], ['mesure\t9\t20\t222'], exact=True), 'écarts admis')
        self.assertEqual(self.verdict(rules, 'état mesure', ['mesure\t10\t10\t111'], ['mesure\t10\t20\t222'], exact=True), 'différents')

    def test_the_points_of_a_chronique_show_nothing_else(self):
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        name = 'anonyme /DRAIX/LAVAL-AMONT/HT'
        self.assertEqual(self.verdict(rules, name, ['T a'], ['T a', 'T Points de contrôle (?) : Aucun']), 'écarts admis')
        self.assertEqual(self.verdict(rules, name, ['T a'], ['T a', 'T Points de contrôle (?) : Aucun', 'T 3.5']), 'différents')
        self.assertEqual(self.verdict(rules, 'gestionnaire /DRAIX/LAVAL-AMONT/HT', ['T a'], ['T a', 'T Points de contrôle (?) : Aucun']), 'différents')

    # L'en-tête d'une page de station, dans l'ancien, puis dans le nouveau (dev/differences.md, « En-tête, fil d'Ariane
    # et pied de page ») : les mêmes liens, rangés autrement, « BDOH » à la place du logo, le fil qui le nomme
    LANG = ['A #', 'D a data-toggle=dropdown', 'G /images/i18n/fr.png', 'T Français', 'A /select_lang/en',
            'G /images/i18n/gb.png', 'T English']
    # La langue dans le nouveau, « FR EN » (Lou, 2026-11-15) : le lien vers l'autre, puis le texte des deux
    NEW_LANG = ['A /select_lang/en', 'T FR EN']
    ACCOUNT = ['A /OBS/login', 'T Se connecter', 'T ou', 'A /OBS/user/new', 'T Créer un compte']
    SELECTOR = ['A #', 'D a data-toggle=dropdown', 'T Observatoires', 'A /?_observatoire=ALL', 'T Tous les observatoires',
                'A /AUTRE/home', 'T Autre', 'A /OBS/home', 'T Obs']
    # Le titre de l'onglet, déjà dans l'ordre du nouveau des deux côtés : sa règle a son test (« tab_title »)
    OLD_HEADER = ['T Station - Obs - BDOH', 'L stylesheet /css/themes/OBS.min.css', 'A https://obs.example/',
                  'G /uploads/OBS-logo.jpg Obs', 'A /OBS/home', 'T Obs', 'A /OBS/nos-donnees', 'T Consultation des données',
                  'A /OBS/contact', 'T Aide', *LANG, *ACCOUNT, *SELECTOR, 'A /OBS/home', 'T Accueil', 'T Station',
                  'D div data-notices=[]']
    NEW_HEADER = ['T Station - Obs - BDOH', 'L stylesheet /css/themes/OBS.min.css', 'A /', 'T BDOH', *SELECTOR,
                  'A /OBS/home', 'T Obs', 'A /OBS/nos-donnees', 'T Recherche', *NEW_LANG, 'A /help', 'T Aide',
                  *ACCOUNT, 'A /', 'T BDOH', 'A /OBS/home', 'T Obs', 'T Station', 'D div data-notices=[]']
    # Le compte d'un gestionnaire, dans l'ancien puis dans le nouveau : le nom ouvre son menu, le tableau de bord passe
    # en tête du menu Administration (Lou, 2026-11-13)
    OLD_MANAGER = ['D li data-original-title=Modifier votre compte data-placement=bottom data-toggle=tooltip',
                   'A /OBS/user/edit', 'T Camille Essai', 'A /OBS/logout', 'T Déconnexion', 'A /OBS/admin/dashboard',
                   'T Tableau de bord', 'A #', 'D a data-toggle=dropdown', 'T Administration', 'A /OBS/admin/station/list',
                   'T Stations', 'A #', 'D a data-toggle=dropdown', 'T Gestion des données', 'A /OBS/jobs/', 'T Jobs']
    NEW_MANAGER = ['A #', 'D a data-toggle=dropdown', 'T Administration', 'A /OBS/admin/dashboard', 'T Tableau de bord',
                   'A /OBS/admin/station/list', 'T Stations', 'A #', 'D a data-toggle=dropdown', 'T Gestion des données',
                   'A /OBS/jobs/', 'T Jobs', 'A #', 'D a data-toggle=dropdown', 'T Camille Essai', 'A /OBS/user/edit',
                   'T Modifier votre compte', 'A /OBS/logout', 'T Déconnexion']

    def test_each_page_of_a_log_is_rewritten(self):
        # Les étapes de state mêlent plusieurs pages, chacune après sa ligne « statut »
        page = lambda header: ['statut 200', 'type text/html', *header]
        old = ['vider une période : 302 /OBS/S/C', *page(self.OLD_HEADER), 'relance : 302', *page(self.OLD_HEADER)]
        new = ['vider une période : 302 /OBS/S/C', *page(self.NEW_HEADER), 'relance : 302', *page(self.NEW_HEADER)]
        self.assertEqual(compare.expected.per_page(compare.expected.header)(old), new)
        self.assertNotEqual(compare.expected.header(old), new)
        rules = [r for r in compare.expected.RULES if r.mode == 'state']
        self.assertEqual(self.verdict(rules, 'étapes', old, new), 'écarts admis')
        lost = [*new[:-2]]
        self.assertEqual(self.verdict(rules, 'étapes', old, lost), 'différents')

    def test_the_header_moves_its_links_and_loses_none(self):
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        name = 'anonyme /OBS/station/S'
        self.assertEqual(compare.expected.header(self.OLD_HEADER), self.NEW_HEADER)
        self.assertEqual(self.verdict(rules, name, self.OLD_HEADER, self.NEW_HEADER), 'écarts admis')
        new = self.NEW_HEADER
        for fault, faulty in [
            ("l'aide perdue", [l for l in new if l not in ('A /help', 'T Aide')]),
            ("l'aide aux gestionnaires de l'observatoire", [l if l != 'A /help' else 'A /OBS/contact' for l in new]),
            ('la recherche perdue', [l for l in new if l not in ('A /OBS/nos-donnees', 'T Recherche')]),
            ('un lien de plus', [*new[:4], 'A /ailleurs', 'T Ailleurs', *new[4:]]),
            ("l'ancien libellé gardé", [l if l != 'T Recherche' else 'T Consultation des données' for l in new]),
            ('le libellé intermédiaire', [l if l != 'T Recherche' else 'T Recherche avancée' for l in new]),
            ('la recherche dans la barre du compte', [*[l for l in new[:new.index('A /OBS/login')]
                                                         if l not in ('A /OBS/nos-donnees', 'T Recherche')],
                                                      'A /OBS/nos-donnees', 'T Recherche',
                                                      *new[new.index('A /OBS/login'):]]),
            ("le fil sans l'observatoire", [*new[:-4], 'T Station', 'D div data-notices=[]']),
            ('la connexion perdue', [l for l in new if l not in self.ACCOUNT]),
            ("l'en-tête de l'ancien gardé", self.OLD_HEADER),
            ("l'aide avant la langue", [*new[:new.index('A /select_lang/en')], 'A /help', 'T Aide', *self.NEW_LANG,
                                         *new[new.index('T Aide') + 1:]]),
        ]:
            with self.subTest(fault):
                self.assertEqual(self.verdict(rules, name, self.OLD_HEADER, faulty), 'différents')

    def test_the_help_reads_in_the_language_of_the_page(self):
        # « Aide » ou « Help », vers la même page de tout BDOH (Lou, 2026-11-16)
        en = ['A #', 'D a data-toggle=dropdown', 'G /images/i18n/gb.png', 'T English', 'A /select_lang/fr',
              'G /images/i18n/fr.png', 'T Français']
        k = self.OLD_HEADER.index('A /OBS/contact') + 2
        old = [*self.OLD_HEADER[:k], *en, *self.OLD_HEADER[k + len(self.LANG):]]
        new = compare.expected.header(old)
        self.assertEqual(new[new.index('A /help') + 1], 'T Help')

    def test_the_footer_loses_the_partner_logos_and_links_the_general_pages(self):
        # Le bloc Marianne et INRAE reste ; les logos des partenaires, avec ou sans lien, partent ; la ligne des liens
        # de tout BDOH le précède, dans la langue de la page (Lou, 2026-11-15 et 16)
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        tail = ['S /assets/manifest.js']
        links = compare.expected.FOOTER_LINKS['fr']
        old = ['T page', *compare.expected.FOOTER_INRAE, 'A https://a.example/', 'G /uploads/A-logo.png A',
               'G /uploads/B-logo.png B', *tail]
        new = ['T page', *links, *compare.expected.FOOTER_INRAE, *tail]
        self.assertEqual(compare.expected.footer(old), new)
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', old, new), 'écarts admis')
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', old, new[:-1]), 'différents')
        for lost in ('A /terms_of_use', 'A /legal', 'A /legal#accessibilite', 'A /help'):
            with self.subTest(lost):
                without = [l for l in new if l != lost]
                self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', old, without), 'différents')
        after = ['T page', *compare.expected.FOOTER_INRAE, *links, *tail]
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', old, after), 'différents')
        # Une page en anglais : le lien vers le français est dans son en-tête
        english = ['A /select_lang/fr', 'T FR EN', *old]
        self.assertEqual(compare.expected.footer(english),
                         ['A /select_lang/fr', 'T FR EN', 'T page', *compare.expected.FOOTER_LINKS['en'],
                          *compare.expected.FOOTER_INRAE, *tail])
        # Sans le bloc INRAE, rien ne se réécrit : l'écart se voit
        self.assertEqual(compare.expected.footer(old[2:]), old[2:])

    def test_the_contact_page_leads_to_the_managers_tab(self):
        # La page de contact renvoie à l'onglet des gestionnaires de l'accueil (Lou, 2026-11-16)
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        old = ['statut 200', 'type text/html', 'T Pour contacter un gestionnaire de cet observatoire adressez-vous à :',
               'T Camille', 'T Essai']
        new = ['statut 301', 'redirection /OBS/#managers', 'type text/html', 'T Redirecting to /OBS/#managers',
               'A /OBS/#managers', 'T Redirecting to /OBS/#managers.']
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/contact', old, new), 'écarts admis')
        for fault, faulty in [('ailleurs', [l.replace('#managers', '') for l in new]),
                              ('la page gardée', ['statut 200', 'type text/html', 'T Camille Essai'])]:
            with self.subTest(fault):
                self.assertEqual(self.verdict(rules, 'anonyme /OBS/contact', old, faulty), 'différents')

    def test_the_managers_tab_is_compared_apart(self):
        # Son contenu sort des pages comparées ; sa pastille reste, admise sur l'accueil seulement
        body = ('<ul><li><a href="#description">Présentation</a></li><li><a href="#managers">Gestionnaires</a></li></ul>'
                '<!-- Managers tab --><div id="managers"><span class="manager-name">Camille Essai</span></div>'
                '<!-- END_Managers tab --><p>Suite</p>').encode()
        lines = compare.page_lines('http://x', 200, {'Content-Type': 'text/html'}, body)
        self.assertNotIn('T Camille Essai', lines)
        self.assertIn('T Suite', lines)
        self.assertIn('T Camille Essai', compare.page_lines('http://x', 200, {'Content-Type': 'text/html'}, body,
                                                             strip_managers=False))
        rules = [r for r in compare.expected.RULES if r.mode == 'pages' and r.why == compare.expected.HOMES]
        old, new = ['T a'], ['A #managers', 'D a data-toggle=pill', 'T Gestionnaires', 'T a',
                             'S /bundles/irsteabdohconsult/js/read-more.js', 'S /bundles/irsteabdohconsult/js/home-tabs.js']
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/', old, new), 'écarts admis')
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', old, new), 'différents')

    def test_the_tab_title_puts_the_page_first(self):
        # La page, l'observatoire, puis BDOH (Lou, 2026-12-15) ; seule la première ligne de texte est le titre
        for mode in ('pages', 'admin', 'imports', 'accounts', 'theia'):
            rules = [r for r in compare.expected.RULES if r.mode == mode]
            for old, new in [('T BDOH - Draix - Chronique « LAVAL / Q »', 'T Chronique « LAVAL / Q » - Draix - BDOH'),
                             ('T BDOH - Draix', 'T Draix - BDOH'),
                             ('T BDOH - - Connexion', 'T Connexion - BDOH'),
                             ('T BDOH -', 'T BDOH'),
                             ('T BDOH Admin - Draix - Modifier « A - B »', 'T Modifier « A - B » - Draix - BDOH Admin'),
                             ('T BDOH Admin - Draix -', 'T Draix - BDOH Admin'),
                             ('T Accueil des Observatoires', 'T BDOH'),
                             ('T Page introuvable', 'T Page introuvable')]:
                with self.subTest(mode=mode, old=old):
                    self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', ['type text/html', old, 'T BDOH - Draix'],
                                                  ['type text/html', new, 'T BDOH - Draix']), 'identiques'
                                     if old == new else 'écarts admis')
            self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', ['T BDOH - Draix'], ['T Yzeron - BDOH']), 'différents')
        rules = [r for r in compare.expected.RULES if r.mode == 'state']
        self.assertEqual(self.verdict(rules, 'étapes', ['statut 200', 'T BDOH - Draix', 'statut 200', 'T BDOH - Yzeron'],
                                      ['statut 200', 'T Draix - BDOH', 'statut 200', 'T Yzeron - BDOH']), 'écarts admis')
        # Chaque page d'un cas qui en montre plusieurs, après sa ligne « type text/html »
        rules = [r for r in compare.expected.RULES if r.mode == 'accounts']
        self.assertEqual(self.verdict(rules, 'gestionnaire', ['type text/html', 'T BDOH - Draix', 'T a', 'type text/html', 'T BDOH - Draix - Droits'],
                                      ['type text/html', 'T Draix - BDOH', 'T a', 'type text/html', 'T Droits - Draix - BDOH']), 'écarts admis')
        # Après les autres réécritures : celle de la recherche reconnaît le titre de l'ancien
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/nos-donnees', ['type text/html', 'T BDOH - Draix - Recherche avancée'],
                                      ['type text/html', 'T Recherche - Draix - BDOH']), 'écarts admis')

    def test_the_titles_lose_their_quotes(self):
        # Le nom seul, puis ce qu'est la page (Lou, 2026-11-16)
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        for old, new in [('T Station « Laval amont »', 'T Laval amont Station'),
                         ('T Chronique « LAVAL / Q »', 'T LAVAL / Q Chronique'),
                         ('T Jeu(x) de données « Débits de Draix »', 'T Débits de Draix Jeu de données'),
                         ('T Time series “ LAVAL / Q ”', 'T LAVAL / Q Time series'),
                         ('T Dataset “ Draix flows ”', 'T Draix flows Dataset')]:
            with self.subTest(old):
                self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', ['T a', old], ['T a', new]), 'écarts admis')
                self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', ['T a', old], ['T a', old]), 'différents')
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/station/S', ['T Station « Laval »'], ['T Station Autre']),
                         'différents')

    def test_the_terms_of_an_observatory_lead_to_the_common_page(self):
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        old = ['statut 200', 'type application/octet-stream']
        self.assertEqual(self.verdict(rules, 'anonyme /OBS/terms_of_use', old,
                                      ['statut 301', 'redirection /terms_of_use']), 'écarts admis')
        for fault, faulty in [('ailleurs', ['statut 301', 'redirection /OBS/home']),
                              ('la page de l’observatoire', ['statut 200', 'type text/html']),
                              ('introuvable', ['statut 404', 'type text/html'])]:
            with self.subTest(fault):
                self.assertEqual(self.verdict(rules, 'anonyme /OBS/terms_of_use', old, faulty), 'différents')
        # Les fiches de Theia citent la page commune
        rules = [r for r in compare.expected.RULES if r.mode == 'theia']
        old = ['{', '  "urlDataPolicy": "<site>/DRAIX/terms_of_use",', '}']
        new = ['{', '  "urlDataPolicy": "<site>/terms_of_use",', '}']
        self.assertEqual(self.verdict(rules, 'JSON DRAIX', old, new), 'écarts admis')
        self.assertEqual(self.verdict(rules, 'JSON DRAIX', old, ['{', '  "urlDataPolicy": "<site>/ailleurs",', '}']),
                         'différents')
        # La page du contrôle des fiches, qui les cite d'une ligne
        old = ['T a', 'T {"x":1,"urlDataPolicy":"<site>\\/DRAIX\\/terms_of_use"}']
        new = ['T a', 'T {"x":1,"urlDataPolicy":"<site>\\/terms_of_use"}']
        self.assertEqual(self.verdict(rules, 'contrôle DRAIX', old, new), 'écarts admis')
        self.assertEqual(self.verdict(rules, 'contrôle DRAIX', old, old), 'différents')
        self.assertEqual(self.verdict(rules, 'contrôle DRAIX', old, [new[0], new[1].replace('"x":1', '"x":2')]), 'différents')

    def test_the_language_reads_fr_en(self):
        en = ['A #', 'D a data-toggle=dropdown', 'G /images/i18n/gb.png', 'T English', 'A /select_lang/fr',
              'G /images/i18n/fr.png', 'T Français']
        self.assertEqual(compare.expected.lang_switch(self.LANG), ['A /select_lang/en', 'T FR EN'])
        self.assertEqual(compare.expected.lang_switch(en), ['A /select_lang/fr', 'T FR EN'])
        self.assertEqual(compare.expected.lang_switch(self.LANG[:-1] + ['T Deutsch']), self.LANG[:-1] + ['T Deutsch'])

    def test_the_account_of_a_manager_opens_a_menu(self):
        rules = [r for r in compare.expected.RULES if r.mode == 'pages']
        name = 'gestionnaire /OBS/station/S'
        old = [l for k in self.OLD_HEADER for l in (self.OLD_MANAGER if k == 'A /OBS/login' else [k])
               if l not in self.ACCOUNT[1:]]
        new = [l for k in self.NEW_HEADER for l in (self.NEW_MANAGER if k == 'A /OBS/login' else [k])
               if l not in self.ACCOUNT[1:]]
        self.assertEqual(compare.expected.header(old), new)
        favorites = ['A /favorites', 'T Mes favoris']
        # Les favoris, dans la barre du compte seulement, plus dans son menu (Lou, 2026-11-15) ; la barre du haut finit
        # par l'aide
        lang_end = new.index('T Aide') + 1
        with_favorites = [*new[:lang_end], *favorites, *new[lang_end:]]
        self.assertEqual(self.verdict(rules, name, old, with_favorites), 'écarts admis')
        for fault, faulty in [
            ('la déconnexion perdue', [l for l in with_favorites if l not in ('A /OBS/logout', 'T Déconnexion')]),
            ('le tableau de bord perdu', [l for l in with_favorites if l not in ('A /OBS/admin/dashboard', 'T Tableau de bord')]),
            ('le nom hors du menu', [l for l in with_favorites if l != 'T Camille Essai']),
            ("l'ancien compte gardé", [*new[:lang_end], *favorites, *self.OLD_MANAGER, *new[new.index('T Déconnexion') + 1:]]),
        ]:
            with self.subTest(fault):
                self.assertEqual(self.verdict(rules, name, old, faulty), 'différents')

    def test_no_more_mail_to_managers_and_nothing_else_lost(self):
        rules = [r for r in compare.expected.RULES if r.mode == 'accounts']
        welcome = ['Sujet : Bienvenue', 'De : BDOH <bdoh@inrae.fr>', 'À : <a@example.invalid>', 'Bonjour']
        managers = ['Sujet : BDOH : nouvel utilisateur', 'De : BDOH <bdoh@inrae.fr>', 'À : <g@example.invalid>',
                    'Camille Essai a créé un compte sur BDOH.', '', '<site>/OBS/user/right/a@example.invalid']
        need = ["Sujet : BDOH : nouvelle demande d'accès", 'De : BDOH <bdoh@inrae.fr>', 'À : <g@example.invalid>', 'Camille']
        old = [*need, *managers, *welcome]
        self.assertEqual(self.verdict(rules, 'courriels', old, [*need, *welcome]), 'écarts admis')
        for fault, faulty in [('le courriel encore envoyé', old),
                              ('la demande d’accès perdue', welcome),
                              ('la demande d’accès sans destinataire', [*need[:2], *need[3:], *welcome])]:
            with self.subTest(fault):
                self.assertEqual(self.verdict(rules, 'courriels', old, faulty), 'différents')

    def test_a_header_that_is_not_recognized_stays_as_it_was(self):
        for lines in (['T a', 'T b'], [l for l in self.OLD_HEADER if l != 'T English'],
                      [l for l in self.OLD_HEADER if l != 'A /?_observatoire=ALL']):
            with self.subTest(len(lines)):
                self.assertEqual(compare.expected.header(lines), lines)

    def test_the_title_of_an_observatory_home(self):
        # Le fil de l'accueil d'un observatoire : « Accueil », sans lien
        old = [*self.OLD_HEADER[:-4], 'T Accueil', 'T « Obs » Bienvenue', 'D div data-notices=[]']
        new = compare.expected.header(old)
        self.assertEqual(new[-5:], ['T BDOH', 'T Obs', 'A https://obs.example/', "T Obs Site de l'observatoire Observatoire",
                                    'D div data-notices=[]'])
        # Sans site, ni lien ni mention
        old = [l for l in old if l != 'A https://obs.example/']
        self.assertEqual(compare.expected.header(old)[-2:], ['T Obs Observatoire', 'D div data-notices=[]'])

    def test_a_page_without_breadcrumb_gets_its_beginning(self):
        old = [*self.OLD_HEADER[:-4], 'T Contact', 'D div data-notices=[]']
        self.assertEqual(compare.expected.header(old)[-6:], ['A /', 'T BDOH', 'A /OBS/home', 'T Obs', 'T Contact',
                                                            'D div data-notices=[]'])

    def test_the_portal_shows_the_account_and_nothing_else(self):
        old = ['T BDOH', 'G /images/inrae_logo.svg Irstea', *self.LANG, *self.SELECTOR, 'T Présentation']
        # L'aide, que l'ancien n'avait pas sur le portail, y mène à la page de tout BDOH (Lou, 2026-11-16)
        new = ['T BDOH', 'A /', 'T BDOH', *self.SELECTOR, *self.NEW_LANG, 'A /help', 'T Aide']
        # La règle de l'en-tête et celles du portail seules : les autres écarts du portail (carte, fiches) ont leurs règles
        portal = compare.expected.portal_rules({'utilisateur': 'Camille Essai'})
        rules = [r for r in compare.expected.RULES if r.mode == 'pages' and r.rewrite] + portal
        guest = [*new, *(l[1:] for l in compare.expected.PORTAL_GUEST), 'T BDOH', 'T Présentation']
        user = [*new, 'A #', 'D a data-toggle=dropdown', 'T Camille Essai', 'A /logout', 'T Déconnexion', 'T BDOH', 'T Présentation']
        self.assertEqual(self.verdict(rules, 'anonyme /', old, guest), 'écarts admis')
        self.assertEqual(self.verdict(rules, 'utilisateur /', old, user), 'écarts admis')
        for name, case, lines in [('le nom d’un autre', 'utilisateur /', [l.replace('Camille Essai', 'Autre Nom') for l in user]),
                                  ('le compte connecté sur une page anonyme', 'anonyme /', user),
                                  ('un lien de plus', 'anonyme /', [*guest[:-1], 'A /ailleurs', 'T Présentation']),
                                  ('l’inscription perdue', 'anonyme /', [l for l in guest if l not in ('A /user/new', 'T Créer un compte')]),
                                  ('l’aide perdue', 'anonyme /', [l for l in guest if l not in ('A /help', 'T Aide')]),
                                  ("le compte sur la page d'erreur", 'anonyme /INCONNU/', guest)]:
            with self.subTest(name):
                self.assertEqual(self.verdict(rules, case, old, lines), 'différents')

    def test_moved_lines_count_only_with_a_named_list(self):
        # Une ligne déplacée, en plus d'un écart admis : seule une liste nommée (order) l'admet
        old, new = ['T ancien', 'T a', 'T b'], ['T nouveau', 'T b', 'T a']
        self.assertEqual(self.verdict([self.RULE], 'page a', old, new), 'différents')
        self.assertEqual(self.verdict([self.RULE, self.rule(order=True)], 'page a', old, new), 'écarts admis')
        self.assertEqual(self.verdict([self.RULE, self.rule(order=True)], 'page a', old, ['T nouveau', 'T b', 'T c']), 'différents')


class Review(unittest.TestCase):
    """La réécriture de la relecture (expected.reviewed) : l'ancien texte devient le nouveau, en mots entiers, et
    rien d'autre ne change."""

    reviewed = staticmethod(compare.expected.reviewed)

    def test_a_segment_anywhere_in_a_line(self):
        self.assertEqual(self.reviewed(['T Historiques récents des baremes']), ['T Historiques récents des barèmes'])
        self.assertEqual(self.reviewed(['T Critères Géologiques :']), ['T Critères géologiques :'])

    def test_whole_words_only(self):
        self.assertEqual(self.reviewed(['T Critères Géologiquesx']), ['T Critères Géologiquesx'])

    def test_a_text_cut_by_its_line_breaks(self):
        # Un courriel montre ligne à ligne un texte de catalogue qui en a plusieurs
        self.assertEqual(self.reviewed(['Vous pouvez lui attribuer un rôle sur votre observatoire deppuis la page suivante :']),
                         ['Vous pouvez lui attribuer un rôle sur votre observatoire depuis la page suivante :'])

    def test_a_line_break_written_in_json_separates_words(self):
        self.assertEqual(self.reviewed(['{"name": "Type de paramètre\\nType de Paramètre"}']),
                         ['{"name": "Type de paramètre\\nType de paramètre"}'])

    def test_a_text_written_in_json_with_coded_characters(self):
        old = 'D div data-notices={"success":["Les couleurs des qualit\\u00e9es du jeu \\u00ab\\u00a0V\\u00a0\\u00bb ont \\u00e9t\\u00e9 enregistr\\u00e9es."]}'
        self.assertEqual(self.reviewed([old]), [old.replace('qualit\\u00e9es', 'qualit\\u00e9s')])

    def test_a_shared_segment_stays_but_the_history_menu_changes(self):
        # « Milieu » est aussi l'en-tête d'une colonne de l'historique : seul le menu, après son ancre, passe au pluriel
        self.assertEqual(self.reviewed(['T Milieu', 'A #adminMilieu', 'D a data-toggle=tab', 'T Milieu']),
                         ['T Milieu', 'A #adminMilieu', 'D a data-toggle=tab', 'T Milieux'])

    def test_the_lines_of_the_javascript_translations_stay(self):
        line = 't.add("historique.theiaCategories", "Correspondance des TheiaCategories", "messages", "fr");'
        self.assertEqual(self.reviewed([line]), [line])

    def test_a_formatted_description(self):
        rule, = compare.expected.description_rules([(['T a', 'T b'], ['T a b']), (['T c'], ['T c'])])
        self.assertEqual(rule.rewrite(['T x', 'T a', 'T b', 'T y', 'T a']), ['T x', 'T a b', 'T y', 'T a'])


class ReportFacts(unittest.TestCase):
    """Le rapport de l'ancien (Report.txt) et le README du nouveau, lus sous une même forme (compare.report_facts) :
    des textes écrits comme les écrivent les deux codes, rééchantillonnage mensuel, chronique calculée, une seule valeur,
    une erreur, en français et en anglais."""
    NB = '\u00a0'
    OLD = [
        'Export du <date> au format «\u00a0BDOH\u00a0»', '', "Période d'extraction : du 01/01/2024 00:00:00 UTC au 01/01/2025 00:00:00 UTC",
        '', 'Fuseau horaire : UTC+01:00 ', '', '', '', "DOI associés à l'observatoire «\u00a0Draix\u00a0» :",
        '', ' - dx.doi.org/10.17180/obs.draix [ Données de Draix ]', '', '', '',
        'Chronique calculée «\u00a0V3019111 / DEB\u00a0» :', '', '',
        '    8784 mesures présentes, du 01/01/2024 01:00:00 UTC+01:00 au 01/01/2025 00:00:00 UTC+01:00', '', '',
        '    Fichier : V3019111_DEB.txt', '', '', '    Généalogie', '        Mesures à la minute', '',
        '        par une sonde.', '', '', '    Export réalisé à pas de temps fixe', '',
        "        Type d'échantillonnage : moyenne", '', '        Pas de temps : 1 month', '', '        12 mesures exportées', '', '',
        '    Chronique mère unique : «\u00a0V3019111 / HT\u00a0»', '',
        '        Barème «\u00a0B1\u00a0», crée le 06/03/2014 00:00:00 UTC, appliqué à partir du 15/11/2000 00:00:00 UTC',
        '', '', '', 'Chronique «\u00a0LAVAL / PRCP\u00a0» :', '', '', '    Une mesure présente', '', '',
        '    Fichier : LAVAL_PRCP.txt', '', '', '    Export réalisé à pas de temps fixe', '',
        "        Type d'échantillonnage : moyenne", '', '        Pas de temps : 1 month', '', '        Une mesure exportée',
        '', '', '', 'Chronique «\u00a0X / Y\u00a0» :', '', '', "    Une erreur s'est produite pendant l'export :", '', '    Oups',
    ]
    NEW = [
        '# INFORMATIONS GÉNÉRALES ____', 'Observatoire : Draix', "DOI de l'observatoire :",
        '  - https://doi.org/10.17180/obs.draix (Données de Draix)', '',
        # la citation de l'observatoire, repliée : l'adresse de son DOI, en tête d'une ligne, ne compte pas une seconde fois
        'Comment citer :', '  Observatoire Draix. BDOH, INRAE.', '  https://doi.org/10.17180/obs.draix', '',
        "# PARAMÈTRES DE L'EXPORT ____", 'Format : BDOH',
        'Période demandée : du 2024-01-01 00:00:00 UTC au 2025-01-01 00:00:00 UTC', 'Fuseau horaire des dates : UTC+01:00',
        'Valeurs : rééchantillonnées à pas de temps fixe', 'Rééchantillonnage : moyenne', 'Pas de temps : 1 mois',
        'Chroniques : 3', '', '# INFORMATIONS MÉTHODOLOGIQUES ____', '', '## V3019111 / DEB ____', 'Nom : Débit',
        'Page : http://x/YZERON/V3019111/DEB', 'Dernière mise à jour : 2024-05-03', 'Mesures présentes : 8784, du 2024-01-01 01:00:00 au 2025-01-01 00:00:00',
        'Valeurs exportées : 12, dont 0 lacunes', 'Fichier : V3019111_DEB.txt', 'Généalogie :', '  Mesures à la minute',
        '  par une sonde.', 'Calcul :', '  Chronique mère unique : «\u00a0V3019111 / HT\u00a0»',
        '    Barème «\u00a0B1\u00a0», crée le 06/03/2014 00:00:00 UTC, appliqué à partir du',
        '    15/11/2000 00:00:00 UTC', '', '## LAVAL / PRCP ____', 'Nom : Pluie', 'Page : http://x/DRAIX/LAVAL/PRCP',
        'Mesures présentes : 1, le 2024-03-01 00:00:00', 'Valeurs exportées : 1, dont 0 lacunes', 'Fichier : LAVAL_PRCP.txt',
        '', '## X / Y ____', 'Nom : Z', 'Page : http://x/DRAIX/X/Y', 'Erreur :', '  Oups', '', '# APERÇU DES FICHIERS ____',
        '  - README_fr.txt : ce fichier ; README_en.txt : le même, en anglais.',
    ]

    def test_the_old_report_and_the_readme_say_the_same(self):
        old, new = compare.report_facts(self.OLD), compare.report_facts(self.NEW)
        self.assertEqual(old, new)
        self.assertEqual(old[:5], ['format BDOH', 'période 2024-01-01 00:00:00 2025-01-01 00:00:00', 'fuseau +01:00',
                                   'rééchantillonnage moyenne, 1 month', 'doi 10.17180/obs.draix'])
        self.assertIn('présentes 8784 du 2024-01-01 01:00:00 au 2025-01-01 00:00:00', old)
        self.assertIn('généalogie Mesures à la minute par une sonde.', old)
        self.assertTrue(any(f.startswith('calcul Chronique mère unique') and f.endswith('15/11/2000 00:00:00 UTC') for f in old))
        self.assertIn('exportées 12', old)
        self.assertIn('erreur', old)

    def test_a_difference_shows(self):
        old = compare.report_facts(self.OLD)
        for fault, new in [
            ('un nombre de mesures', [l.replace('8784,', '8783,') for l in self.NEW]),
            ('un nombre exporté', [l.replace('Valeurs exportées : 12', 'Valeurs exportées : 13') for l in self.NEW]),
            ('le pas', [l.replace('1 mois', '1 jour') for l in self.NEW]),
            ('la généalogie', [l.replace('par une sonde.', 'par deux sondes.') for l in self.NEW]),
            ('le barème', [l.replace('15/11/2000', '16/11/2000') for l in self.NEW]),
            ('un fichier', [l.replace('LAVAL_PRCP.txt', 'LAVAL_PRCP.csv') for l in self.NEW]),
            ("l'erreur perdue", [l for l in self.NEW if l not in ('Erreur :', '  Oups')]),
            ('le DOI', [l.replace('obs.draix (', 'obs.drai (') for l in self.NEW]),
        ]:
            with self.subTest(fault):
                self.assertNotEqual(compare.report_facts(new), old)

    def test_the_old_report_escaped_its_texts(self):
        # Les macros de l'ancien report.text.twig échappaient en HTML : l'apostrophe y devenait &#039;
        old = [l.replace('Mesures à la minute', "Mesures d&#039;une sonde") for l in self.OLD]
        new = [l.replace('Mesures à la minute', "Mesures d'une sonde") for l in self.NEW]
        self.assertEqual(compare.report_facts(old, old=True), compare.report_facts(new))
        # Un README qui échapperait se voit : on ne le décode jamais
        escaped_new = [l.replace("d'une", 'd&#039;une') for l in new]
        self.assertNotEqual(compare.report_facts(escaped_new), compare.report_facts(old, old=True))
        # Le marqueur de la console dit lequel des deux on lit
        console = lambda name, lines: [f'# Printing {name} from /tmp/x', '', *lines]
        self.assertEqual(compare.with_report_facts(console('Report.txt', old))[1:],
                         compare.with_report_facts(console('README_fr.txt', new))[1:])
        # Le README anglais, le même en anglais, ne compte pas dans la comparaison à l'ancien
        self.assertEqual(compare.with_report_facts(console('Report.txt', old))[1:],
                         compare.with_report_facts([*console('README_fr.txt', new), *console('README_en.txt', ['Last update: x'])])[1:-1])

    def test_nothing_exported(self):
        old = ['Chronique « A / B » :', '    Aucune mesure présente', '    Export réalisé à pas de temps fixe',
               "        Type d'échantillonnage : cumul", '        Pas de temps : 1 hour', '        Aucune mesure exportée']
        new = ['Rééchantillonnage : cumul', 'Pas de temps : 1 heure', '## A / B ____', 'Nom : C', 'Mesures présentes : 0',
               'Valeurs exportées : 0']
        self.assertEqual(compare.report_facts(old), compare.report_facts(new))
        self.assertIn('exportées 0', compare.report_facts(new))
        self.assertNotEqual(compare.report_facts(old), compare.report_facts(new[:-1]))
        # Sans mesure présente, l'ancien comptait les valeurs d'un fichier qu'il n'écrivait pas : ramené à 0 chez lui
        counted = [l.replace('Aucune mesure exportée', '8929 mesures exportées') for l in old]
        self.assertEqual(compare.report_facts(counted, old=True), compare.report_facts(new))
        self.assertNotEqual(compare.report_facts(counted), compare.report_facts(new))
        # Un README qui ferait la même erreur se voit
        wrong = [*new[:-1], 'Valeurs exportées : 8929, dont 8929 lacunes']
        self.assertNotEqual(compare.report_facts(counted, old=True), compare.report_facts(wrong))

    def test_english_and_steps(self):
        old = ['Download from <date> UTC in the format “\u00a0BDOH\u00a0”', 'Timezone: UTC-05:00 ',
               'Time series “\u00a0A / B\u00a0”:', '    3 data points found, from 01-01-2024 00:00:00 UTC-05:00 to 03-01-2024 00:00:00 UTC-05:00',
               '    File: A_B.txt', '    Sampling type: linear interpolation', '    Time step:', ' 60 minutes', '    3 data points extracted']
        new = ['Format: BDOH', 'Time zone of the dates: UTC-05:00', 'Resampling: linear interpolation', 'Time step: 60 minutes',
               '## A / B ____', 'Stored values: 3, from 2024-01-01 00:00:00 to 2024-01-03 00:00:00',
               'Exported values: 3, of which 0 gaps', 'File: A_B.txt']
        self.assertEqual(compare.report_facts(old), compare.report_facts(new))
        self.assertIn('rééchantillonnage linear interpolation, 60 minute', compare.report_facts(new))
        for written, wanted in [('1 mois', '1 month'), ('1 month', '1 month'), ('6 heures', '6 hour'), ('1 an', '1 year'),
                                ('1 événement', '1 event'), ('1 event', '1 event'), ('15 minutes', '15 minute')]:
            with self.subTest(written):
                self.assertEqual(compare.report_facts([f'Pas de temps : {written}', 'Rééchantillonnage : cumul'])[-1],
                                 f'rééchantillonnage cumul, {wanted}')


class Stylesheets(unittest.TestCase):
    """css_lines : less.php 1.7 et 5.5 écrivent autrement la même règle ; une autre valeur reste un écart."""

    def test_same_rule_written_otherwise(self):
        old = '.box legend {padding-left: 0.5em;color: #444;border: solid #fff 1px}\n.a > b{color:#46a9ab;}'
        new = '.box legend{padding-left:.5em;color:#444444;border:solid white 1px}.a>b{color:#46A9AB}'
        self.assertEqual(compare.css_lines(old), compare.css_lines(new))

    def test_other_value_seen(self):
        for name, old, new in [
            ('couleur', '.a{color:#46a9ab}', '.a{color:#46a9ac}'),
            ('nombre', '.a{padding:0.5em}', '.a{padding:0.6em}'),
            ('blanc et noir', '.a{color:white}', '.a{color:black}'),
            ('sélecteur', '.a>b{color:red}', '.a b{color:red}'),
        ]:
            with self.subTest(name):
                self.assertNotEqual(compare.css_lines(old), compare.css_lines(new))


class Fingerprints(unittest.TestCase):
    """L'empreinte de dev/reference/fingerprint.sql : le fichier est bien lu, et sûr pour les NULL."""

    def test_every_table_of_measures_is_read(self):
        self.assertEqual(sorted(compare.FINGERPRINTS), ['mesure', 'plage', 'pointcontrole', 'tauxremplissage'])
        for table in compare.FINGERPRINTS:
            self.assertIn(table, compare.STATE_QUERIES)

    def test_null_keeps_its_place(self):
        # concat_ws saute les NULL : un minimum et un maximum échangés s'y confondent
        for sql in compare.FINGERPRINTS.values():
            self.assertNotIn('concat_ws', sql)
            self.assertIn('format(', sql)
            self.assertIn('float8send', sql)


class WrittenZeros(unittest.TestCase):
    """written_zeros : les zéros écrits « 0 » que le nouveau garde, sauf sous la qualité Absente (« 0 »)."""

    def test_qjo(self):
        content = 'DEC;.  6 13\n950;X;essai;\nQJO;X;20250901;0; ;0;\nQJO;X;20250902;0; ;5;\nQJO;X;20250903;0.000; ;5;\nQJO;X;20250904; ; ; ;\nFIN;\n'
        self.assertEqual(compare.written_zeros({'format': 'Qjo', 'content': content.encode()}), 1)

    def test_qtvar(self):
        content = 'DEC;. 6 13\n950;X;essai;\n920;1;X;20251001;00:00;0;0;2;\n920;1;X;20251001;12:30;0;8;2;\n920;1;X;20251002;00:00;1.5;8;2;\nFIN;\n'
        self.assertEqual(compare.written_zeros({'format': 'Qtvar', 'content': content.encode()}), 1)


if __name__ == '__main__':
    unittest.main()
