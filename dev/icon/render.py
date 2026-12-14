#!/usr/bin/env python3
"""Fabrique l'icône de BDOH et l'image des aperçus de partage, dans public/.

    .python_env/bin/python dev/icon/render.py

"BD" sur "OH", en Inter 900 (public/fonts/), à l'encre du titre de l'en-tête (@inkColor, bdoh-variables.less) sur un
carré blanc (Lou, 2026-12-14 ; dev/differences.md, "L'icône du site"). Chromium (Playwright) rend chaque taille au
pixel près, ImageMagick (convert) réunit les tailles de l'icône dans favicon.ico.

- public/favicon.ico : 16, 32 et 48 pixels, coins arrondis.
- public/apple-touch-icon.png : 180 pixels, carré plein, sans coins arrondis : iOS les arrondit lui-même, et rendrait
  noirs des coins transparents.
- public/images/og-bdoh.png : 1200 x 630, l'image des aperçus d'un lien partagé (og:image).
"""

import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FONT = ROOT / 'public' / 'fonts' / 'inter-latin-wght.woff2'
INK = '#275662'
# La part du carré pour la taille des lettres, l'interligne et l'arrondi des coins (aperçu choisi par Lou, E1)
RATIO, LINE_HEIGHT, RADIUS = 0.56, 0.86, 0.18

PAGE = """<!doctype html><html><head><style>
@font-face { font-family: Inter; font-weight: 100 900; src: url('%s') format('woff2'); }
body { margin: 0; background: transparent; }
#i { display: flex; flex-direction: column; align-items: center; justify-content: center; box-sizing: border-box;
     font-family: Inter; font-weight: 900; letter-spacing: -0.02em; overflow: hidden; color: %s; background: #fff; }
#i span { display: block; }
#i small { font-weight: 600; letter-spacing: 0; }
</style></head><body><div id="i"></div></body></html>"""


def icon(page, size, radius):
    page.evaluate("""([size, ratio, lh, radius]) => {
        const i = document.getElementById('i');
        i.innerHTML = '<span>BD</span><span>OH</span>';
        Object.assign(i.style, {width: size + 'px', height: size + 'px', fontSize: (size * ratio) + 'px',
                                lineHeight: lh, borderRadius: (size * radius) + 'px'});
    }""", [size, RATIO, LINE_HEIGHT, radius])


def share_image(page):
    page.evaluate("""() => {
        const i = document.getElementById('i');
        i.innerHTML = '<span style="font-size: 260px; line-height: 1">BDOH</span>'
            + '<small style="font-size: 44px; margin-top: 28px">Base de Données des Observatoires en Hydrologie</small>';
        Object.assign(i.style, {width: '1200px', height: '630px', borderRadius: '0', lineHeight: 'normal'});
    }""")


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        tmp = Path(tmp)
        (tmp / 'page.html').write_text(PAGE % (FONT.as_uri(), INK))
        browser = playwright.chromium.launch()
        page = browser.new_page(device_scale_factor=1, viewport={'width': 1300, 'height': 700})
        page.goto((tmp / 'page.html').as_uri())
        page.evaluate("document.fonts.load('900 20px Inter')")
        page.evaluate("document.fonts.load('600 20px Inter')")
        page.wait_for_timeout(300)
        sizes = []
        for size in (16, 32, 48):
            icon(page, size, RADIUS)
            sizes.append(tmp / f'{size}.png')
            page.locator('#i').screenshot(path=str(sizes[-1]), omit_background=True)
        icon(page, 180, 0)
        page.locator('#i').screenshot(path=str(ROOT / 'public' / 'apple-touch-icon.png'))
        share_image(page)
        page.locator('#i').screenshot(path=str(ROOT / 'public' / 'images' / 'og-bdoh.png'))
        browser.close()
        subprocess.run(['convert', *map(str, sizes), str(ROOT / 'public' / 'favicon.ico')], check=True)


if __name__ == '__main__':
    main()
