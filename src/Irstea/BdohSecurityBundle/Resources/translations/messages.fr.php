<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

$entities = require 'entitiesSingulars.fr.php';
$fields = require 'fields.fr.php';

/*************************************************
 * CREATION AND EDITION OF A USER
 ************************************************/

$user = [
    'security.utilisateur' => [
        'create'                       => [
            'title'       => 'Créer un compte sur BDOH',
            // Sous le formulaire d'inscription, sur sa page et sur la page d'attente d'un export (2026-12-03)
            'note'        => 'Un lien et un code de connexion arrivent par e-mail. Votre organisme et votre catégorie servent aux statistiques des gestionnaires (<a href="%legal%">données personnelles</a>).',
            'submit'      => 'Créer le compte',
            'info'        => [
                'isTheFirstStep' => "Le compte que vous allez créer sera valable sur toute l'application BDOH. Les données ouvertes se téléchargent sans compte. Les chroniques en accès restreint sont réservées aux membres de leur observatoire : si vous en êtes membre, vous en demanderez l'accès, une fois connecté, par le formulaire de demande d'accès de l'observatoire, ou auprès d'un de ses gestionnaires.",
                'yourIdentifier' => "L'<b>adresse e-mail</b> sera votre <u>identifiant de connexion</u> : vous vous connecterez par un lien et un code envoyés à cette adresse, sans mot de passe.",
                'personalData'   => "Données personnelles : INRAE (147 rue de l'Université, 75338 Paris Cedex 07) traite les informations de votre compte pour le faire fonctionner : la connexion, vos favoris, le lien de vos exports, et vos demandes d'accès, que reçoivent les gestionnaires de l'observatoire concerné. Votre organisme et votre catégorie servent aussi aux statistiques que voient ces gestionnaires. Vous pouvez accéder à ces informations, les faire rectifier ou effacer, et vous opposer à leur traitement, comme le prévoient le règlement (UE) 2016/679 et la loi Informatique et Libertés. Écrivez à bdoh.support@listes.inrae.fr, ou à la déléguée à la protection des données d'INRAE, cil-dpo@inrae.fr. Vous pouvez aussi saisir la CNIL (www.cnil.fr).",
            ],
        ],
        'edit'                         => [
            'title'                 => 'Modifier mon compte BDOH',
            'submit'                => 'Enregistrer les modifications',
            'isCompleted'           => 'Votre compte BDOH a été mis à jour.',
            // Une nouvelle adresse ne s'écrit qu'une fois confirmée (Lou, 2026-12-14 ; EmailLoginAuthenticator)
            'emailChanged'          => 'Votre nouvelle adresse est enregistrée.',
            'emailTaken'            => "Cette adresse est déjà celle d'un autre compte : la vôtre n'a pas changé.",
            'info'                  => [
                'changeEmail' => "Une nouvelle adresse reçoit un lien et un code : elle ne remplace l'ancienne qu'une fois confirmée, sans vous déconnecter.",
            ],
        ],
        'right'                        => [
            'title'       => 'Gestion des droits : attribution des rôles',
            'role'        => 'Attribution des rôles',
            'submit'      => "Modifier les rôles de l'utilisateur",
            'isCompleted' => "Les rôles de l'utilisateur ont été mis à jour.",
        ],
        'all'                          => [
            'title'                        => "Gestion des droits : choix d'un utilisateur",
            'action'                       => 'Modifier ses rôles',
            'besoin'                       => 'Besoin',
            'gestionnaireObservatoires'    => 'Gestionnaire de TOUS les observatoires',
            'gestionnaireObservatoire'     => "Gestionnaire de l'observatoire",
            'gestionnaireSite'             => 'Gestionnaire de site',
            'contributeurSite'             => 'Contributeur',
            'utilisateurDeConfiance'       => 'Utilisateur de confiance',
            'utilisateurChronique'         => 'Utilisateur de chronique',
            'OfObservatory(%observatory%)' => "De l'observatoire %observatory%",
            'OtherUsers'                   => 'Les autres',
        ],
        'loginInfo'                    => 'Informations de connexion',
        'personalInfo'                 => 'Informations personnelles',
        'newRightMail'                 => [
            'body'  => [
                'hello'    => 'Bonjour',
                'part1'    => ',


Vous recevez cet e-mail car de nouveaux droits vous ont été attribués sur BDOH.',
                'part2'    => "Vous pouvez accéder à l'application depuis l'adresse suivante :",
                'youAre1'  => 'Vous êtes désormais : ',
                'youAre2'  => ', vous êtes désormais : ',
            ],
            'title' => ' BDOH : Nouveaux droits',
        ],
        'newMailUtilisateur'           => [
            'body'  => [
                'hello'        => 'Bonjour',
                'step1'        => "Vous avez créé un compte sur BDOH. Il est valable pour toute l'application.",
                'confirm'      => 'Pour confirmer votre adresse et vous connecter, ouvrez ce lien dans le navigateur où vous avez créé le compte :',
                'code'         => "Ou tapez ce code dans la page de BDOH qui l'attend :",
                'confirmLater(%minutes%)' => 'Le lien et le code valent %minutes% minutes, une seule fois. Passé ce délai, connectez-vous depuis la page de connexion de BDOH.',
                'export(%days%)' => "Votre export vous attend aussi à cette adresse, avec son lien gardé %days% jours :",
                'portal'       => "Choisissez votre observatoire sur l'accueil de BDOH : vous y trouverez sa demande d'accès et ses gestionnaires",
                // Sans chronique réservée dans l'observatoire, le courriel ne dit que ceci (Lou, 2026-11-19)
                'openOnly'     => 'Les données ouvertes se téléchargent sans compte.',
                'step2'        => "Les données ouvertes se téléchargent sans compte. Les chroniques en accès restreint sont réservées aux membres de leur observatoire : si vous en êtes membre, vous en demanderez l'accès, une fois connecté, par le formulaire de demande d'accès de l'observatoire, ou auprès d'un de ses gestionnaires :",
                'step3'        => "INRAE (147 rue de l'Université, 75338 Paris Cedex 07) traite les informations de votre compte pour le faire fonctionner : la connexion, vos favoris, le lien de vos exports, et vos demandes d'accès, que reçoivent les gestionnaires de l'observatoire concerné. Votre organisme et votre catégorie servent aussi aux statistiques que voient ces gestionnaires. Vous pouvez accéder à ces informations, les faire rectifier ou effacer, et vous opposer à leur traitement, comme le prévoient le règlement (UE) 2016/679 et la loi Informatique et Libertés.",
                'step4'        => "Écrivez à bdoh.support@listes.inrae.fr, ou à la déléguée à la protection des données d'INRAE, cil-dpo@inrae.fr. Vous pouvez aussi saisir la CNIL (www.cnil.fr).",
            ],
            'title' => 'Bienvenue sur BDOH',
        ],
        'newNeedMail'                  => [
            'body'  => "a exprimé une nouvelle demande d'accès aux données de votre observatoire sur BDOH.

Vous pouvez lui attribuer un rôle sur votre observatoire depuis la page suivante :",
            'title' => 'BDOH : nouveau besoin',
        ],
        'mailFooter'                   => 'Vous recevez cet e-mail parce que vous possédez le droit de valider les utilisateurs pour votre observatoire.

Cet e-mail est généré automatiquement, merci de ne pas y répondre.',
        'gestionnaireDesObservatoires' => 'Gestionnaire de TOUS les observatoires',
        'gestionnaireObservatoire'     => "Gestionnaire de l'observatoire",
        'utilisateurObservatoire'      => "Utilisateur de confiance sur l'observatoire",
        'gestionnaireSite'             => "Gestionnaire d'un ou plusieurs sites expérimentaux",
        'contributeurSite'             => 'Contributeur sur un ou plusieurs sites expérimentaux',
        'utilisateurChronique'         => 'Utilisateur limité à une ou plusieurs chroniques',
        'gestion'                      => 'Gestion des droits',
        'creation'                     => 'Nouvel utilisateur',
        'aboutTheObservatory'          => "Pour l'observatoire",
        'validityDate'                 => "Ces droits sont valables jusqu'au :",
        'noValidityDate'               => 'pas de date de fin de validité',
    ],
];

