<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Controller;

use Symfony\Component\Routing\Attribute\Route;
use Irstea\BdohBundle\Controller\Controller;
use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Irstea\BdohSecurityBundle\Security\AccountRoutes;
use Irstea\BdohSecurityBundle\Security\EmailLogin;
use Irstea\BdohSecurityBundle\Security\LoginMailer;
use Irstea\BdohSecurityBundle\Security\ReturnPath;
use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\RateLimiter\RateLimiterFactoryInterface;
use Symfony\Component\Security\Http\SecurityRequestAttributes as CoreSecurity;

/**
 * La connexion, sans mot de passe (dev/decisions.md) : la page de connexion demande l'adresse, et BDOH y envoie un
 * lien et un code (Security/EmailLogin.php, 2026-12-14). La page attend alors le code, et continue d'elle-même quand
 * le lien, ouvert dans ce navigateur, a connecté la session. Le lien et le code passent par le pare-feu
 * (Security/EmailLoginAuthenticator.php) ; le lien de la console, par le login_link de Symfony (checkLoginLinkAction).
 */
class SecurityController extends Controller
{
    /**
     * La page de connexion : l'adresse à saisir, ou, une demande en cours dans ce navigateur, le code qu'elle attend.
     */
    #[Route('/login', name: 'bdoh_security_login', methods: ['GET'])]
    public function loginAction(Request $request, EmailLogin $emailLogin)
    {
        // si l'utilisateur est déjà identifié on le redirige sur l'accueil de l'observatoire, ou du portail
        if ($this->isGranted('ROLE_USER')) {
            return $this->redirectToRoute($this->accountRoute('home'));
        }

        $session = $request->getSession();
        $emailLogin->settle();

        // Un lien de la console refusé (expiré, déjà servi) : le message du pare-feu
        if ($request->attributes->has(CoreSecurity::AUTHENTICATION_ERROR)) {
            $error = $request->attributes->get(CoreSecurity::AUTHENTICATION_ERROR);
        } else {
            $error = $session->get(CoreSecurity::AUTHENTICATION_ERROR);
            $session->remove(CoreSecurity::AUTHENTICATION_ERROR);
        }

        $pending = $emailLogin->pending();

        return $this->render(
            '@IrsteaBdohSecurity/Security/login.html.twig',
            [
                'last_username' => $session->get(CoreSecurity::LAST_USERNAME),
                'error'         => $error,
                'pending'       => $pending,
                // La page où revenir : celle de la demande en cours, celle du lien « Se connecter », ou la page refusée
                // que garde le pare-feu
                'target'        => $pending['target'] ?? ReturnPath::clean($request->query->get(ReturnPath::PARAMETER))
                    ?? ReturnPath::fromUrl($session->get('_security.secured_area.target_path'), $request->getHost()),
            ]
        );
    }

    /**
     * Envoie un lien et un code à l'adresse saisie, si un compte y correspond, puis montre la page qui attend le code.
     * La page est la même dans tous les cas, pour ne pas dire quelles adresses ont un compte, et le courriel part après
     * la réponse (DeferredMailer). Les envois sont limités par adresse IP, et par adresse e-mail depuis une même adresse
     * IP : une limite par adresse e-mail seule laisserait n'importe qui empêcher un compte de se connecter. « Renvoyer
     * un code » passe aussi par ici, depuis la page qui attend (_back).
     */
    #[Route('/login', name: 'bdoh_security_login_send', methods: ['POST'])]
    public function sendLoginLinkAction(
        Request $request,
        EmailLogin $emailLogin,
        LoginMailer $loginMailer,
        RateLimiterFactoryInterface $loginLinkIpLimiter,
        RateLimiterFactoryInterface $loginLinkEmailLimiter
    ) {
        $email = trim((string) $request->request->get('email'));
        $target = ReturnPath::clean($request->request->get(ReturnPath::PARAMETER));
        $back = ReturnPath::clean($request->request->get('_back'), true);
        $page = fn () => $back !== null ? $this->redirect($back)
            : $this->redirectToRoute($this->accountRoute('login'), $target !== null ? [ReturnPath::PARAMETER => $target] : []);
        $translator = $this->get('translator');
        $flashes = $this->getSession()->getFlashBag();
        $request->getSession()->set(CoreSecurity::LAST_USERNAME, $email);

        if (!$this->isCsrfTokenValid('login_link', (string) $request->request->get('_csrf_token'))) {
            $flashes->add('error', $translator->trans('security.login_link.invalidForm'));

            return $page();
        }

        $ip = (string) $request->getClientIp();
        if (!$loginLinkIpLimiter->create($ip)->consume()->isAccepted()
            || !$loginLinkEmailLimiter->create(mb_strtolower($email) . '|' . $ip)->consume()->isAccepted()) {
            $flashes->add('error', $translator->trans('security.tooManyRequests'));

            return $page();
        }

        $user = $this->findUser($email);
        // Une demande renvoyée garde sa sorte (le compte créé, l'adresse changée), qui donne le titre de la page
        $pending = $emailLogin->pending();
        $kind = $pending['kind'] ?? 'login';
        // Une adresse changée n'est encore celle d'aucun compte : le code repart vers elle, pour le compte connecté
        $to = null;
        if ($back !== null && $kind === 'email' && $this->getUser() instanceof Utilisateur
            && $emailLogin->pendingUser() === $this->getUser()->getId() && mb_strtolower($email) === mb_strtolower($pending['email'])) {
            $user = $this->getUser();
            $to = $pending['email'];
        }
        [$token, $code] = $emailLogin->start($user, $to ?? $email, $back !== null ? $kind : 'login', $target);
        if (null !== $user) {
            $loginMailer->send($user, $token, $code, $to);
        }

        return $page();
    }

