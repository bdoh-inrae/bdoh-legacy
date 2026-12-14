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
            'note'        => 'A sign-in link and code arrive by e-mail. Your organisation and your category are used for the managers\' statistics (<a href="%legal%">personal data</a>).',
            'submit'      => 'Register',
            'info'        => [
                'isTheFirstStep' => 'The account you are creating will be valid for the whole BDOH application. Open data can be downloaded without an account. Restricted-access time series are reserved for the members of their observatory: if you are a member, you will request access, once signed in, with the access request form of the observatory, or from one of its managers.',
                'yourIdentifier' => 'The <b>e-mail address</b> will be your <u>login</u>: you will sign in with a link and a code sent to this address, without a password.',
                'personalData'   => "Personal data: INRAE (147 rue de l'Université, 75338 Paris Cedex 07, France) processes the information of your account to make it work: signing in, your favourites, the link to your downloads, and your access requests, which the managers of the observatory concerned receive. Your organisation and your category are also used for the statistics these managers see. You may access this information, have it corrected or erased, and object to its processing, as provided by Regulation (EU) 2016/679 and the French law “Informatique et Libertés”. Write to bdoh.support@listes.inrae.fr, or to the data protection officer of INRAE, cil-dpo@inrae.fr. You may also lodge a complaint with the CNIL (www.cnil.fr).",
            ],
        ],
        'edit'                         => [
            'title'                 => 'Modify my BDOH account',
            'submit'                => 'Save the changes',
            'isCompleted'           => 'Your BDOH account has been updated.',
            'emailChanged'          => 'Your new address is saved.',
            'emailTaken'            => 'This address already belongs to another account: yours has not changed.',
            'info'                  => [
                'changeEmail' => 'A new address receives a link and a code: it replaces the old one only once confirmed, without signing you out.',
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
                'confirm'      => 'To confirm your address and sign in, open this link in the browser where you created the account:',
                'code'         => 'Or type this code in the BDOH page waiting for it:',
                'confirmLater(%minutes%)' => 'The link and the code are valid for %minutes% minutes, once only. After that, sign in from the BDOH sign-in page.',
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
            'info'          => 'Enter the e-mail address of your account: BDOH sends a sign-in link and code to it. There is no password.',
            'username'      => 'Professional e-mail address',
            'connectTo'     => 'Get a link and a code',
            'noAccount'     => 'No account yet?',
            'createAccount' => 'Register',
            'hiddenObservatoire' => "This observatory's pages are currently reserved for its members: log in to access them.",
        ],
        'login_check'     => [
            'info(%email%)' => "You are about to sign in to BDOH with the account “\u{a0}%email%\u{a0}”.",
            'submit'        => 'Sign in',
        ],
        'login_link'      => [
            'invalidForm'   => 'The form has expired: please ask for a new code.',
            'mail'          => [
                'title'  => 'BDOH: your sign-in link and code',
                'hello'  => 'Hello',
                'body'   => 'To sign in to BDOH, open this link in the browser where you asked for it:',
                'code'   => 'Or type this code in the BDOH page waiting for it:',
                'validity(%minutes%)' => 'The link and the code are valid for %minutes% minutes, once only. Do not give this code to anyone.',
                'notYou' => 'If you did not ask for anything, ignore this message: without this link or this code, nobody can sign in to your account.',
                'emailTitle'  => 'BDOH: confirm your new address',
                'emailBody'   => 'To confirm this new address for your BDOH account, open this link in the browser where you entered it:',
                'emailNotYou' => 'If you did not ask for anything, ignore this message: without this link or this code, no account takes this address.',
                'footer' => 'This e-mail is generated automatically, please do not reply.',
            ],
        ],
        // Signing in with the link or the code of a request (Security/EmailLogin.php, 2026-12-14)
        'login_code'      => [
            'title'     => [
                'login'  => 'Sign in to BDOH',
                'signup' => 'Confirm your address',
                'email'  => 'Confirm your new address',
            ],
            'sent'      => [
                'login'  => 'If a BDOH account exists for %email%, a sign-in link and code have just been sent to it.',
                'signup' => 'Your account is created. To confirm your address, a link and a code have just been sent to %email%.',
                'email'  => 'To confirm your new address, a link and a code have just been sent to %email%.',
            ],
            'howTo'     => 'Open the link of the e-mail in this browser: this page will go on by itself. On another device, type here the code of the same e-mail.',
            'label'     => 'Code received by e-mail',
            'submit'    => 'Confirm',
            'validity(%minutes%)' => 'The link and the code are valid for %minutes% minutes.',
            'resend'    => 'Send a new code',
            'again'     => 'Change address',
            'wrong'     => '{1}This code is not the right one: one try left.|]1,Inf[This code is not the right one: %count% tries left.',
            'exhausted' => 'Too many tries for this code: ask for a new one.',
            'expired'   => 'The link and the code have expired: ask for new ones.',
            'none'      => 'No sign-in is waiting for a code in this browser: ask for a new code.',
            'elsewhere' => [
                'title'          => 'This link does not open here',
                'text(%minutes%)' => 'A sign-in link is only valid in the browser where the sign-in was asked for, for %minutes% minutes and once only. Go back to the page where you asked for it, and type there the code of the same e-mail. Or sign in in this browser.',
                'here'           => 'Sign in in this browser',
            ],
            'done'      => [
                'title'    => 'Signed in',
                'text'     => 'The page where you asked to sign in has gone on by itself, if it is still open: you can close this tab.',
                'emailTitle' => 'Address confirmed',
                'emailText'  => 'Your new address is saved. Your account page has gone on by itself, if it is still open: you can close this tab.',
                'continue' => 'Go on here',
            ],
        ],
        'tooManyRequests' => 'Too many requests in a short time: please try again in a few minutes.',
    ],
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

return array_merge($entities, $fields, $user, $besoin, $various);
