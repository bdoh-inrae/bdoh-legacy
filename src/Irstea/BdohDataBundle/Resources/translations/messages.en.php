<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

$entities = require __DIR__ . '/entitiesSingulars.en.php';
$fields = require __DIR__ . '/fields.en.php';

/*************************************************
 * 'CHRONIQUE' TYPES
 ************************************************/

$chroniqueTypes = [
    'chronique.type.continue'    => 'Continuous time series',
    'chronique.type.discontinue' => 'Discontinuous time series',
    'chronique.type.calculee'    => 'Calculated time series',
    'chronique.type.convertie'   => 'Converted time series',
    'type.continue'              => 'continuous',
    'type.discontinue'           => 'discontinuous',
    'type.calculee'              => 'calculated',
    'type.convertie'             => 'converted',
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
        'title'        => '[0,1] Download this time series | ]1,Inf] Download the time series',
        'help'         => 'Help',
        'help-title'   => 'Help - Download time series',
        'help-content' => <<<HELP
<ul>
    <li>The time zone for the selection of start/end dates and hours is UTC.</li>
    <li>The default option for download is "identical time step":
        <ul>
            <li>the original time step of the time series is conserved (it is potentially variable)</li>
            <li>several time series belonging to a same station can be downloaded at the same time</li>
            <li>the length of a time series is not limited, and the file is retrieved through a link.</li>
        </ul>
    </li>
    <li>Some time series can be downloaded with an option for fixed time step calculation (using linear interpolation, mean calculation or sum calculation):</li>
    <ul>
        <li>only one time series can be downloaded at a time</li>
        <li>the period no longer depends on the time step: the whole time series can be requested at once, within the volume limit described below</li>
        <li>data are downloaded through a link, valid for one hour after the export ends without an account, and for 7 days with an account, where it also arrives by e-mail</li>
        <li>the options for fixed time step calculation are: (i) for linear interpolation, a time step between 1 and 1440 minutes; (ii) for mean and sum calculations, one of the time steps available in the drop-down list. The interpolated values start at a round time. Option “\u{a0}event\u{a0}” calculates the mean or sum of the values in the time range of the event (1 output value).</li>
    </ul>
    <li>One separate file is downloaded for each time series.</li>
    <li>The volume of a download is counted in written values, all time series together. Above a first threshold, an account is required; above a second one, ten times higher, the request is refused, and the message gives the requested volume and the limit: reduce the period, the number of time series, or increase the time step, splitting the download if needed. Means and sums, much longer to compute, have lower thresholds.</li>
    <li>For downloads of continuous time series with identical time step or linear interpolation, three file formats are available: BDOH standard, Hydro2 QTVAR or CSV.</li>
    <li>For fixed time steps with mean/sum calculation options, and for discontinuous time series, two formats are available: "BDOH discontinu" or CSV.</li>
    <li>The CSV format is a standard CSV (UTF-8, comma between columns, decimal point, ISO 8601 dates), readable in R or Python, and in a spreadsheet through its CSV import (UTF-8 encoding, comma separator); its files all have the same columns, and metadata tables come with them. The README files of the archive, in French and in English, describe them.</li>
</ul>
HELP
        ,
        'underway'     => 'The download of the time series is underway. You will shortly receive a link by e-mail.',
        'history'      => [
            'title'                => 'My downloads',
            'intro(%days%,%size%)' => 'Your exports, from the most recent (the last %size%). The link of an archive is valid for %days% days. The Relaunch button runs an export again on current data, and its link reaches you by e-mail.',
            'empty'                => 'No export yet: those you make with your account will appear here.',
            'requested'            => 'Requested on (UTC)',
            'what'                 => 'Export',
            'link'                 => 'Link',
            'waiting'              => 'Waiting',
            'running'              => 'In progress',
            'follow'               => 'Follow',
            'ready(%date%)'        => 'Valid until %date% UTC',
            'download'             => 'Download',
            'expired'              => 'Expired',
            'failed'               => 'Failed',
            'missing'              => 'A time series of this export has been deleted since.',
            'again'                => 'Relaunch',
            'againTitle'           => 'Run this export again on current data: its link will reach you by e-mail',
            'queued'               => 'The export is relaunched: its link will reach you by e-mail, and will appear here.',
            'invalidForm'          => 'The form has expired: please try again.',
            'cannot'               => 'This export cannot be relaunched.',
            'terms'                => 'To relaunch an export of restricted time series, accept the general terms of use.',
        ],
        // The licence, in the export window, in two sentences; the terms of use page details it (Lou, 2026-11-19)
        'licence'      => 'These data are available under the <a href="https://www.data.gouv.fr/datasets/licence-ouverte-2-0" target="_blank" rel="noopener">Etalab Open Licence 2.0</a>: you may reuse them freely, mentioning their source (see <a href="%url%">terms of use</a>).',
        // What an account brings, said to whoever downloads without one: in the export window, in two lines, so that
        // "Download" stays on a laptop screen; on the tracking page, with the labels (Lou, 2026-11-16 and 19;
        // dev/plans/2026-11-16_reopening.md, point 4)
        'account'      => 'With an account, the link to the download is sent by e-mail, and your favourites download all at once: <a href="%register%">create an account</a> or <a href="%login%">sign in</a>.',
        'accountFull'  => 'With an account, the link to the download is sent by e-mail, and your time series can be kept as favourites, sorted by labels, to download them all at once: <a href="%register%">create an account</a> or <a href="%login%">sign in</a>.',
        // The volume of a request and its two thresholds (ExportController, set in the environment; Lou, 2026-11-16)
        // The invitation to create an account, in the export window and on the waiting page, without usage figures
        // (Lou, 2026-12-03; dev/plans/2026-12-03_account-invitation.md)
        'invite'       => [
            'question'        => 'Download with an account?',
            'text'            => 'An account helps the managers better understand the interest in their data, to steer their projects and keep the observatory alive.',
            'mail'            => 'The download link by e-mail',
            'keep(%days%)'    => 'The link kept %days% days, instead of one hour',
            'favorites'       => 'Your favorites, downloaded at once',
            'volume'          => 'Downloads ten times larger',
            'create'          => 'Create an account',
            'login'           => 'Already have an account? <a href="%login%">Log in</a>',
            'createAndExport' => 'Create an account and download',
            'formTitle'       => 'Your account, while the download is being prepared',
            'formTitleDone'   => 'Create your account',
            'submit'          => 'Create my account',
            'ownedTitle'      => 'Download attached to an account',
            'owned(%days%)'   => 'This download is attached to an account: its link remains valid for %days% days.',
            // Signed in, the download of this account, attached when creating the account or signing in (2026-12-14)
            'mineTitle'       => 'Downloaded with your account',
            'mine(%days%)'    => 'This download is attached to your account: its link remains valid for %days% days.',
        ],
        // "Create an account and download", in two steps: the account, then the download (Lou, 2026-12-12)
        'signup'       => [
            'title'          => 'Create an account and download',
            'step1'          => 'Your account',
            'step2'          => 'Your download',
            'formTitle'      => 'Your account',
            'preparing'      => 'Your download is being prepared meanwhile. It waits for you at the next step, once your address is confirmed.',
            'submit'         => 'Create my account',
        ],
        'tooHeavy'     => 'This download amounts to %volume% %what%: without an account, the limit is %max%. Sign in (the link to the download is then sent by e-mail), or reduce the period, the number of time series, or increase the time step.',
        'tooLarge'     => 'This download amounts to %volume% %what%: the limit is %max% per request, so that the download queue stays available to everyone. Reduce the period, the number of time series, or increase the time step, splitting the download if needed.',
        'values'       => [
            'read'     => 'values',
            'computed' => 'computed values (means or sums)',
        ],
        'tooMany'      => 'Too many downloads requested from your address: try again in an hour, or sign in.',
        'busy'         => 'The download queue is busy: try again later, or sign in.',
        'status'       => [
            'waiting'           => 'Your download is waiting for its turn. This page updates itself, and you can come back to it later through its address.',
            'running'           => 'Your download is being prepared. This page updates itself, and you can come back to it later through its address.',
            'finished(%days%)'  => 'Your download is ready. This link remains valid for %days% days.',
            // Without an account, one hour after the export ends (Lou, 2026-12-03; ExportFiles)
            'finishedAnonymous' => '[0,1] Without an account, this link remains valid for one hour after the export ends: one more minute. | ]1,Inf] Without an account, this link remains valid for one hour after the export ends: %count% more minutes.',
            'linkAnonymous'     => 'Without an account, its link will remain valid for one hour after the export ends.',
            // The waiting page, redesigned (dev/plans/2026-12-03_account-invitation.md)
            'card'              => 'Your download',
            'steps'             => ['waiting' => 'Requested', 'running' => 'Underway', 'finished' => 'Ready'],
            'chroniques'        => '[0,1] %count% time series | ]1,Inf] %count% time series',
            'period'            => 'From %begin% to %end%',
            'minutes'           => '[0,1] %count% minute step | ]1,Inf] %count% minute step',
            'downloadArchive'   => 'Download the archive',
            'back'              => ['chronique' => 'Back to the time series', 'favorites' => 'Back to my favorites', 'observatory' => 'Back to the observatory'],
            'download'          => 'Download',
            'failed'            => 'This download could not be done. You can try again, or write to the managers of the observatory.',
            'expired'           => 'This link has expired: the file has been removed. Request this download again.',
            // Without an account, nothing else than this address leads to the download (Lou, 2026-11-16)
        ],
        'error'        => [
            'abort'                               => 'For technical reasons, the download could not be done.',
            'badExportType'                       => 'Download of the time series: incorrect time step for extraction.',
            'badTimeStep'                         => 'Download of the time series: incorrect time step.',
            'badTimeStep(%min%, %max%)'           => 'Download of the time series: the time step must be between %min% and %max%.',
            'badTimeStepForExportType'            => 'Download of the time series: incorrect time step for this extraction type.',
            'badTimezone'                         => 'Download of the time series: incorrect time zone.',
            'badBeginDate'                        => 'Download of the time series: incorrect start date.',
            'badCumulStartTime'                   => 'Download of the time series: bad start time of accumulations.',
            'badEndDate'                          => 'Download of the time series: incorrect end date.',
            'badFormat'                           => 'Download of the time series: incorrect format.',
            'noChronique'                         => 'Download of the time series: no selected time series.',
            'badChronique(%chroniqueId%)'         => "The time series %chroniqueId% does not exist or is not available.\n",
            'isNotSupported(%chronique%, Plage)'  => "The continuous time series “\u{a0}%chronique%\u{a0}” can not be downloaded with this format.\n",
            'isNotSupported(%chronique%, Mesure)' => "The discontinuous time series “\u{a0}%chronique%\u{a0}” can not be downloaded with this format.\n",
            'measureDirectionNotSpecified'        => 'Choice of dates for extraction (at the beginning or end of time intervals) not specified.',
            'timeStepNotSpecified'                => 'Time step not specified.',
            'noStartingTime'                      => 'Please specify at which type of instant the extracted data must start.',
        ],
        'job_queued(%job_id%)' => 'The download of the time series is underway. You will shortly receive a link by e-mail. (Job #%job_id%)',
        'report'               => [
            'headline' => [
                '1(%format%, %date%)' => "Download from %date% UTC in the format “\u{a0}%format%\u{a0}”",
                '2(%begin%, %end%)'   => 'Requested period: from %begin% UTC to %end% UTC',
                '3(%timezone%)'       => 'Timezone: %timezone% ',
            ],

            'chronique(%chronique%)' => "Time series “\u{a0}%chronique%\u{a0}”:",

            'chroniqueCalculee(%chronique%)' => "Calculated time series “\u{a0}%chronique%\u{a0}”:",

            'measures(%number%,%first%,%last%)' => '[0,0]No data points found|' .
                '[1,1]One data point found|' .
                ']1,Inf]%number% data points found, from %first% to %last%',

            'file(%file%)' => 'File: %file%',

            'doi' => [
                'header(%observatoire%)'    => "DOI related to the observatory “\u{a0}%observatoire%\u{a0}”:",
                'item(%doi%,%description%}' => 'dx.doi.org/%doi% [ %description% ]',
            ],

            'resampled' => [
                'header'                   => 'Download made with fixed time steps',
                'type(%type%)'             => 'Sampling type: %type%',
                'timestep'                 => 'Time step:',
                'timestep-var(%timestep%)' => '[0,1]%timestep% minute|]1,Inf]%timestep% minutes',
                'count(%count%)'           => '[0,0]No data points extracted|' .
                    '[1,1]One data point extracted|' .
                    ']1,Inf]%count% data points extracted',
                'types'                    => [
                    'instantaneous' => 'linear interpolation',
                    'mean'          => 'mean',
                    'cumulative'    => 'accumulation',
                ],
            ],

            'chronique.lq_ld'               => [
                'options'                      => [
                    'true_value'  => 'use of the original values',
                    'half_value'  => 'values divided by 2',
                    'placeholder' => 'values replaced by the placeholder value ',
                    'gap'         => 'values processed as invalid data',
                ],
            ],

            'calculated' => [
                'input'                       => [
                    'unique(%chronique%)'     => "Single parent time series: “\u{a0}%chronique%\u{a0}”",
                    'first(%chronique%)'      => "First parent time series: “\u{a0}%chronique%\u{a0}”",
                    'second(%chronique%)'     => "Second parent time series: “\u{a0}%chronique%\u{a0}”",
                ],
                'limit_policy(%limitPolicy%)' => 'Transformation of quantification/detection limits: %limitPolicy%',

                'bareme' => [
                    'header(%bareme%)'             => "Scale “\u{a0}%bareme%\u{a0}”",
                    'created(%dateCreation%)'      => ', as of %dateCreation% UTC',
                    'applied'                      => ', applied ',
                    'from(%dateDebut%)'            => 'from %dateDebut% UTC onward',
                    'range(%dateDebut%,%dateFin%)' => 'from %dateDebut% UTC to %dateFin% UTC',
                ],
            ],

            'error'                  => 'An error happened during the extraction:',
            'chronique.noHydro2Code' => "    -> WARNING: no “\u{a0}Hydro2 code\u{a0}” found; “\u{a0}station code\u{a0}” used instead.\n\n",
        ],
    ],
    'controle.export' => [
        'title' => 'Exporting checkpoints',
    ],
    'bareme.export'   => [
        'report' => [
            'main(%format%, %date%, %chronicle%)' => "Download made on %date% UTC for the calculated time series “\u{a0}%chronicle%\u{a0}”\n" .
                "Qualities are in the format “\u{a0}%format%\u{a0}”",
            'bareme'                              => [
                'base(%bareme%, %dateCreation%, %inputUnit%, %outputUnit%, %number%, %min%, %max%)' => "\n\nScale “\u{a0}%bareme%\u{a0}” created on %dateCreation% UTC\n" .
                    "    -> Input unit: %inputUnit%\n" .
                    "    -> Output unit: %outputUnit%\n" .
                    "    -> %number% exported lines for values in abscissa ranging from %min% to %max%\n",
                'parentChronicle(%parentChronicle%)'                                                => "    -> Parent time series: “\u{a0}%parentChronicle%\u{a0}”\n",
                'applyFromTo(%dateBegin%, %dateEnd%)'                                               => "    -> Applied from %dateBegin% UTC to %dateEnd% UTC\n",
                'applyFrom(%dateBegin%)'                                                            => "    -> Applied from %dateBegin% UTC\n",
                'notApplied'                                                                        => "    -> Not applied for this calculated time series\n",
                'outputFile(%file%)'                                                                => '    -> File: %file%',
            ],
        ],
        'error'  => [
            'badBareme(%id%)' => 'Scale #%id% unknown',
        ],
    ],
];