/*************************************************
 * CREATION OF A 'BESOIN'
 ************************************************/

$besoin = [
    'security.besoin' => [
        'create'                => [
            'title'       => "Demande d'accès aux chroniques réservées à l'observatoire",
            'submit'      => 'Envoyer la demande',
            'isCompleted' => "Votre demande d'accès a bien été enregistrée, un administrateur va y répondre.",
            'info'        => [
            ],
        ],
        // Les chroniques en accès restreint ne se demandent pas : elles sont réservées aux membres de l'observatoire
        // (Lou, 2026-11-16 ; dev/decisions.md, « Ouverture des données »)
        'members'               => "Les chroniques en accès restreint (cadenas) sont réservées aux membres de l'observatoire, pour son travail interne : cette demande est la leur. BDOH n'en assure pas la diffusion : si vous n'êtes pas membre de l'observatoire, adressez-vous aux partenaires qui la portent.",
        'open'                  => 'Les chroniques ouvertes se téléchargent sans compte ni demande.',
        'scope(%observatoire%)' => "Cette demande <u>ne concernera que</u> l'observatoire <b>«\u{a0}%observatoire%\u{a0}»</b>.",
    ],
];

/*************************************************
 * VARIOUS MESSAGES
 ************************************************/

$various = [
    'contactGestionnaire'       => 'Pour contacter un gestionnaire de cet observatoire adressez-vous à :',

    // Les favoris d'un compte et leurs étiquettes (dev/plans/2026-11-12_favorites.md)
    'favorite' => [
        'menu'      => 'Mes favoris',
        'title'     => 'Mes favoris',
        'add'       => 'Ajouter aux favoris',
        'remove'    => 'Retirer des favoris',
        'intro'     => "Vos chroniques marquées d'une étoile, par observatoire. Sélectionnez-en plusieurs pour les exporter ensemble, vous recevrez un lien par courriel pour chaque observatoire.",
        'empty'     => "Aucun favori pour l'instant : l'étoile d'une chronique, sur sa page ou dans les listes, l'ajoute ici.",
        'checkAll'  => 'Tout cocher',
        'export'    => 'Exporter la sélection',
        'labels'    => [
            'title'  => 'Étiquettes',
            'hint'   => 'Cliquez sur une étiquette pour sélectionner ses chroniques.',
            'none'   => "Aucune étiquette. Pour regrouper des favoris, sélectionnez-les et donnez un nom à l'étiquette.",
            'name'   => 'Étiquette',
            'add'    => "Ajouter l'étiquette à la sélection",
            'remove' => "Retirer l'étiquette de la sélection",
        ],
        'removeChecked' => 'Retirer la sélection des favoris',
        'done'      => [
            'labelAdded(%label%)'   => "Étiquette «\u{a0}%label%\u{a0}» ajoutée à la sélection.",
            'labelRemoved(%label%)' => "Étiquette «\u{a0}%label%\u{a0}» retirée de la sélection.",
            'removed'               => '{1}Un favori retiré.|]1,Inf[%count% favoris retirés.',
        ],
        'error'     => [
            'nothingChecked' => "Cochez d'abord des favoris.",
            'noLabel'        => "Donnez un nom à l'étiquette.",
            'invalidForm'    => 'Le formulaire a expiré : recommencez.',
        ],
        'exportModal' => [
            'notAllowed'   => "Réservées aux membres de leur observatoire, ces chroniques ne s'exportent pas sans droit :",
            'askAccess'    => "Membre de l'observatoire ? Demander l'accès",
            'withoutMeasures' => "Ces chroniques n'ont aucune mesure :",
            'nothing'      => 'Aucune des chroniques cochées ne peut être exportée.',
        ],
    ],

    'security' => [
        'login_form'      => [
            'connection'    => 'Connexion',
            'title'         => 'Connexion à BDOH',
            'info'          => "Saisissez l'adresse e-mail de votre compte : BDOH vous y envoie un lien et un code de connexion. Il n'y a pas de mot de passe.",
            'username'      => 'Adresse e-mail professionnelle',
            'connectTo'     => 'Recevoir un lien et un code',
            'noAccount'     => 'Pas encore de compte ?',
            'createAccount' => 'Créer un compte',
            'hiddenObservatoire' => "Les pages de cet observatoire sont réservées pour l'instant à ses membres : connectez-vous pour y accéder.",
        ],
        'login_check'     => [
            'info(%email%)' => "Vous allez vous connecter à BDOH avec le compte «\u{a0}%email%\u{a0}».",
            'submit'        => 'Se connecter',
        ],
        'login_link'      => [
            'invalidForm'   => 'Le formulaire a expiré : demandez un nouveau code.',
            'mail'          => [
                'title'  => 'BDOH : votre lien et votre code de connexion',
                'hello'  => 'Bonjour',
                'body'   => "Pour vous connecter à BDOH, ouvrez ce lien dans le navigateur où vous l'avez demandé :",
                'code'   => "Ou tapez ce code dans la page de BDOH qui l'attend :",
                'validity(%minutes%)' => 'Le lien et le code valent %minutes% minutes, une seule fois. Ne communiquez ce code à personne.',
                'notYou' => "Si vous n'avez rien demandé, ignorez ce message : sans ce lien ni ce code, personne ne peut se connecter à votre compte.",
                // Une adresse changée, que ce courriel confirme (LoginMailer)
                'emailTitle'  => 'BDOH : confirmez votre nouvelle adresse',
                'emailBody'   => "Pour confirmer cette nouvelle adresse pour votre compte BDOH, ouvrez ce lien dans le navigateur où vous l'avez saisie :",
                'emailNotYou' => "Si vous n'avez rien demandé, ignorez ce message : sans ce lien ni ce code, aucun compte ne prend cette adresse.",
                'footer' => 'Cet e-mail est généré automatiquement, merci de ne pas y répondre.',
            ],
        ],
        // La connexion par le lien ou le code d'une demande (Security/EmailLogin.php, 2026-12-14)
        'login_code'      => [
            'title'     => [
                'login'  => 'Connexion à BDOH',
                'signup' => 'Confirmez votre adresse',
                'email'  => 'Confirmez votre nouvelle adresse',
            ],
            'sent'      => [
                'login'  => "Si un compte BDOH existe pour l'adresse %email%, un lien et un code de connexion viennent d'y être envoyés.",
                'signup' => "Votre compte est créé. Pour confirmer votre adresse, un lien et un code viennent d'être envoyés à %email%.",
                'email'  => "Pour confirmer votre nouvelle adresse, un lien et un code viennent d'être envoyés à %email%.",
            ],
            'howTo'     => "Ouvrez le lien du courriel dans ce navigateur : cette page continuera d'elle-même. Sur un autre appareil, tapez ici le code du même courriel.",
            'label'     => 'Code reçu par e-mail',
            'submit'    => 'Valider',
            'validity(%minutes%)' => 'Le lien et le code valent %minutes% minutes.',
            'resend'    => 'Renvoyer un code',
            'again'     => "Changer d'adresse",
            'wrong'     => "{1}Ce code n'est pas le bon : il reste un essai.|]1,Inf[Ce code n'est pas le bon : il reste %count% essais.",
            'exhausted' => "Trop d'essais pour ce code : demandez-en un nouveau.",
            'expired'   => 'Le lien et le code ont expiré : demandez-en de nouveaux.',
            'none'      => "Aucune connexion n'attend de code dans ce navigateur : demandez un nouveau code.",
            'elsewhere' => [
                'title'          => "Ce lien ne s'ouvre pas ici",
                'text(%minutes%)' => "Un lien de connexion ne vaut que dans le navigateur où la connexion a été demandée, pendant %minutes% minutes et une seule fois. Revenez à la page où vous l'avez demandée, et tapez-y le code du même courriel. Ou connectez-vous dans ce navigateur.",
                'here'           => 'Se connecter dans ce navigateur',
            ],
            'done'      => [
                'title'    => 'Connexion réussie',
                'text'     => "La page où vous avez demandé la connexion a continué d'elle-même, si elle est encore ouverte : vous pouvez fermer cet onglet.",
                'emailTitle' => 'Adresse confirmée',
                'emailText'  => "Votre nouvelle adresse est enregistrée. La page de votre compte a continué d'elle-même, si elle est encore ouverte : vous pouvez fermer cet onglet.",
                'continue' => 'Continuer ici',
            ],
        ],
        'tooManyRequests' => 'Trop de demandes en peu de temps : réessayez dans quelques minutes.',
    ],
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

return array_merge($entities, $fields, $user, $besoin, $various);
