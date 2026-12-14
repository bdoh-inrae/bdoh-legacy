<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

$errors = [
    'Error.notFile(%file%)'                  => "“\u{a0}%file%\u{a0}”: This path is not that of a valid file",
    'Error.zip.cantCreate'                   => 'Unable to create the ZIP archive',
    'Error.file.cantRead(%file%)'            => "Unable to read file “\u{a0}%file%\u{a0}”",
    'Error.file.cantCreate(%file%)'          => "Unable to create file “\u{a0}%file%\u{a0}”",
    'Error.file.cantWrite(%file%)'           => "Unable to write to file “\u{a0}%file%\u{a0}”: the disk may be full. Nothing was imported.",
    'Error.file.chmodFailed(%file%,%mode%)'  => "Unable to assign permissions “\u{a0}%mode%\u{a0}” to file “\u{a0}%file%\u{a0}”",
    'Error.baseLessFile.cantCompile(%file%)' => "Unable to compile the LESS base file: “\u{a0}%file%\u{a0}”",
];

/*************************************************
 * OBSERVATOIRE
 ************************************************/

$observatoire = [
    'Observatoire' => [
        'selector'                     => 'Observatories',
        'notExist(%observatoireSlug%)' => "Observatory “\u{a0}%observatoireSlug%\u{a0}” does not exist!",
        'cssFile.cantCreate(%file%)'   => "Unable to create the CSS file for the observatory: “\u{a0}%file%\u{a0}”",
        'cssFile.cantRemove(%file%)'   => "Unable to remove the CSS file for the observatory: “\u{a0}%file%\u{a0}”",
        'Tous'                         => 'All the observatories',
    ],
];

/*************************************************
 * ABOUT DATES
 ************************************************/

$dates = [
    'Year'  => 'Year',
    'Month' => 'Month',
    'Jan'   => 'Jan',
    'Feb'   => 'Feb',
    'Mar'   => 'Mar',
    'Apr'   => 'Apr',
    'May'   => 'May',
    'Jun'   => 'Jun',
    'Jul'   => 'Jul',
    'Aug'   => 'Aug',
    'Sep'   => 'Sep',
    'Oct'   => 'Oct',
    'Nov'   => 'Nov',
    'Dec'   => 'Dec',
];

/*************************************************
 * VARIOUS MESSAGES
 ************************************************/

