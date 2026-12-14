// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later
// La page qui attend le code d'une demande de connexion (Security/_waiting.html.twig) continue d'elle-même quand le
// lien du courriel, ouvert dans un autre onglet de ce navigateur, a connecté la session (dev/plans/2026-12-14_export-
// path.md) : elle le demande au serveur toutes les 2,5 secondes, et aussitôt qu'on revient sur l'onglet. La demande
// échue, la page se recharge et le dit. Sans JavaScript, le code reste.
(function () {
    'use strict';

    const DELAY = 2500;
    const box = document.querySelector('[data-login-wait]');
    if (box === null) {
        return;
    }
    let busy = false;
    let done = false;

    function check() {
        if (busy || done) {
            return;
        }
        busy = true;
        window.fetch(box.dataset.loginWait, {credentials: 'same-origin', cache: 'no-store'})
            .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
            .then((state) => {
                if (state.connected) {
                    done = true;
                    // La page de téléchargement attend sur elle-même : elle se recharge, connectée
                    const target = new URL(box.dataset.target, window.location.href);
                    if (target.href.split('#')[0] === window.location.href.split('#')[0]) {
                        window.location.reload();
                    } else {
                        window.location.assign(target.href);
                    }
                } else if (!state.pending) {
                    done = true;
                    window.location.reload();
                }
            })
            .catch(() => {})
            .finally(() => { busy = false; });
    }

    window.setInterval(check, DELAY);
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
            check();
        }
    });
})();
