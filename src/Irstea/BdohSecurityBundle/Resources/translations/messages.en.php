<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

$entities = require 'entitiesSingulars.en.php';
$fields = require 'fields.en.php';

/*************************************************
 * CREATION AND EDITION OF A USER
 ************************************************/

$user = [
    'security.utilisateur' => [
        'create'                       => [
            'title'       => 'Register on BDOH',
            // Under the sign-up form, on its page and on the waiting page of a download (2026-12-03)
            'note'        => 'The login link arrives by e-mail. Your organisation and your category are used for the managers\' statistics (<a href="%legal%">personal data</a>).',
            'submit'      => 'Register',
            'isCompleted' => 'Your BDOH account has been created. An e-mail has just been sent to you: follow its link to confirm your address and sign in.',
            'info'        => [
                'isTheFirstStep' => 'The account you are creating will be valid for the whole BDOH application. Open data can be downloaded without an account. Restricted-access time series are reserved for the members of their observatory: if you are a member, you will request access, once signed in, with the access request form of the observatory, or from one of its managers.',
                'yourIdentifier' => 'The <b>e-mail address</b> will be your <u>login</u>: you will sign in with a link sent to this address, without a password.',
                'personalData'   => "Personal data: INRAE (147 rue de l'Université, 75338 Paris Cedex 07, France) processes the information of your account to make it work: signing in, your favourites, the link to your downloads, and your access requests, which the managers of the observatory concerned receive. Your organisation and your category are also used for the statistics these managers see. You may access this information, have it corrected or erased, and object to its processing, as provided by Regulation (EU) 2016/679 and the French law “Informatique et Libertés”. Write to bdoh.support@listes.inrae.fr, or to the data protection officer of INRAE, cil-dpo@inrae.fr. You may also lodge a complaint with the CNIL (www.cnil.fr).",
            ],
        ],
        'edit'                         => [
            'title'                 => 'Modify my BDOH account',
            'submit'                => 'Save the changes',
            'isCompleted'           => 'Your BDOH account has been updated.',
            'emailChanged(%email%)' => "Your address has changed: confirm it with the sign-in link just sent to “\u{a0}%email%\u{a0}”.",
            'info'                  => [
                'changeEmail' => 'Changing your e-mail address signs you out: you will sign in again with a link sent to the new address.',
            ],
        ],
        'right'                        => [
            'title'       => 'Rights management: roles assignment',
            'role'        => 'Roles assignment',
            'submit'      => "Change user's roles",
            'isCompleted' => "The user's roles have been updated.",
        ],
        'all'                          => [
            'title'                        => 'Rights management: user selection',
            'action'                       => 'Change their roles',
            'besoin'                       => 'Need',
            'gestionnaireObservatoires'    => 'Manager of ALL the observatories',
            'gestionnaireObservatoire'     => 'Manager of the observatory',
            'gestionnaireSite'             => 'Site manager',
            'contributeurSite'             => 'Contributor',
            'utilisateurDeConfiance'       => 'Trusted user',
            'utilisateurChronique'         => 'User of time series',
            'OfObservatory(%observatory%)' => 'In observatory %observatory%',
            'OtherUsers'                   => 'Other users',
        ],
        'loginInfo'                    => 'Login information',
        'personalInfo'                 => 'Personal information',
        'newRightMail'                 => [
            'body'  => [
                'hello'    => 'Hello',
                'part1'    => ',


You receive this e-mail because new rights have been assigned to you on BDOH.',
                'part2'    => 'You can access the application with the following link:',
                'youAre1'  => 'You are now: ',
                'youAre2'  => ', you are now: ',
            ],
            'title' => ' BDOH: New rights',
        ],
        'newMailUtilisateur'           => [
            'body'  => [
                'hello'        => 'Hello',
                'step1'        => 'You have created an account on BDOH. It is valid for the whole application.',
                'confirm'      => 'To confirm your address and sign in, follow this link, valid for 15 minutes and once only:',
                'confirmLater' => 'After that, ask for a new link from the BDOH sign-in page.',
                'export(%days%)' => 'Your download is also waiting for you at this address, its link kept %days% days:',
                'portal'       => "Choose your observatory on the BDOH home page: you will find its access request and its managers there",
                // Without reserved time series in the observatory, the email only says this (Lou, 2026-11-19)
                'openOnly'     => 'Open data can be downloaded without an account.',
                'step2'        => 'Open data can be downloaded without an account. Restricted-access time series are reserved for the members of their observatory: if you are a member, you will request access, once signed in, with the access request form of the observatory, or from one of its managers:',
                'step3'        => "INRAE (147 rue de l'Université, 75338 Paris Cedex 07, France) processes the information of your account to make it work: signing in, your favourites, the link to your downloads, and your access requests, which the managers of the observatory concerned receive. Your organisation and your category are also used for the statistics these managers see. You may access this information, have it corrected or erased, and object to its processing, as provided by Regulation (EU) 2016/679 and the French law “Informatique et Libertés”.",
                'step4'        => "Write to bdoh.support@listes.inrae.fr, or to the data protection officer of INRAE, cil-dpo@inrae.fr. You may also lodge a complaint with the CNIL (www.cnil.fr).",
            ],
            'title' => 'Welcome to BDOH',
        ],
        'newNeedMail'                  => [
            'body'  => 'created a new data access request on your observatory on BDOH.

You can assign them a role in your observatory from the following page:',
            'title' => 'BDOH: new need',
        ],
        'mailFooter'                   => 'You receive this e-mail because you have the right to validate users for your observatory.

This e-mail is generated automatically, please do not reply.',
        'gestionnaireDesObservatoires' => 'Manager of ALL the observatories',
        'gestionnaireObservatoire'     => 'Manager of the observatory',
        'utilisateurObservatoire'      => 'Trusted user for the observatory',
        'gestionnaireSite'             => 'Manager of one or more experimental sites',
        'contributeurSite'             => 'Contributor of one or more experimental sites',
        'utilisateurChronique'         => 'User limited to one or more time series',
        'gestion'                      => 'Rights management',
        'creation'                     => 'New user',
        'aboutTheObservatory'          => 'For the observatory',
        'validityDate'                 => 'These rights are valid until (D-M-Y):',
        'noValidityDate'               => 'no date of end of validity',
    ],
];