$various = [
    'account.create'                          => 'Register',
    'account.downloads'                       => 'My downloads',
    'account.edit'                            => 'Modify your account',
    'account.login'                           => 'Sign in',
    'account.logout'                          => 'Sign out',
    'accueil'                                 => 'Home',
    'accueilMessage'                          => "The Hydrology Observatory Database (Base de Données des Observatoires en Hydrologie, BDOH) aims at managing, banking and providing hydrological and biogeochemical data from long-term observatories managed by French research organisations. These observatories consist of experimental sites in which data are collected continuously or during recurring campaigns: rainfall, water levels and river flow rates, groundwater levels, suspended matter fluxes, concentration of various substances, etc. The oldest observatory has been operating since 1962.\n\n" .
        "These data are used for research by scientists and their partners, as well as the public or private stakeholders in environmental protection and water management (State services, local authorities, engineering offices, industry). Open data are accessible free of charge, without registration, under the Etalab Open Licence 2.0. User accounts give access to more features and additional data.\n\n" .
        'In BDOH, data are naturally organised by Observatories, which are independently managed by the research units in charge.',
    'accueilObservatoires'                    => 'Observatories main page',
    'administration'                          => 'Administration',
    'advancedSearch'                          => 'Search',
    'astuceDate'                              => 'Tip: the date can be typed as digits only (example: 130495 -> 13/04/1995). If you type 1304, the current year is added automatically.',
    'applyDates'                              => 'Write dates located',
    'atBeginning'                             => 'at the beginning',
    'atEnd'                                   => 'at the end',
    'ofMeasureRanges'                         => 'of data time ranges',
    'askDataAccess'                           => 'Access to reserved time series',
    'askManager'                              => 'Contact a manager',
    'backToHome'                              => 'Home',
    'begin'                                   => 'Start',
    'beingCanceled'                           => 'Cancelling',
    'betterStartAtExistingTime'               => "Choosing “\u{a0}from a data point\u{a0}” will usually lead to a more accurate interpolation for this kind of time series",
    'cancel'                                  => 'Cancel',
    'chroniquesBox'                           => 'Time series box',
    'chroniquesBox(%station%)'                => "Time series in station “\u{a0}%station%\u{a0}”",
    'close'                                   => 'Close',
    'dataset'                                 => 'Dataset',
    'contactHelp'                             => 'Help',
    'ContinueBox(%station%)'                  => "Continuous and calculated time series in station “\u{a0}%station%\u{a0}”",
    'cumulative'                              => 'Cumulative',
    'cumulRefHour'                            => 'Start time of accumulations (in the selected time zone)',
    'DiscontinueBox(%station%)'               => "Discontinuous time series in station “\u{a0}%station%\u{a0}”",
    'observatoryWebsite'                      => 'Observatory website',
    'complexViewer'                           => 'Display several time series',
    'TextLinkToCV'                            => 'Display several time series on the same page',
    'date(UTC)'                               => 'UTC Date',
    'date.firstMeasure'                       => 'Date of the first data',
    'date.lastMeasure'                        => 'Date of the last data',
    'date.selectFirst'                        => 'Select the minimum date of all listed time series',
    'date.selectLast'                         => 'Select the maximum date of all listed time series',
    'date.selectFirst_empty'                  => 'Select the minimum date of the time series',
    'date.selectLast_empty'                   => 'Select the maximum date of the time series',
    'displayData'                             => 'Display data',
    'displayOnlyInPeriod'                     => 'Display only time series that have data:',
    'selectStartEndDates'                     => 'Select the start date and end date',
    'doNotSelect'                             => 'Do not select',
    'downloadedRangeInTimezone'               => 'Period in this time zone:',
    'editChronique'                           => 'Edit this time series',
    'editDataset'                             => 'Edit this dataset',
    'editObservatoire'                        => 'Edit this observatory',
    'editStation'                             => 'Edit this station',
    'empty'                                   => 'N.A.',
    'envoialljson'                            => 'Send all data to Theia/OZCAR',
    'end'                                     => 'End',
    'enSavoirPlus'                            => 'Go to the observatory',
    'errors'                                  => 'Errors',
    'errorsMayComeFromEncoding'               => 'Some errors may occur when the uploaded file contains special characters (e.g. µ).
                                      In such case please make sure this file is UTF-8 encoded.',
    'existing'                                => 'Existing',
    'existingMeasureTime'                     => 'from a data point',
    'export'                                  => 'Download',
    'exporter'                                => 'Download',
    'exportType'                              => 'Download type (variable or regular time step)',
    'exportTypeShort'                         => 'Download type',
    'fillings'                                => 'Fillings',
    'fillingRate'                             => 'Data completeness',
    'from'                                    => 'from',
    'gaps'                                    => 'Gaps',
    'home'                                    => 'Home',
    'home.alt'                                => 'Irstea',
    'home.choice'                             => 'Choose your observatory',
    'home.title'                              => 'Base de Données des Observatoires en Hydrologie',
    'hour(s)(utc)'                            => 'hour(s) [UTC]',
    'IAgreeWith'                              => 'I agree with',
    'identical'                               => 'Identical',
    'identification'                          => 'Specifications',
    'ignoreColumn'                            => 'Ignore this column',
    'illustration'                            => 'Illustration photograph',
    'photo.previous'                          => 'Previous photograph',
    'photo.next'                              => 'Next photograph',
    'import'                                  => 'Upload',
    'import(the)'                             => 'the upload',
    'information'                             => 'Information',
    'instantaneous'                           => 'Instantaneous',
    'loading'                                 => 'Loading',
    'maximum.small'                           => 'Max.',
    'mean'                                    => 'Mean',
    'measures.table'                          => 'Table',
    'measures.viewer'                         => 'Viewer',
    'measuresNumber'                          => 'Data',
    'checkpoints'                             => 'Checkpoints',
    'minimum.small'                           => 'Min.',
    'minutes'                                 => 'minutes',
    'no'                                      => 'No',
    'noDescription'                           => 'No description available',
    'noGenalogy'                              => 'No genealogy available',
    'none'                                    => 'N.A.',
    'noneSmall'                               => '-',
    'noOne'                                   => 'No one',
    'none'                                    => 'None',
    'noboby'                                  => 'N.A.',
    'noneFeminine'                            => 'None',
    'notActive'                               => 'inactive',
    'or'                                      => 'or',
    'overlap'                                 => 'Overlap',
    'parametersStudied'                       => 'Parameters',
    'cite.observatoryTitle'                   => 'Cite this observatory',
    'cite.datasetTitle'                       => 'Cite this dataset',
    'cite.partOf'                             => 'Part of:',
    'cite.otherDois'                          => 'Data papers and other DOIs of the observatory',
    'managers'                                => 'Managers',
    'managers.login(%link%)'                  => '<a href="%link%">Log in</a> to see their address.',
    'partners'                                => 'Partners',
    'cgu'                                     => 'Terms of use',
    'period'                                  => 'Period',
    'presentation'                            => 'Presentation',
    'reset'                                   => 'Reset',
    'restart'                                 => 'Restart',
    'roundTime'                               => 'from a round hour',
    'searchPeriod'                            => 'Search period',
    'startInterpAt'                           => 'Start interpolation',
    'submit'                                  => 'Submit',
    'survolez'                                => 'Hover the name of the desired observatory',
    'step'                                    => 'Time step',
    'TermsOfUses'                             => 'Terms of use',
    'TermsOfUses.none'                        => 'No terms of use are defined.',
    'TermsOfUses(the)'                        => 'the terms of use',
    'to'                                      => 'to',
    'toLearnMore'                             => 'To learn more',
    'moreAboutDoi'                            => 'More about this DOI',
    'type'                                    => 'Type',
    'UTC'                                     => 'UTC',
    'UTC(in)'                                 => 'in UTC',
    'validate'                                => 'Validate',
    'validateurJSON'                          => 'Dataset validation for Theia/OZCAR',
    'viewer'                                  => 'Viewer',
    'viewChronique'                           => 'Show this time series',
    'viewDataset'                             => 'Show this dataset',
    'viewStation'                             => 'Show this station',
    'viewObservatoire'                        => 'Show this observatory',
    'yes'                                     => 'Yes',
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

$legal = [
    'footer.help'          => 'Help and contact',
    'footer.legal'         => 'Legal notice',
    'footer.accessibility' => 'Accessibility: not compliant',
    'footer.sourceCode'    => 'Source code (AGPL-3.0)',
];

$map = [
    'map.title'           => 'Map of the stations',
    'map.seeStation'      => 'See the station',
    'map.withoutPosition' => 'Stations without a position, missing from the map: %count%.',
    'map.zoomHint'        => 'Ctrl + wheel, or pinch, to zoom',
    'map.onMap'           => '{0}No station placed on the map|{1}One station on the map|]1,Inf[%count% stations on the map',
    'map.sites'           => 'Sites:',
    'map.observatories'   => 'Observatories:',
    'map.observatoryPage' => 'Observatory page: %name%',
    'map.siteSearch'      => 'Data of the site %name%',
    'readMore'            => 'Read more',
    'readLess'            => 'Show less',
    'overview.title'      => 'The whole time series',
    'overview.hint'       => 'Drag the window of the band, or its edges · Ctrl + wheel on the chart: zoom · double-click: back to the initial zoom',
];

$meta = [
    // The description of a page, for search engines and link previews (Lou, 2026-12-07)
    'meta.portal'                                          => 'The Hydrology Observatory Database provides as open data the measurements of long-term French research observatories: rainfall, river flows, groundwater, sediments, water quality.',
    'meta.station(%observatoire%,%station%,%parametres%)'  => '%observatoire%, station %station%. Its time series on BDOH: %parametres%.',
    'meta.stationEmpty(%observatoire%,%station%)'          => '%observatoire%, station %station%, on BDOH.',
    'meta.chronique(%observatoire%,%station%,%chronique%)' => '%observatoire%, station %station%. %chronique%, on BDOH.',
    'meta.unit(%unite%)'                                   => 'in %unite%',
    'meta.year(%year%)'                                    => 'in %year%',
    'meta.years(%first%,%last%)'                           => 'from %first% to %last%',
];

return array_merge($errors, $observatoire, $dates, $various, $legal, $map, $meta);
