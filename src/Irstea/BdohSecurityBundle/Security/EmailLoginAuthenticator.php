<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Security;

use Doctrine\ORM\EntityManagerInterface;
use Irstea\BdohBundle\Manager\ObservatoireManagerInterface;
use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Symfony\Component\HttpFoundation\RedirectResponse;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\RateLimiter\RateLimiterFactoryInterface;
use Symfony\Component\Routing\Generator\UrlGeneratorInterface;
use Symfony\Component\Security\Core\Authentication\Token\TokenInterface;
use Symfony\Component\Security\Core\Exception\AuthenticationException;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;
use Symfony\Component\Security\Csrf\CsrfToken;
use Symfony\Component\Security\Csrf\CsrfTokenManagerInterface;
use Symfony\Component\Security\Http\Authenticator\AbstractAuthenticator;
use Symfony\Component\Security\Http\Authenticator\Passport\Badge\RememberMeBadge;
use Symfony\Component\Security\Http\Authenticator\Passport\Badge\UserBadge;
use Symfony\Component\Security\Http\Authenticator\Passport\Passport;
use Symfony\Component\Security\Http\Authenticator\Passport\SelfValidatingPassport;
use Symfony\Contracts\Translation\TranslatorInterface;
use Twig\Environment;

/**
 * La connexion par le lien ou par le code d'une demande (EmailLogin), pour les deux pare-feu du site
 * (config/packages/security.yaml).
 *
 * Le lien, ouvert dans le navigateur de la demande, connecte et dit que c'est fait : la page de départ, qui interroge
 * le serveur, continue d'elle-même (SecurityController::waitAction), et l'onglet du lien propose de continuer là.
 * Ouvert ailleurs, il ne connecte rien et dit de taper le code dans la page de départ ; une messagerie qui l'ouvre
 * pour l'analyser n'a pas la session et ne consomme rien. Le code, tapé dans la page de départ, connecte et y ramène
 * à la page voulue ; refusé, il revient à la page d'où il est parti, avec la raison.
 */
class EmailLoginAuthenticator extends AbstractAuthenticator
{
    private const LINK_ROUTES = ['bdoh_security_login_link', 'bdoh_portal_login_link'];
    private const CODE_ROUTES = ['bdoh_security_login_code', 'bdoh_portal_login_code'];
    private const TARGET = '_bdoh_login_target';

    public function __construct(
        private EmailLogin $emailLogin,
        private EntityManagerInterface $em,
        private BdohAuthenticationHandler $handler,
        private CsrfTokenManagerInterface $csrf,
        private RateLimiterFactoryInterface $loginCodeIpLimiter,
        private RateLimiterFactoryInterface $loginCodeAccountLimiter,
        private TranslatorInterface $translator,
        private UrlGeneratorInterface $urlGenerator,
        private ObservatoireManagerInterface $observatoireManager,
        private Environment $twig
    ) {
    }

    public function supports(Request $request): ?bool
    {
        $route = $request->attributes->get('_route');

        return ($request->isMethod('GET') && in_array($route, self::LINK_ROUTES, true))
            || ($request->isMethod('POST') && in_array($route, self::CODE_ROUTES, true));
    }

    public function authenticate(Request $request): Passport
    {
        if ($this->isCode($request)) {
            // Le jeton d'abord : un code juste ne doit pas se perdre sur un formulaire expiré
            if (!$this->csrf->isTokenValid(new CsrfToken('login_code', (string) $request->request->get('_csrf_token')))) {
                throw new CustomUserMessageAuthenticationException('security.login_link.invalidForm');
            }
            // Par adresse IP, et par compte : des essais répartis sur beaucoup d'adresses IP et de demandes restent bornés
            $account = $this->emailLogin->pendingUser();
            if (!$this->loginCodeIpLimiter->create((string) $request->getClientIp())->consume()->isAccepted()
                || ($account !== null && !$this->loginCodeAccountLimiter->create((string) $account)->consume()->isAccepted())) {
                throw new CustomUserMessageAuthenticationException('security.tooManyRequests');
            }
            $found = $this->emailLogin->checkCode((string) $request->request->get('code'));
            if (is_string($found)) {
                throw new CustomUserMessageAuthenticationException('security.login_code.' . $found);
            }
        } else {
            $found = $this->emailLogin->checkLink((string) $request->query->get('token'));
            if ($found === null) {
                throw new CustomUserMessageAuthenticationException('security.login_code.elsewhere');
            }
        }
        $request->attributes->set(self::TARGET, $found['target']);

        return new SelfValidatingPassport(
            new UserBadge((string) $found['user'], fn (string $id) => $this->em->find(Utilisateur::class, (int) $id)),
            [new RememberMeBadge()]
        );
    }

    public function onAuthenticationSuccess(Request $request, TokenInterface $token, string $firewallName): ?Response
    {
        $this->handler->confirm($token->getUser());
        $target = $this->handler->target($request, $request->attributes->get(self::TARGET));
        if ($this->isCode($request)) {
            return new RedirectResponse($target);
        }

        return new Response($this->twig->render('@IrsteaBdohSecurity/Security/login-done.html.twig', ['target' => $target]));
    }

    public function onAuthenticationFailure(Request $request, AuthenticationException $exception): ?Response
    {
        if (!$this->isCode($request)) {
            return new Response($this->twig->render('@IrsteaBdohSecurity/Security/login-elsewhere.html.twig', [
                'pending' => $this->emailLogin->pending() !== null,
            ]));
        }

        $pending = $this->emailLogin->pending();
        $request->getSession()->getFlashBag()->add('error', $this->translator->trans(
            $exception->getMessageKey(),
            ['%count%' => $pending['triesLeft'] ?? 0]
        ));
        // La page d'où vient le code : la connexion, la création du compte d'un export, la page de téléchargement
        $back = ReturnPath::clean($request->request->get('_back'), true)
            ?? $this->urlGenerator->generate(AccountRoutes::name('login', $this->observatoireManager->getCurrent()));

        return new RedirectResponse($back);
    }

    private function isCode(Request $request): bool
    {
        return in_array($request->attributes->get('_route'), self::CODE_ROUTES, true);
    }
}
