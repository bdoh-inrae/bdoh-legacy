// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later
// La page d'attente d'un export (Export/status.html.twig) se met à jour d'elle-même : tant que l'export attend ou se
// fait, elle se redemande toutes les 10 secondes et n'en remplace que l'encadré de l'export, sans toucher au reste,
// comme le formulaire d'inscription en cours de saisie. Sans JavaScript, <noscript> la recharge entière
// (dev/plans/2026-12-03_account-invitation.md). « Créer un compte » y ouvre le formulaire d'inscription sur place, au
// lieu de mener à la page d'inscription, ce que fait son lien sans JavaScript.
(function () {
    'use strict';

    const DELAY = 10000;

    function card() {
        return document.getElementById('export-card');
    }

    function pending(element) {
        return element !== null && ['waiting', 'running'].includes(element.dataset.state);
    }

    function poll() {
        if (!pending(card())) {
            return;
        }
        window.setTimeout(() => {
            window.fetch(window.location.href, {credentials: 'same-origin'})
                .then((response) => (response.ok ? response.text() : Promise.reject(response.status)))
                .then((html) => {
                    // Le même élément garde son contenu neuf : un lecteur d'écran annonce le changement (aria-live)
                    const next = new DOMParser().parseFromString(html, 'text/html').getElementById('export-card');
                    if (next !== null) {
                        card().dataset.state = next.dataset.state;
                        card().innerHTML = next.innerHTML;
                    }
                })
                .catch(() => {})
                .finally(poll);
        }, DELAY);
    }

    poll();

    document.querySelectorAll('[data-signup-open]').forEach((button) => {
        button.addEventListener('click', (event) => {
            const side = button.closest('.export-side');
            const title = side.querySelector('[data-open-title]');
            event.preventDefault();
            side.querySelectorAll('[data-signup-closed]').forEach((element) => { element.hidden = true; });
            side.querySelectorAll('[data-signup-form]').forEach((element) => { element.hidden = false; });
            title.textContent = title.dataset.openTitle;
            side.querySelector('input:not([type="hidden"])').focus();
        });
    });
})();
