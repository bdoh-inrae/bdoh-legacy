"""Des briques pour un tableau de bord dans un terminal : cadres, barres, carte de chaleur, nuage de points.

Chaque brique rend une liste de lignes sans couleur, que l'on assemble (beside, panel) ; paint colore à la fin, selon les
caractères. Elles ne connaissent rien de ce qu'elles dessinent : des nombres et des libellés.
"""
import math, re

LEVELS, SHADES = ' ▁▂▃▄▅▆▇█', '·░▒▓█'


def number(n):
    return f'{n:,}'.replace(',', ' ') if n < 10_000 else f'{n / 1000:.0f}k' if n < 1_000_000 else f'{n / 1e6:.1f}M'


def panel(title, lines, width, note='', height=0):
    """Un cadre de width colonnes. Une ligne trop longue se coupe sur un signe visible, jamais en silence."""
    inside = width - 4
    lines = [l if len(l) <= inside else l[:inside - 1] + '»' for l in lines] + [''] * (height - len(lines))
    head = f'╭─ {title} ' + '─' * (width - len(title) - len(note) - (7 if note else 5)) + (f' {note} ' if note else '') + '╮'
    return [head] + [f'│ {l:<{inside}} │' for l in lines] + ['╰' + '─' * (width - 2) + '╯']


def beside(*blocks):
    return [' '.join(row) for row in zip(*blocks)]


def bars(values, height, wide=1):
    """Des barres verticales collées, au huitième de ligne. Un zéro reste un trait au sol : la courbe ne se coupe jamais."""
    top = max(values, default=0)
    full = [max(2, round(v / top * height * 8)) if v else 1 for v in values]
    return top, [''.join(LEVELS[min(8, max(0, f - base * 8))] * wide for f in full) for base in range(height - 1, -1, -1)]


def spark(values, wide=1):
    """Des barres sur une seule ligne."""
    return bars(values, 1, wide)[1][0]


def gauge(value, top, width):
    """Une barre horizontale, au huitième de case."""
    eighths = round(value / (top or 1) * width * 8)
    return '█' * (eighths // 8) + ' ▏▎▍▌▋▊▉'[eighths % 8].strip()


def heatmap(rows, names, step=2):
    """Une ligne de nuances par nom, sur une échelle commune."""
    top = max((v for row in rows for v in row), default=0) or 1
    return [f'{n} ' + ''.join(SHADES[0 if not v else max(1, math.ceil(v / top * 4))] * step for v in row) for n, row in zip(names, rows)]


def scatter(points, width, height, xticks, yticks):
    """Un nuage à deux échelles logarithmiques. points : (x, y, signe) ; · un point, + plusieurs, ou le signe donné."""
    def place(v, ticks, size):
        low, high = math.log1p(min(ticks)), math.log1p(max(ticks))
        return min(size - 1, max(0, round((math.log1p(v) - low) / (high - low) * (size - 1))))
    grid = [[' '] * width for _ in range(height)]
    for x, y, sign in sorted(points, key=lambda p: p[2]):
        row, col = height - 1 - place(y, yticks, height), place(x, xticks, width)
        seen = grid[row][col]
        grid[row][col] = sign or ('·' if seen == ' ' else '+')
    labels = {height - 1 - place(t, yticks, height): str(t) for t in yticks}
    axis, names = ['─'] * width, [' '] * (width + 4)
    for t in xticks:
        at = place(t, xticks, width)
        axis[at] = '┴'
        at = min(at, width - len(str(t)))
        names[at:at + len(str(t))] = str(t)
    return [f'{labels.get(r, ""):>4} ┤{"".join(row)}' for r, row in enumerate(grid)] + ['     └' + ''.join(axis), ' ' * 6 + ''.join(names).rstrip()]


PAINT = re.compile(r'(?P<alert>▲ [a-zé][^│╮\n]*?(?=  | *[│╮\n])|▲)|(?P<frame>[╭╮╰╯│─┤└┴┬╵]+)|(?P<data>[▁▂▃▄▅▆▇█▏▎▍▌▋▊▉░▒▓]+)|(?P<mark>×)')
COLORS = {'alert': '1;31', 'frame': '90', 'data': '36', 'mark': '1;33'}


def paint(text):
    """Les cadres en gris, les données en cyan, les points marqués en jaune, une alerte (▲) en rouge."""
    return PAINT.sub(lambda m: f'\x1b[{COLORS[m.lastgroup]}m{m[0]}\x1b[0m', text)