    /**
     * Le code tapé dans la page qui l'attend : le pare-feu le vérifie (EmailLoginAuthenticator), et l'on n'arrive ici
     * que hors de lui.
     */
    #[Route('/login/code', name: 'bdoh_security_login_code', methods: ['POST'])]
    public function codeAction()
    {
        return $this->redirectToRoute($this->accountRoute('login'));
    }

    /**
     * Le lien du courriel : le pare-feu le vérifie (EmailLoginAuthenticator), et l'on n'arrive ici que hors de lui.
     */
    #[Route('/login/link', name: 'bdoh_security_login_link', methods: ['GET'])]
    public function linkAction()
    {
        return $this->redirectToRoute($this->accountRoute('login'));
    }

    /**
     * Ce que demande la page qui attend un code (js/login-wait.js) : si la session est connectée, par le lien ouvert
     * dans un autre onglet, et si la demande court encore. Rien d'autre : ni l'adresse, ni la page où aller, que la page
     * connaît.
     */
    #[Route('/login/wait', name: 'bdoh_security_login_wait', methods: ['GET'])]
    public function waitAction(EmailLogin $emailLogin)
    {
        // Une adresse changée attend sous une session déjà connectée : elle n'est faite qu'une fois la demande close
        $pending = $emailLogin->pending();
        $response = new JsonResponse([
            'connected' => $this->isGranted('IS_AUTHENTICATED') && ($pending['kind'] ?? null) !== 'email',
            'pending'   => $pending !== null,
        ]);
        $response->headers->set('Cache-Control', 'no-store');

        return $response;
    }

    /**
     * La route d'une page du compte : celle de l'observatoire de la page, ou celle du portail (AccountRoutes).
     */
    private function accountRoute(string $page): string
    {
        return AccountRoutes::name($page, $this->getCurrentObservatoire());
    }

    /**
     * Le compte d'une adresse, à la casse près si elle n'en désigne qu'un : l'adresse saisie ne
     * s'écrit pas toujours comme à l'inscription.
     */
    private function findUser(string $email): ?Utilisateur
    {
        if ('' === $email) {
            return null;
        }
        $repository = $this->getSecurityRepo('Utilisateur');
        $users = $repository->findBy(['email' => $email]) ?: $repository->createQueryBuilder('u')
            ->where('LOWER(u.email) = LOWER(:email)')
            ->setParameter('email', $email)
            ->getQuery()
            ->getResult();

        return 1 === count($users) ? $users[0] : null;
    }

    /**
     * La page qu'ouvre le lien de la console (security:users:login-link) : son bouton envoie le lien au pare-feu, qui
     * connecte. Une messagerie qui ouvre le lien pour l'analyser ne fait qu'afficher cette page, sans le consommer. La
     * route accepte POST pour que le routeur, qui passe avant le pare-feu, laisse passer l'envoi du bouton.
     */
    #[Route('/login_check', name: 'bdoh_security_login_check', methods: ['GET', 'POST'])]
    public function checkLoginLinkAction(Request $request)
    {
        $link = [
            'user'    => (string) $request->query->get('user'),
            'expires' => (string) $request->query->get('expires'),
            'hash'    => (string) $request->query->get('hash'),
        ];
        if (in_array('', $link, true)) {
            return $this->redirectToRoute($this->accountRoute('login'));
        }

        return $this->render('@IrsteaBdohSecurity/Security/login-check.html.twig', [
            'link'   => $link,
            'target' => ReturnPath::clean($request->query->get(ReturnPath::PARAMETER)),
        ]);
    }
}
