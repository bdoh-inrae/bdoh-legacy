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
            'note'        => 'Le lien de connexion arrive par e-mail. Votre organisme et votre catégorie servent aux statistiques des gestionnaires (<a href="%legal%">données personnelles</a>).',
            'submit'      => 'Créer le compte',
            'isCompleted' => "Votre compte BDOH a bien été créé. Un e-mail vient de vous être envoyé : suivez le lien qu'il contient pour confirmer votre adresse et vous connecter.",
            'info'        => [
                'isTheFirstStep' => "Le compte que vous allez créer sera valable sur toute l'application BDOH. Les données ouvertes se téléchargent sans compte. Les chroniques en accès restreint sont réservées aux membres de leur observatoire : si vous en êtes membre, vous en demanderez l'accès, une fois connecté, par le formulaire de demande d'accès de l'observatoire, ou auprès d'un de ses gestionnaires.",
                'yourIdentifier' => "L'<b>adresse e-mail</b> sera votre <u>identifiant de connexion</u> : vous vous connecterez par un lien envoyé à cette adresse, sans mot de passe.",
                'personalData'   => "Données personnelles : INRAE (147 rue de l'Université, 75338 Paris Cedex 07) traite les informations de votre compte pour le faire fonctionner : la connexion, vos favoris, le lien de vos exports, et vos demandes d'accès, que reçoivent les gestionnaires de l'observatoire concerné. Votre organisme et votre catégorie servent aussi aux statistiques que voient ces gestionnaires. Vous pouvez accéder à ces informations, les faire rectifier ou effacer, et vous opposer à leur traitement, comme le prévoient le règlement (UE) 2016/679 et la loi Informatique et Libertés. Écrivez à bdoh.support@listes.inrae.fr, ou à la déléguée à la protection des données d'INRAE, cil-dpo@inrae.fr. Vous pouvez aussi saisir la CNIL (www.cnil.fr).",
            ],
        ],
        'edit'                         => [
            'title'                 => 'Modifier mon compte BDOH',
            'submit'                => 'Enregistrer les modifications',
            'isCompleted'           => 'Votre compte BDOH a été mis à jour.',
            'emailChanged(%email%)' => "Votre adresse a changé : confirmez-la par le lien de connexion qui vient d'être envoyé à «\u{a0}%email%\u{a0}».",
            'info'                  => [
                'changeEmail' => "Changer d'adresse e-mail vous déconnecte : vous vous reconnecterez par un lien envoyé à la nouvelle adresse.",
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
                'confirm'      => 'Pour confirmer votre adresse et vous connecter, suivez ce lien, valable 15 minutes et une seule fois :',
                'confirmLater' => 'Passé ce délai, demandez un nouveau lien depuis la page de connexion de BDOH.',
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
            'info'          => "Saisissez l'adresse e-mail de votre compte : BDOH vous y envoie un lien de connexion, valable 15 minutes. Il n'y a plus de mot de passe.",
            'username'      => 'Adresse e-mail professionnelle',
            'connectTo'     => 'Recevoir un lien de connexion',
            'noAccount'     => 'Pas encore de compte ?',
            'createAccount' => 'Créer un compte',
            'hiddenObservatoire' => "Les pages de cet observatoire sont réservées pour l'instant à ses membres : connectez-vous pour y accéder.",
        ],
        'login_check'     => [
            'info(%email%)' => "Vous allez vous connecter à BDOH avec le compte «\u{a0}%email%\u{a0}».",
            'submit'        => 'Se connecter',
        ],
        'login_link'      => [
            'invalidForm'   => 'Le formulaire a expiré : demandez de nouveau votre lien.',
            'sent(%email%)' => "Si un compte BDOH existe pour l'adresse «\u{a0}%email%\u{a0}», un lien de connexion vient d'y être envoyé. Il est valable 15 minutes.",
            'mail'          => [
                'title'  => 'BDOH : votre lien de connexion',
                'hello'  => 'Bonjour',
                'body'   => 'Pour vous connecter à BDOH, suivez ce lien, valable 15 minutes et une seule fois :',
                'notYou' => "Si vous n'avez pas demandé ce lien, ignorez ce message : sans lui, personne ne peut se connecter à votre compte.",
                'footer' => 'Cet e-mail est généré automatiquement, merci de ne pas y répondre.',
            ],
        ],
        'tooManyRequests' => 'Trop de demandes en peu de temps : réessayez dans quelques minutes.',
    ],
];

/*************************************************
 * RETURNED MESSAGES
 ************************************************/

return array_merge($entities, $fields, $user, $besoin, $various);
