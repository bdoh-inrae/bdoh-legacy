// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later
define([
    'jquery',
    'rx-jquery',
    './base',
    '../models/measures',
    '../models/serie'
], ($, Rx, BaseRepository, Measures, Serie) => {
    'use strict';

    const SCHEDULER = Rx.Scheduler.async;

    function arrayConcat(arrays) {
        if(arrays.length === 0) {
            return [];
        }
        const head = arrays.shift();
        return head.concat(...arrays);
    }

    function MeasureRepository(queue, url, start, end) {
        BaseRepository.call(this, queue, url, start, end);
        this._cache = {};
    }

    MeasureRepository.prototype = Object.create(BaseRepository.prototype);

    // Un dépôt vaut pour une période ; une nouvelle période le libère (base.js, _setupRepositories). Ce qu'on lui demande
    // ensuite, ou la réponse qui lui arrive en retard (la file ne lance qu'une requête à la fois : services/ajax-queue.js),
    // ne sert plus à rien : une promesse qui ne se tient jamais, que personne n'attend plus. Sans cela, l'erreur
    // "this._disposables is null" figeait le graphique jusqu'au rechargement (relevé par OTHU le 3 décembre 2026,
    // dev/differences.md, "Une période demandée pendant que la précédente se charge").
    const outdated = () => new Promise(() => {});

    MeasureRepository.prototype.getMeasures = function (id, force) {
        if (!this._disposables) {
            return outdated();
        }
        if (!(id in this._cache) || force) {
            this._cache[id] = this._queryMeasures(id);
        }
        return this._cache[id];
    };

    MeasureRepository.prototype._queryMeasures = function (id) {
        const queue = this._queue;
        const url = this._url.replace('-ID-', `${id}`);
        const hydrateMeasures = this._hydrateMeasures.bind(this);

        return queue
            .request({
                url,
                data: {beginDate: this._start, endDate: this._end}
            })
            .then((response) => {
                return hydrateMeasures(response.chronicles[0]);
            });
    };

    MeasureRepository.prototype._hydrateMeasures = function (response) {
        if (!this._disposables) {
            return outdated();
        }
        const measures = new Measures(response);

        this._disposables.add(measures);

        // Ici, on utilise un observable avec scheduler pour délayer le traitement dans le temps
        // Cela évite de bloquer le navigateur en cas de gros traitement.

        return Rx.Observable
            .from(response.series, null, null, SCHEDULER)
            .reduce(
                (series, serie) => {
                    const flag = serie.seriesFlag;
                    const values = serie.values;
                    const style = serie.style;
                    const label = serie.label;
                    const showLabel = serie.showLabel;
                    if (values.length > 0) {
                        if (!(flag in series)) {
                            series[flag]={};
                            series[flag]['values'] = [values];
                        } else {
                            series[flag]['values'].push([[null, null]], values);
                        }
                        series[flag]['style'] = style;
                        series[flag]['label'] = label;
                        series[flag]['showLabel'] = showLabel;
                    }
                    return series;
                },
                {}
            )
            .map((series) => {
                for(const type in series) {
                    const values = arrayConcat(series[type]['values']);
                    measures.series.push(new Serie(type, measures, values, series[type]['style'], series[type]['label'], series[type]['showLabel']));
                }
                return measures;
            })
            .toPromise();
    };

    return MeasureRepository;
});

