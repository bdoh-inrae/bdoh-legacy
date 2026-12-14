<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Security;

use Doctrine\ORM\EntityManagerInterface;
use Irstea\BdohBundle\Mailer\DeferredMailer;
use Irstea\BdohDataBundle\Entity\Observatoire;
use Irstea\BdohLoggerBundle\Logger\BdohLogger;
use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Symfony\Component\Mime\Email;
use Symfony\Contracts\Translation\TranslatorInterface;
use Twig\Environment;

/**
 * La création d'un compte, par la page d'inscription (UtilisateurController::newAction) ou par la page d'attente d'un
 * export (ExportController::accountAction, dev/plans/2026-12-03_account-invitation.md) : le compte en attente de
 * confirmation, la demande de connexion de ce navigateur, le courriel de bienvenue qui porte son lien et son code
 * (EmailLogin), la ligne de l'historique.
 */
class AccountCreator
{
    public function __construct(
        private EntityManagerInterface $em,
        private DeferredMailer $mailer,
        private EmailLogin $emailLogin,
        private LoginMailer $loginMailer,
        private Environment $twig,
        private TranslatorInterface $translator,
        private BdohLogger $logger
    ) {
    }

    /**
     * @param ?Observatoire $observatoire celui de la ligne d'historique, que comptent ses statistiques
     * @param ?string       $exportLink   la page d'un export fait juste avant, que le courriel redonne
     * @param ?string       $returnTo     la page où revenir une fois l'adresse confirmée (ReturnPath)
     */
    public function create(Utilisateur $user, ?Observatoire $observatoire, ?string $exportLink = null, ?string $returnTo = null): void
    {
        // Pas de mot de passe : on se connecte par un lien (la colonne n'accepte pas NULL)
        $user->setPassword('');
        $user->setSalt('');
        // En attente de la confirmation de l'adresse, que donne la première connexion
        $user->setConfirmationToken(Utilisateur::AWAITING_CONFIRMATION);

        $this->em->persist($user);
        $this->em->flush();

        // Le courriel de bienvenue porte le lien et le code de la première connexion, qui confirme l'adresse, dans ce
        // navigateur (EmailLogin). Aucun courriel aux gestionnaires (Lou, 2026-11-12) : la demande d'accès les prévient.
        [$token, $code] = $this->emailLogin->start($user, $user->getEmail(), 'signup', ReturnPath::clean($returnTo));
        $this->mailer->send(
            (new Email())
                ->subject($this->translator->trans('security.utilisateur.newMailUtilisateur.title'))
                ->from('bdoh@inrae.fr')
                ->to($user->getEmail())
                ->html($this->twig->render('@IrsteaBdohSecurity/Utilisateur/mailNewUtilisateur.txt.twig', [
                    'user'       => $user,
                    'loginLink'  => $this->loginMailer->link($token),
                    'code'       => EmailLogin::display($code),
                    'minutes'    => intdiv(EmailLogin::LIFETIME, 60),
                    'exportLink' => $exportLink,
                ]))
        );

        $this->logger->createHistoriqueAdministrationUtilisateur(
            $user,
            new \DateTime(),
            $observatoire,
            'historique.actions.UtilisateurCreate',
            $user
        );
    }
}
