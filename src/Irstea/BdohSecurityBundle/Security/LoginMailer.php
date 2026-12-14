<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Security;

use Irstea\BdohBundle\Mailer\DeferredMailer;
use Irstea\BdohBundle\Manager\ObservatoireManagerInterface;
use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Symfony\Component\Mime\Email;
use Symfony\Component\Routing\Generator\UrlGeneratorInterface;
use Symfony\Contracts\Translation\TranslatorInterface;
use Twig\Environment;

/**
 * Le courriel d'une demande de connexion (EmailLogin) : le lien, qui ne vaut que dans le navigateur de la demande, et
 * le code, à taper ailleurs. Le lien mène à la page de l'observatoire courant, ou à celle du portail (AccountRoutes).
 */
class LoginMailer
{
    public function __construct(
        private DeferredMailer $mailer,
        private UrlGeneratorInterface $urlGenerator,
        private ObservatoireManagerInterface $observatoireManager,
        private TranslatorInterface $translator,
        private Environment $twig
    ) {
    }

    public function link(string $token): string
    {
        return $this->urlGenerator->generate(
            AccountRoutes::name('login_link', $this->observatoireManager->getCurrent()),
            ['token' => $token],
            UrlGeneratorInterface::ABSOLUTE_URL
        );
    }

    /** @param ?string $to une autre adresse que celle du compte : la nouvelle, pour une adresse changée */
    public function send(Utilisateur $user, string $token, string $code, ?string $to = null): void
    {
        $this->mailer->send(
            (new Email())
                ->subject($this->translator->trans($to !== null ? 'security.login_link.mail.emailTitle' : 'security.login_link.mail.title'))
                ->from('bdoh@inrae.fr')
                ->to($to ?? $user->getEmail())
                ->text($this->twig->render('@IrsteaBdohSecurity/Security/loginLinkMail.txt.twig', [
                    'user'    => $user,
                    'link'    => $this->link($token),
                    'code'    => EmailLogin::display($code),
                    'minutes' => intdiv(EmailLogin::LIFETIME, 60),
                    'change'  => $to !== null,
                ]))
        );
    }
}