/*************************************************
 * CREATION OF A 'BESOIN'
 ************************************************/

$besoin = [
    'security.besoin' => [
        'create'                => [
            'title'       => 'Request for access to the time series reserved for the observatory',
            'submit'      => 'Send the request',
            'isCompleted' => 'Your request for data access has been registered, an administrator will respond.',
            'info'        => [
            ],
        ],
        // Restricted-access time series are not requested by the public: they are reserved for the members of the
        // observatory (Lou, 2026-11-16; dev/decisions.md, « Ouverture des données »)
        'members'               => 'Restricted-access time series (padlock) are reserved for the members of the observatory, for its internal work: this request is theirs. BDOH does not distribute them: if you are not a member of the observatory, please contact the partners who do.',
        'open'                  => 'Open time series can be downloaded without an account or a request.',
        'scope(%observatoire%)' => "This request <u>only applies to</u> the observatory <b>“\u{a0}%observatoire%\u{a0}”</b>.",
    ],
];

/*************************************************
 * VARIOUS MESSAGES
 ************************************************/

$various = [
    'contactGestionnaire'       => 'To contact a manager of this observatory please contact:',

    // A user's favourites and their labels (dev/plans/2026-11-12_favorites.md)
    'favorite' => [
        'menu'      => 'My favourites',
        'title'     => 'My favourites',
        'add'       => 'Add to favourites',
        'remove'    => 'Remove from favourites',
        'intro'     => 'Your starred time series, by observatory. Select several to export them together, and you will receive a link by e-mail for each observatory.',
        'empty'     => 'No favourites yet: the star of a time series, on its page or in the lists, adds it here.',
        'checkAll'  => 'Tick all',
        'export'    => 'Export the selection',
        'labels'    => [
            'title'  => 'Labels',
            'hint'   => 'Click a label to select its time series.',
            'none'   => 'No labels. To group favourites, select them and give the label a name.',
            'name'   => 'Label',
            'add'    => 'Add the label to the selection',
            'remove' => 'Remove the label from the selection',
        ],
        'removeChecked' => 'Remove the selection from favourites',
        'done'      => [
            'labelAdded(%label%)'   => 'Label “%label%” added to the selection.',
            'labelRemoved(%label%)' => 'Label “%label%” removed from the selection.',
            'removed'               => '{1}One favourite removed.|]1,Inf[%count% favourites removed.',
        ],
        'error'     => [
            'nothingChecked' => 'Tick some favourites first.',
            'noLabel'        => 'Give the label a name.',
            'invalidForm'    => 'The form has expired: please try again.',
        ],
        'exportModal' => [
            'notAllowed'   => 'Reserved for the members of their observatory, these time series cannot be exported without a right:',
            'askAccess'    => 'A member of the observatory? Request access',
            'withoutMeasures' => 'These time series have no data:',
            'nothing'      => 'None of the ticked time series can be exported.',
        ],
    ],

    'security' => [
        'login_form'      => [
            'connection'    => 'Sign in',
            'title'         => 'Sign in to BDOH',
            'info'          => 'Enter the e-mail address of your account: BDOH sends a sign-in link to it, valid for 15 minutes. There is no password any more.',
            'username'      => 'Professional e-mail address',
            'connectTo'     => 'Get a sign-in link',
            'noAccount'     => 'No account yet?',
            'createAccount' => 'Register',
            'hiddenObservatoire' => "This observatory's pages are currently reserved for its members: log in to access them.",
        ],
        'login_check'     => [
            'info(%email%)' => "You are about to sign in to BDOH with the account “\u{a0}%email%\u{a0}”.",
            'submit'        => 'Sign in',
        ],
        'login_link'      => [
            'invalidForm'   => 'The form has expired: please ask for your link again.',
            'sent(%email%)' => "If a BDOH account exists for “\u{a0}%email%\u{a0}”, a sign-in link has just been sent to it. It is valid for 15 minutes.",
            'mail'          => [
                'title'  => 'BDOH: your sign-in link',
                'hello'  => 'Hello',
                'body'   => 'To sign in to BDOH, follow this link, valid for 15 minutes and once only:',
                'notYou' => 'If you did not ask for this link, ignore this message: without it, nobody can sign in to your account.',
                'footer' => 'This e-mail is generated automatically, please do not reply.',
            ],
        ],
        'tooManyRequests' => 'Too many requests in a short time: please try again in a few minutes.',
    ],
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

return array_merge($entities, $fields, $user, $besoin, $various);