$jobs = [
    'job'             => [
        'title'         => [
            'list'       => 'Jobs',
            'show(%id%)' => 'Job #%id%',
        ],
        'state'         => [
            'new'        => 'New',
            'pending'    => 'Pending',
            'ready'      => 'Ready',
            'canceled'   => 'Canceled',
            'running'    => 'Running',
            'finished'   => 'Finished',
            'failed'     => 'Failed',
            'terminated' => 'Timed out',
            'incomplete' => 'Error',
        ],
        'state.tooltip' => [
            'new'        => 'The job has just been created.',
            'pending'    => 'The job is pending its programmed date or another job.',
            'ready'      => 'The job will be run as soon as possible.',
            'canceled'   => 'The job has been canceled by the user or an administrator.',
            'running'    => 'The job is running.',
            'finished'   => 'The job has succesfully finished.',
            'failed'     => 'The job failed.',
            'terminated' => 'The job ran longer than its allowed duration.',
            'incomplete' => 'An indenpendent error happened during the job processing.',
        ],
        'id'            => 'Number',
        'owner'         => 'Requester',
        'observatoire'  => 'Observatory',
        'chronicles'    => 'Time series',
        'created_at'    => 'Created at',
        'started_at'    => 'Started at',
        'closed_at'     => 'Closed at',
        'queue'         => 'Queue',
        'priority'      => 'Priority',
        'command'       => 'Command',
        'arguments'     => 'Arguments',
        'runtime'       => 'Run time (s)',
        'output'        => 'Message(s)',
        'error_output'  => 'Error message(s)',
        'exit_code'     => 'Exit code',
        'actions'       => 'Actions',
        'button.retry'  => 'Retry',
        'description'   => [
            'bdoh:compute:filling_rates' => 'Data completenes calculation',
            'bdoh:compute:chronique'     => 'Time series calculation',
            'bdoh:convert:chronique'     => 'Time series conversion',
            'bdoh:export:identical'      => 'Data download as is',
            'bdoh:export:instantaneous'  => 'Data download with linear interpolation',
            'bdoh:export:mean'           => 'Data download with mean calculation',
            'bdoh:export:cumulative'     => 'Data download with sum calculation',
        ],
        'refreshInfo'   => 'Please remember to refresh the page to view the jobs progression.',
        'refreshPage'   => 'Refresh the page',
        'jobList'       => 'Job list',
    ],
    'job.description' => 'Description',
    'job.state'       => 'State',
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

return array_merge($entities, $fields, $chroniqueTypes, $fileFormats, $export, $jobs);
