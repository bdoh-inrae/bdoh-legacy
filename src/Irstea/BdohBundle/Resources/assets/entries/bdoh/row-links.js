// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later
// Les lignes d'une liste mènent à leur fiche : une ligne de tableau, ou une boîte de chronique (page d'une station), qui
// a un seul lien « Voir la fiche » visible (la loupe, macros.html.twig) suit ce lien quand on clique n'importe où sur
// elle. La loupe reste le lien qu'on atteint au clavier, et les autres liens et boutons de la ligne gardent leur rôle ;
// un texte qu'on sélectionne ne mène nulle part. Les lignes se reconnaissent au survol : un tableau que DataTables
// redessine (pages, filtres) n'a rien à refaire. Le style : appearance.less, [data-row-link].
// Comme un lien, une ligne s'ouvre dans un nouvel onglet par Ctrl+clic (Cmd+clic sur un Mac) et par le clic molette, et
// le clic droit ouvre sur elle le menu d'un lien (relevé par l'OSR pendant les essais ; Lou, 2026-12-07).
const $ = require('jquery');

const ROWS = 'tbody > tr, div.even, div.odd';
const INTERACTIVE = 'a, button, input, select, textarea, label, summary, [role="button"], [contenteditable]';

function viewLink(row) {
    const links = $(row).find('a.iconText').filter((i, a) => $(a).find('.fam-magnifier').length > 0
        && (a.offsetParent !== null || a.classList.contains('row-link-view')));
    return links.length === 1 ? links[0] : null;
}

// Une ligne reconnue le reste, et sa loupe, qu'elle remplace, se cache (appearance.less, .row-link-view). Une ligne non
// reconnue se réexamine : avant que DataTables ne les retire, les colonnes masquées d'un tableau portent une seconde loupe.
function mark(row) {
    if (row.dataset.rowLink !== 'yes') {
        const link = viewLink(row);
        if (!link) {
            return false;
        }
        row.dataset.rowLink = 'yes';
        link.classList.add('row-link-view');
    }
    return true;
}

// Dès le chargement, puis à chaque dessin d'un tableau (DataTables crée les en-têtes de station en dessinant) ; au
// survol, pour ce qui serait apparu entre-temps. Les lignes intérieures d'abord : une ligne qui contient une ligne
// reconnue ne l'est pas elle-même. Toutes les lignes se lisent avant qu'aucune ne s'écrive : lire offsetParent après
// une écriture fait recalculer toute la page au navigateur, à chaque ligne (13,5 s au lieu de 3 pour les 1 223
// chroniques de l'OSR, 2026-12-03).
const markAll = (root) => {
    const holders = new Set();  // les lignes qui contiennent une ligne reconnue, dans ce passage
    const found = [];
    $(root).find(ROWS).get().reverse().forEach((row) => {
        if (holders.has(row) || $(row).find('[data-row-link="yes"]').length) {
            return;
        }
        const link = row.dataset.rowLink === 'yes' ? null : viewLink(row);
        if (row.dataset.rowLink === 'yes' || link) {
            if (link) {
                found.push([row, link]);
            }
            for (let parent = row.parentElement; parent; parent = parent.parentElement) {
                holders.add(parent);
            }
        }
    });
    found.forEach(([row, link]) => {
        row.dataset.rowLink = 'yes';
        link.classList.add('row-link-view');
    });
};
$(() => markAll(document));
$(document).on('draw.dt', (event) => markAll(event.target));

$(document).on('mouseover', ROWS, function (event) {
    if (mark(this)) {
        event.stopPropagation();  // une seule ligne à la fois, la plus proche
    }
});

// Le texte sélectionné. Les pages d'une chronique et le visualiseur retirent window.getSelection (contournement hérité
// d'un bogue de jqPlot, entries/chronique/index.js) : sans elle, rien n'est sélectionné, et un clic n'y lève plus
// d'erreur (2026-11-12).
const selectedText = () => (typeof window.getSelection === 'function' ? String(window.getSelection()) : '');

// La loupe d'une ligne où l'on clique, hors de ses liens et boutons : celle de la ligne la plus proche.
function rowLink(row, event) {
    if ($(event.target).closest(INTERACTIVE).length) {
        return null;
    }
    const link = viewLink(row);
    if (link) {
        event.stopPropagation();
    }
    return link;
}

// Un nouvel onglet. Sans troisième argument : « noopener » en ferait une fenêtre à part dans Chrome et Firefox, ce qui
// était le cas jusqu'ici. La fiche est de ce site : qu'elle puisse joindre cette page ne livre rien.
const openTab = (href) => window.open(href, '_blank');

$(document).on('click', ROWS, function (event) {
    const link = selectedText() ? null : rowLink(this, event);
    if (!link) {
        return;
    }
    if (event.ctrlKey || event.metaKey || event.shiftKey) {
        openTab(link.href);
    } else {
        window.location.assign(link.href);
    }
});

// Le clic molette. Son appui ne lance pas le défilement automatique de Windows sur une ligne qui mène à sa fiche.
$(document).on('mousedown', ROWS, function (event) {
    if (event.button === 1 && rowLink(this, event)) {
        event.preventDefault();
    }
});
$(document).on('auxclick', ROWS, function (event) {
    const link = event.button === 1 ? rowLink(this, event) : null;
    if (link) {
        event.preventDefault();
        openTab(link.href);
    }
});

// Le clic droit (et Ctrl+clic sur un Mac). Le menu du navigateur ne vaut pour un lien que sur un vrai lien : à l'appui du
// bouton, la loupe couvre toute la ligne, invisible (appearance.less, [data-row-link-armed]), et le menu qui suit
// s'ouvre sur elle (« Ouvrir le lien dans un nouvel onglet », « Copier l'adresse du lien »). Elle ne la couvre que le
// temps de ce clic : le bouton gauche garde la sélection du texte de la ligne. Le menu suit l'appui (Linux, Mac) ou le
// relâchement (Windows) : elle se retire après le menu, ou au clic, à l'appui suivant, quand la fenêtre perd la main.
let armed = null;
const disarm = () => {
    if (armed) {
        delete armed.dataset.rowLinkArmed;
        armed = null;
    }
};
$(document).on('mousedown', ROWS, function (event) {
    if ((event.button === 2 || (event.button === 0 && event.ctrlKey)) && mark(this) && rowLink(this, event)) {
        armed = this;
        this.dataset.rowLinkArmed = 'yes';
    }
});
document.addEventListener('mousedown', disarm, true);
document.addEventListener('contextmenu', () => setTimeout(disarm, 0));
document.addEventListener('click', () => setTimeout(disarm, 0));
window.addEventListener('blur', disarm);
