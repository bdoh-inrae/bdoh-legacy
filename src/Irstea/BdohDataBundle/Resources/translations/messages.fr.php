<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

$entities = require __DIR__ . '/entitiesSingulars.fr.php';
$fields = require __DIR__ . '/fields.fr.php';

/*************************************************
 * 'CHRONIQUE' TYPES
 ************************************************/

$chroniqueTypes = [
    'chronique.type.continue'    => 'Chronique continue',
    'chronique.type.discontinue' => 'Chronique discontinue',
    'chronique.type.calculee'    => 'Chronique calculée',
    'chronique.type.convertie'   => 'Chronique convertie',
    'type.continue'              => 'continue',
    'type.discontinue'           => 'discontinue',
    'type.calculee'              => 'calculée',
    'type.convertie'             => 'convertie',
];

/*************************************************
 * FILE FORMATS
 ************************************************/

$fileFormats = [
    'export' => [
        'Bdoh'      => 'BDOH',
        'Qtvar'     => 'Hydro2 - QTVAR',
        'Csv'       => 'CSV',
        'Vigilance' => 'Vigilance',
    ],
];

/*************************************************
 * EXPORTS
 ************************************************/

$export = [
    'measure.export'  => [
        'title'        => '[0,1] Exporter la chronique | ]1,Inf] Exporter les chroniques',
        'help'         => 'Aide',
        'help-title'   => 'Aide - Export de chroniques',
        'help-content' => <<<HELP
<ul>
    <li>Le choix des dates/heures de début et fin de la ou des chronique(s) à exporter\u{a0}est exprimé en UTC.</li>
    <li>L'export par défaut est l'export à l'identique :
        <ul>
            <li>pas de modification du pas de temps par rapport à la chronique stockée (le pas de temps est potentiellement variable)</li>
            <li>on peut exporter plusieurs chroniques d'une même station</li>
            <li>la longueur d'une chronique n'est pas limitée, et le fichier se récupère par un lien.</li>
        </ul>
    </li>
    <li>Un export à pas de temps fixe (avec interpolation linéaire ou calcul de moyenne ou de cumul) est possible pour certaines chroniques :</li>
    <ul>
        <li>on ne peut exporter qu'une chronique à la fois</li>
        <li>la période ne dépend plus du pas de temps : toute la chronique peut se demander d'un coup, dans la limite de volume décrite plus bas</li>
        <li>le fichier se télécharge par un lien, valable une heure après la fin de l'export sans compte, et 7 jours avec un compte, où il arrive aussi par e-mail</li>
        <li>Les options pour l'export à pas de temps fixe sont : (i) pour l'export avec interpolation linéaire, un pas de temps compris entre 1 et 1440 minutes ; (ii) pour l'export avec calcul de moyenne ou cumul, un des pas de temps proposés dans la liste déroulante. L'export commence à une heure ronde. L'option «\u{a0}événement\u{a0}» calcule la moyenne ou le cumul sur toute la durée de l'événement (1 seule valeur résultat).</li>
    </ul>
    <li>On exporte un fichier par chronique.</li>
    <li>Le volume d'un export se compte en valeurs écrites, toutes chroniques réunies. Au-delà d'un premier seuil, un compte est demandé\u{a0}; au-delà d'un second, dix fois plus haut, la demande est refusée, et le message donne le volume demandé et la limite\u{a0}: il faut alors réduire la période, le nombre de chroniques, ou augmenter le pas de temps, quitte à exporter en plusieurs fois. Les moyennes et les cumuls, bien plus longs à calculer, ont des seuils plus bas.</li>
    <li>Pour l'export de chroniques continues à l'identique ou à pas de temps fixe avec interpolation linéaire, trois formats de fichier sont possibles : BDOH standard, Hydro2 QTVAR ou CSV.</li>
    <li>Pour l'export de moyennes, cumuls ou chroniques discontinues, deux formats sont possibles : BDOH discontinu ou CSV.</li>
    <li>Le format CSV est un CSV standard (UTF-8, virgule entre les colonnes, point décimal, dates ISO 8601), qui se lit dans R ou Python, et dans un tableur par son import de CSV (encodage UTF-8, séparateur virgule) ; ses fichiers ont tous les mêmes colonnes, et des tables de métadonnées les accompagnent. Les fichiers README de l'archive, en français et en anglais, les décrivent.</li>
</ul>
HELP
        ,
        'underway'     => "L'export de chronique est en cours. Vous recevrez prochainement un lien par e-mail.",
        // « Mes téléchargements », au menu sous le nom du compte (ExportController::historyAction ; Lou, 2026-12-12 et 14)
        'history'      => [
            'title'                => 'Mes téléchargements',
            'intro(%days%,%size%)' => "Vos exports, du plus récent au plus ancien (les %size% derniers). Le lien d'une archive vaut %days% jours. Le bouton Relancer refait un export sur les données du jour, et son lien vous arrive par e-mail.",
            'empty'                => "Aucun export pour l'instant : ceux que vous ferez avec votre compte paraîtront ici.",
            'requested'            => 'Demandé le (UTC)',
            'what'                 => 'Export',
            'link'                 => 'Lien',
            'waiting'              => 'En attente',
            'running'              => 'En cours',
            'follow'               => 'Suivre',
            'ready(%date%)'        => "Valable jusqu'au %date% UTC",
            'download'             => 'Télécharger',
            'expired'              => 'Expiré',
            'failed'               => 'Échec',
            'missing'              => 'Une chronique de cet export a été supprimée depuis.',
            'again'                => 'Relancer',
            'againTitle'           => 'Refaire cet export sur les données du jour : son lien vous arrivera par e-mail',
            'queued'               => "L'export est relancé : son lien vous arrivera par e-mail, et paraîtra ici.",
            'invalidForm'          => 'Le formulaire a expiré : réessayez.',
            'cannot'               => 'Cet export ne peut pas être relancé.',
            'terms'                => "Pour relancer un export de chroniques en accès restreint, acceptez les conditions générales d'utilisation.",
        ],
        // La licence, dans la fenêtre d'export, en deux phrases ; la page des conditions la détaille (Lou, 2026-11-19)
        'licence'      => 'Ces données sont sous <a href="https://www.data.gouv.fr/datasets/licence-ouverte-2-0" target="_blank" rel="noopener">Licence Ouverte Etalab 2.0</a> : vous pouvez les réutiliser librement, en mentionnant leur source (voir <a href="%url%">conditions d\'utilisation</a>).',
        // Ce qu'un compte apporte, dit à qui exporte sans compte : dans la fenêtre d'export, en deux lignes, pour que
        // « Exporter » reste à l'écran d'un portable ; sur la page de suivi, avec les étiquettes (Lou, 2026-11-16 et 19 ;
        // dev/plans/2026-11-16_reopening.md, point 4)
        'account'      => 'Avec un compte, le lien de l\'export arrive par e-mail, et vos favoris s\'exportent d\'un coup : <a href="%register%">créer un compte</a> ou <a href="%login%">se connecter</a>.',
        'accountFull'  => 'Avec un compte, le lien de l\'export arrive par e-mail, et vos chroniques se gardent en favoris, rangées par étiquettes, pour les exporter d\'un coup : <a href="%register%">créer un compte</a> ou <a href="%login%">se connecter</a>.',
        // L'invitation à créer un compte, dans la fenêtre d'export et sur la page d'attente, sans chiffre d'usage
        // (Lou, 2026-12-03 ; dev/plans/2026-12-03_account-invitation.md)
        'invite'       => [
            'question'        => 'Exporter avec un compte ?',
            'text'            => "Un compte aide les gestionnaires à mieux connaître l'intérêt porté à leurs données, pour orienter leurs projets et faire vivre l'observatoire.",
            'mail'            => "Le lien de l'export par e-mail",
            'keep(%days%)'    => "Le lien gardé %days% jours, au lieu d'une heure",
            'favorites'       => "Vos favoris, exportés d'un coup",
            'volume'          => 'Des exports dix fois plus gros',
            'create'          => 'Créer un compte',
            'login'           => 'Déjà un compte ? <a href="%login%">Se connecter</a>',
            'createAndExport' => 'Créer un compte et exporter',
            'formTitle'       => "Votre compte, pendant que l'export se prépare",
            'formTitleDone'   => 'Créer votre compte',
            'submit'          => 'Créer mon compte',
            'ownedTitle'      => 'Export rattaché à un compte',
            'owned(%days%)'   => 'Cet export est rattaché à un compte : son lien reste valable %days% jours.',
            // Connecté, l'export de ce compte, rattaché à la création du compte ou à la connexion (2026-12-14)
            'mineTitle'       => 'Exporté avec votre compte',
            'mine(%days%)'    => 'Cet export est rattaché à votre compte : son lien reste valable %days% jours.',
        ],
        // « Créer un compte et exporter », en deux étapes : le compte, puis l'export (Lou, 2026-12-12)
        'signup'       => [
            'title'          => 'Créer un compte et exporter',
            'step1'          => 'Votre compte',
            'step2'          => 'Votre export',
            'formTitle'      => 'Votre compte',
            'preparing'      => "Votre export se prépare pendant ce temps. Il vous attend à l'étape suivante, une fois votre adresse confirmée.",
            'submit'         => 'Créer mon compte',
        ],
        // Le volume d'une demande et ses deux seuils (ExportController, réglés dans l'environnement ; Lou, 2026-11-16)
        'tooHeavy'     => "Cet export compte %volume% %what% : sans compte, la limite est de %max%. Connectez-vous (le lien de l'export arrive alors par e-mail), ou réduisez la période, le nombre de chroniques, ou augmentez le pas de temps.",
        'tooLarge'     => "Cet export compte %volume% %what% : la limite est de %max% par demande, pour que la file des exports reste disponible à tous. Réduisez la période, le nombre de chroniques, ou augmentez le pas de temps, quitte à exporter en plusieurs fois.",
        'values'       => [
            'read'     => 'valeurs',
            'computed' => 'valeurs calculées (moyennes ou cumuls)',
        ],
        'tooMany'      => "Trop d'exports demandés depuis votre adresse : réessayez dans une heure, ou connectez-vous.",
        'busy'         => "La file des exports est chargée : réessayez plus tard, ou connectez-vous.",
        'status'       => [
            'waiting'           => "Votre export attend son tour. Cette page se met à jour d'elle-même, et vous pouvez y revenir plus tard par son adresse.",
            'running'           => "L'export se prépare. Cette page se met à jour d'elle-même, et vous pouvez y revenir plus tard par son adresse.",
            'finished(%days%)'  => 'Votre export est prêt. Ce lien reste valable %days% jours.',
            // Sans compte, une heure après la fin de l'export (Lou, 2026-12-03 ; ExportFiles)
            'finishedAnonymous' => "[0,1] Sans compte, ce lien reste valable une heure après la fin de l'export : encore une minute. | ]1,Inf] Sans compte, ce lien reste valable une heure après la fin de l'export : encore %count% minutes.",
            'linkAnonymous'     => "Sans compte, son lien restera valable une heure après la fin de l'export.",
            // La page d'attente remise en forme (dev/plans/2026-12-03_account-invitation.md)
            'card'              => 'Votre export',
            'steps'             => ['waiting' => 'Demandé', 'running' => 'En cours', 'finished' => 'Prêt'],
            'chroniques'        => '[0,1] %count% chronique | ]1,Inf] %count% chroniques',
            'period'            => 'Du %begin% au %end%',
            'minutes'           => '[0,1] pas de %count% minute | ]1,Inf] pas de %count% minutes',
            'downloadArchive'   => "Télécharger l'archive",
            'back'              => ['chronique' => 'Retour à la chronique', 'favorites' => 'Retour à mes favoris', 'observatory' => "Retour à l'observatoire"],
            'download'          => 'Télécharger',
            'failed'            => "Cet export n'a pas pu se faire. Vous pouvez réessayer, ou écrire aux gestionnaires de l'observatoire.",
            'expired'           => 'Ce lien a expiré : le fichier a été retiré. Demandez de nouveau cet export.',
            // Sans compte, rien d'autre que cette adresse ne mène à l'export (Lou, 2026-11-16)
        ],
        'error'        => [
            'abort'                               => "Pour des raisons techniques l'export de mesures n'a pas pu se faire.",
            'badExportType'                       => "Export de chronique(s) : échantillonnage à l'export incorrect.",
            'badTimeStep'                         => 'Export de chronique(s) : pas de temps incorrect.',
            'badTimeStep(%min%, %max%)'           => 'Export de chronique(s) : le pas de temps doit être compris entre %min% et %max%.',
            'badTimeStepForExportType'            => "Export de chronique(s) : pas de temps incorrect pour ce type d'export.",
            'badTimezone'                         => 'Export de chronique(s) : fuseau horaire incorrect.',
            'badBeginDate'                        => 'Export de chronique(s) : date de début incorrecte.',
            'badCumulStartTime'                   => 'Export de chronique(s) : heure de début des cumuls incorrecte.',
            'badEndDate'                          => 'Export de chronique(s) : date de fin incorrecte.',
            'badFormat'                           => 'Export de chronique(s) : format incorrect.',
            'noChronique'                         => 'Export de chronique(s) : aucune chronique sélectionnée.',
            'badChronique(%chroniqueId%)'         => "La chronique %chroniqueId% n'existe pas ou n'est pas accessible.\n",
            'isNotSupported(%chronique%, Plage)'  => "La chronique continue «\u{a0}%chronique%\u{a0}» n'est pas supportée par ce format d'export.\n",
            'isNotSupported(%chronique%, Mesure)' => "La chronique discontinue «\u{a0}%chronique%\u{a0}» n'est pas supportée par ce format d'export.\n",
            'measureDirectionNotSpecified'        => 'Choix des dates à exporter (en début ou fin des intervalles) non spécifié.',
            'timeStepNotSpecified'                => 'Pas de temps non spécifié.',
            'noStartingTime'                      => "Veuillez préciser à quel type d'instant les mesures exportées doivent commencer.",
        ],
        'job_queued(%job_id%)' => "L'export de chronique est en cours. Vous recevrez prochainement un lien par e-mail. (Job #%job_id%)",
        'report'               => [
            'headline' => [
                '1(%format%, %date%)' => "Export du %date% UTC au format «\u{a0}%format%\u{a0}»",
                '2(%begin%, %end%)'   => "Période d'extraction : du %begin% UTC au %end% UTC",
                '3(%timezone%)'       => 'Fuseau horaire : %timezone% ',
            ],

            'chronique(%chronique%)' => "Chronique «\u{a0}%chronique%\u{a0}» :",

            'chroniqueCalculee(%chronique%)' => "Chronique calculée «\u{a0}%chronique%\u{a0}» :",

            'measures(%number%,%first%,%last%)' => '[0,0]Aucune mesure présente|' .
                '[1,1]Une mesure présente|' .
                ']1,Inf]%number% mesures présentes, du %first% au %last%',

            'file(%file%)' => 'Fichier : %file%',

            'doi' => [
                'header(%observatoire%)'    => "DOI associés à l'observatoire «\u{a0}%observatoire%\u{a0}» :",
                'item(%doi%,%description%}' => 'dx.doi.org/%doi% [ %description% ]',
            ],

            'resampled' => [
                'header'                   => 'Export réalisé à pas de temps fixe',
                'type(%type%)'             => "Type d'échantillonnage : %type%",
                'timestep'                 => 'Pas de temps :',
                'timestep-var(%timestep%)' => '[0,1]%timestep% minute|]1,Inf]%timestep% minutes',
                'count(%count%)'           => '[0,0]Aucune mesure exportée|' .
                    '[1,1]Une mesure exportée|' .
                    ']1,Inf]%count% mesures exportées',
                'types'                    => [
                    'instantaneous' => 'interpolation linéaire',
                    'mean'          => 'moyenne',
                    'cumulative'    => 'cumul',
                ],
            ],

            'chronique.lq_ld'               => [
                'options'                      => [
                    'true_value'  => "utilisation des valeurs d'origine",
                    'half_value'  => 'valeurs divisées par 2',
                    'placeholder' => 'valeurs remplacées par la constante ',
                    'gap'         => 'valeurs traitées comme des mesures invalides',
                ],
            ],

            'calculated' => [
                'input'                       => [
                    'unique(%chronique%)'     => "Chronique mère unique : «\u{a0}%chronique%\u{a0}»",
                    'first(%chronique%)'      => "Première chronique mère : «\u{a0}%chronique%\u{a0}»",
                    'second(%chronique%)'     => "Seconde chronique mère : «\u{a0}%chronique%\u{a0}»",
                ],
                'limit_policy(%limitPolicy%)' => 'Transformation des limites de quantification / détection : %limitPolicy%',

                'bareme' => [
                    'header(%bareme%)'             => "Barème «\u{a0}%bareme%\u{a0}»",
                    'created(%dateCreation%)'      => ', créé le %dateCreation% UTC',
                    'applied'                      => ', appliqué ',
                    'from(%dateDebut%)'            => 'à partir du %dateDebut% UTC',
                    'range(%dateDebut%,%dateFin%)' => 'du %dateDebut% UTC au %dateFin% UTC',
                ],
            ],

            'error'                  => "Une erreur s'est produite pendant l'export :",
            'chronique.noHydro2Code' => "    -> ATTENTION : aucun «\u{a0}code Hydro2\u{a0}» trouvé ; «\u{a0}code station\u{a0}» utilisé.\n\n",
        ],
    ],
    'controle.export' => [
        'title' => 'Exportation de points de contrôle',
    ],
    'bareme.export'   => [
        'report' => [
            'main(%format%, %date%, %chronicle%)' => "Export du %date% UTC pour la chronique calculée «\u{a0}%chronicle%\u{a0}»\n" .
                "Les qualités sont au format «\u{a0}%format%\u{a0}»",
            'bareme'                              => [
                'base(%bareme%, %dateCreation%, %inputUnit%, %outputUnit%, %number%, %min%, %max%)' => "\n\nBarème «\u{a0}%bareme%\u{a0}» créé le %dateCreation% UTC\n" .
                    "    -> Unité d'entrée : %inputUnit%\n" .
                    "    -> Unité de sortie : %outputUnit%\n" .
                    "    -> %number% lignes exportées pour des valeurs en abscisse allant de %min% à %max%\n",
                'parentChronicle(%parentChronicle%)'                                                => "    -> Chronique mère : «\u{a0}%parentChronicle%\u{a0}»\n",
                'applyFromTo(%dateBegin%, %dateEnd%)'                                               => "    -> Appliqué du %dateBegin% au %dateEnd%\n",
                'applyFrom(%dateBegin%)'                                                            => "    -> Appliqué à partir du %dateBegin%\n",
                'notApplied'                                                                        => "    -> Non appliqué pour cette chronique calculée\n",
                'outputFile(%file%)'                                                                => '    -> Fichier : %file%',
            ],
        ],
        'error'  => [
            'badBareme(%id%)' => 'Barème n°%id% inconnu',
        ],
    ],
];

