// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later
// La carte des stations (templates/Core/stations-map.html.twig), sur le plan de l'IGN, par Leaflet (vendor/leaflet/,
// chargé avant). Script simple, sans compilation. Les textes des stations s'écrivent par textContent, jamais en HTML.
//
// La page peut avoir des éléments qui servent de légende : une fiche d'observatoire (data-map-observatoire, le nom de
// l'observatoire) ou un site (data-map-site, son identifiant). Les survoler ou les atteindre au clavier allume leurs
// stations et grise les autres, sans rien déplacer : seule la couleur des points change. Un clic sur un bouton (une
// pastille d'observatoire, un site) le garde allumé et cadre la carte sur ses stations ; un second clic l'éteint et
// ramène la vue de départ (Lou, 2026-11-16).
//
// Le fond : le plan de l'IGN, adouci (homes.css, .stations-map-plan), et par-dessus le réseau hydrographique de l'IGN,
// à partir du zoom 9, l'échelle d'un observatoire : plus large, il couvrirait la carte. Zoomer : les boutons, le double clic, le pincement d'un écran tactile ou d'un pavé tactile, ou
// Ctrl (⌘) et la molette ; la molette seule fait défiler la page, et la carte dit alors comment zoomer.
(function () {
    'use strict';

    const PLAN_IGN = 'https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0'
        + '&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&TILEMATRIXSET=PM&FORMAT=image/png'
        + '&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}';
    const HYDROGRAPHY = PLAN_IGN.replace('GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2', 'HYDROGRAPHY.HYDROGRAPHY');

    // La bulle d'un point : toutes ses stations, l'une sous l'autre. Deux stations aux mêmes coordonnées ont chacune
    // leur cercle, mais l'un couvre l'autre : sans cela, seule celle du dessus s'atteignait (retours d'OTHU et
    // d'Oracle, décembre 2026 ; Lou, 11 décembre : le plus simple)
    function popup(group, seeStation, withObservatory) {
        const content = document.createElement('div');
        group.forEach((station) => {
            const entry = document.createElement('div');
            entry.className = 'stations-map-entry';
            const title = document.createElement('strong');
            title.textContent = `${station.nom} (${station.code})`;
            entry.appendChild(title);
            if (withObservatory) {
                entry.appendChild(document.createElement('br'));
                entry.appendChild(document.createTextNode(station.observatoire));
            }
            entry.appendChild(document.createElement('br'));
            const link = document.createElement('a');
            link.href = station.url;
            link.textContent = seeStation;
            entry.appendChild(link);
            content.appendChild(entry);
        });
        return content;
    }

    // Le nom des stations d'un point, au survol (Lou, 2026-12-15), et leur observatoire sur le portail
    function names(group, withObservatory) {
        const content = document.createElement('div');
        group.forEach((station, i) => {
            if (i) {
                content.appendChild(document.createElement('br'));
            }
            content.appendChild(document.createTextNode(
                withObservatory ? `${station.nom} (${station.observatoire})` : station.nom));
        });
        return content;
    }

    // La France métropolitaine, à peu près : la vue de l'accueil du portail (data-fit-france)
    const FRANCE = L.latLngBounds([41, -5.5], [51.5, 10]);
    // Les points prennent la couleur du thème, celle du titre de la page
    const title = document.querySelector('h1');
    const ACCENT = (title && getComputedStyle(title).color) || '#0050a0';
    const BASE = {radius: 6, weight: 1, color: '#ffffff', fillColor: ACCENT, fillOpacity: 0.9};
    const LIT = {radius: 8, weight: 1.5, color: '#ffffff', fillColor: ACCENT, fillOpacity: 1};
    const DIMMED = {radius: 5, weight: 1, color: '#ffffff', fillColor: '#9aa3ad', fillOpacity: 0.35};

    // Ctrl (⌘) et la molette, ou le pincement d'un pavé tactile, que le navigateur envoie comme une molette avec Ctrl :
    // zoomer autour du curseur, d'un niveau entier, une fois le geste assez ample. La molette seule laisse défiler la page, et montre comment zoomer.
    function wheelZoom(map, element) {
        const hint = document.createElement('div');
        hint.className = 'stations-map-hint';
        hint.textContent = element.dataset.zoomHint || '';
        element.appendChild(hint);
        let pending = 0;
        let timer = null;
        element.addEventListener('wheel', (ev) => {
            if (!(ev.ctrlKey || ev.metaKey)) {
                hint.classList.add('shown');
                clearTimeout(timer);
                timer = setTimeout(() => hint.classList.remove('shown'), 1200);
                return;
            }
            ev.preventDefault();
            hint.classList.remove('shown');
            pending -= ev.deltaMode === 0 ? ev.deltaY / 100 : ev.deltaY;
            if (Math.abs(pending) >= 0.6) {
                const zoom = Math.min(Math.max(map.getZoom() + Math.sign(pending), map.getMinZoom()), map.getMaxZoom());
                map.setZoomAround(map.mouseEventToContainerPoint(ev), zoom);
                pending = 0;
            }
        }, {passive: false});
    }

    // Ce qu'un élément de légende allume
    function selects(item) {
        if ('mapObservatoire' in item.dataset) {
            return (station) => station.observatoire === item.dataset.mapObservatoire;
        }
        const site = Number(item.dataset.mapSite);
        return (station) => station.sites.includes(site);
    }

    document.querySelectorAll('.stations-map').forEach((element) => {
        const stations = JSON.parse(element.dataset.stations);
        const observatories = new Set(stations.map((station) => station.observatoire));
        // Des niveaux de zoom entiers : entre deux, les tuiles agrandies deviennent floues
        const map = L.map(element, {scrollWheelZoom: false});
        L.tileLayer(PLAN_IGN, {
            maxZoom: 18,
            className: 'stations-map-plan',
            attribution: '&copy; <a href="https://www.ign.fr/">IGN</a>, Plan IGN, hydrographie',
        }).addTo(map);
        L.tileLayer(HYDROGRAPHY, {minZoom: 9, maxZoom: 18, opacity: 0.85}).addTo(map);
        wheelZoom(map, element);
        // Pendant un zoom, Leaflet agrandit les points avec la carte et ne les redessine à leur taille qu'à la fin :
        // ils grossissent à l'écran. On les cache le temps du zoom, et ils reviennent en fondu (Lou, 2026-11-16).
        map.on('zoomstart', () => element.classList.add('stations-map-zooming'));
        map.on('zoomend', () => element.classList.remove('stations-map-zooming'));
        // Les stations de chaque point, dans l'ordre de la liste
        const atPoint = new Map();
        stations.forEach((station) => {
            const key = `${station.lat} ${station.lon}`;
            atPoint.set(key, [...(atPoint.get(key) || []), station]);
        });
        const markers = stations.map((station) => {
            const group = atPoint.get(`${station.lat} ${station.lon}`);
            const marker = L.circleMarker([parseFloat(station.lat), parseFloat(station.lon)], BASE)
                .bindPopup(popup(group, element.dataset.seeStation, observatories.size > 1));
            marker.station = station;
            // L'infobulle du survol s'ouvre à la main : liée au point (bindTooltip), Leaflet l'ouvrirait aussi au clic,
            // par-dessus la bulle. Ici, la bulle la ferme, et elle ne s'ouvre pas tant que la bulle est ouverte. Sur un
            // écran tactile, le toucher la montre un instant, puis la bulle la remplace.
            let tip = null;
            marker.on('mouseover', () => {
                if (!marker.isPopupOpen()) {
                    tip = tip || L.tooltip({direction: 'top', offset: [0, -6]})
                        .setContent(names(group, observatories.size > 1));
                    map.openTooltip(tip, marker.getLatLng());
                }
            });
            marker.on('mouseout popupopen', () => tip && map.closeTooltip(tip));
            return marker;
        });
        L.featureGroup(markers).addTo(map);
        // Cadrer la carte sur des stations. Sur le portail (data-fit-france), sur celles de France métropolitaine
        // s'il y en a : une station placée ailleurs, souvent par erreur de saisie, élargirait la vue au monde.
        const fitFrance = 'fitFrance' in element.dataset;
        const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const frame = (chosen, animate) => {
            const inFrance = fitFrance ? chosen.filter((marker) => FRANCE.contains(marker.getLatLng())) : [];
            const framed = inFrance.length ? inFrance : chosen;
            const options = {padding: [20, 20], maxZoom: 13};
            if (!framed.length) {
                map.setView([46.6, 2.5], 5);  // la France métropolitaine
            } else if (animate && !still) {
                map.flyToBounds(L.featureGroup(framed).getBounds(), {...options, duration: 0.6});
            } else {
                map.fitBounds(L.featureGroup(framed).getBounds(), options);
            }
        };
        frame(fitFrance ? markers.filter((marker) => FRANCE.contains(marker.getLatLng())) : markers, false);

        // La légende : survol et clavier allument, un clic sur un bouton garde allumé et cadre la carte
        const items = Array.from(document.querySelectorAll('[data-map-observatoire], [data-map-site]'));
        let pinned = null;
        const light = (item) => {
            items.forEach((other) => other.classList.toggle('map-lit', other === item));
            if (!item) {
                markers.forEach((marker) => marker.setStyle(BASE));
                return;
            }
            const test = selects(item);
            markers.forEach((marker) => {
                const on = test(marker.station);
                marker.setStyle(on ? LIT : DIMMED);
                if (on) {
                    marker.bringToFront();
                }
            });
        };
        items.forEach((item) => {
            // Une pastille d'observatoire a, à côté de son bouton, le chevron vers sa page : le survol vaut pour les deux
            const zone = item.closest('.stations-map-pill') || item;
            zone.addEventListener('mouseenter', () => light(item));
            zone.addEventListener('focusin', () => light(item));
            zone.addEventListener('mouseleave', () => light(pinned));
            zone.addEventListener('focusout', () => light(pinned));
            if (item.tagName === 'BUTTON') {
                item.addEventListener('click', () => {
                    pinned = pinned === item ? null : item;
                    items.filter((other) => other.tagName === 'BUTTON')
                        .forEach((other) => other.setAttribute('aria-pressed', String(other === pinned)));
                    light(pinned);
                    frame(pinned ? markers.filter((marker) => selects(pinned)(marker.station)) : markers, true);
                });
            }
        });
    });
})();