$jobs = [
    'job'             => [
        'title'         => [
            'list'       => 'Jobs',
            'show(%id%)' => 'Job n°%id%',
        ],
        'state'         => [
            'new'        => 'Nouveau',
            'pending'    => 'En attente',
            'ready'      => 'Prêt',
            'canceled'   => 'Annulé',
            'running'    => 'En cours',
            'finished'   => 'Réussi',
            'failed'     => 'Échec',
            'terminated' => 'Temps limite dépassé',
            'incomplete' => 'Erreur',
        ],
        'state.tooltip' => [
            'new'        => "Le job vient d'être créé.",
            'pending'    => 'Le job attends sa date programmée ou la fin des jobs dont il dépend.',
            'ready'      => 'Le job sera exécuté dès que possible.',
            'canceled'   => 'Le job a été annulé par son propriétaire ou un administrateur.',
            'running'    => "Le job est en cours d'exécution.",
            'finished'   => 'Le job a été exécuté avec succès.',
            'failed'     => 'Le job a échoué.',
            'terminated' => 'Le job a dépassé la limite de temps imparti.',
            'incomplete' => "Une erreur indépendante du job s'est produite.",
        ],
        'id'            => 'Numéro',
        'owner'         => 'Demandeur',
        'observatoire'  => 'Observatoire',
        'chronicles'    => 'Chronique(s)',
        'created_at'    => 'Créé le',
        'started_at'    => 'Commencé le',
        'closed_at'     => 'Terminé le',
        'queue'         => 'Queue',
        'priority'      => 'Priorité',
        'command'       => 'Commande',
        'arguments'     => 'Arguments',
        'runtime'       => "Temps d'exécution (s)",
        'output'        => 'Message(s)',
        'error_output'  => "Message(s) d'erreur",
        'exit_code'     => 'Code de sortie',
        'actions'       => 'Actions',
        'button.retry'  => 'Relancer',
        'description'   => [
            'bdoh:compute:filling_rates' => 'Calcul des taux de remplissage',
            'bdoh:compute:chronique'     => "Calcul d'une chronique",
            'bdoh:convert:chronique'     => "Conversion d'une chronique",
            'bdoh:export:identical'      => "Export de mesures à l'identique",
            'bdoh:export:instantaneous'  => 'Export de mesures avec interpolation linéaire',
            'bdoh:export:mean'           => 'Export de mesures avec calcul de moyennes',
            'bdoh:export:cumulative'     => 'Export de mesures avec calcul de cumuls',
            'theia:send:json:data'       => "Envoi du JSON de l'observatoire à Theia/OZCAR",
        ],
        'refreshInfo'   => "Pensez à rafraîchir la page pour visualiser l'évolution des jobs.",
        'refreshPage'   => 'Rafraîchir la page',
        'jobList'       => 'Liste des jobs',
    ],
    'job.description' => 'Description',
    'job.state'       => 'État',
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

return array_merge($entities, $fields, $chroniqueTypes, $fileFormats, $export, $jobs);
