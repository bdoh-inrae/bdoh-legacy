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
use Symfony\Component\Routing\RouterInterface;
use Symfony\Component\Security\Core\Authentication\Token\TokenInterface;
use Symfony\Component\Security\Http\Authentication\AuthenticationSuccessHandlerInterface;

/**
 * Ce qui suit une connexion réussie, par le lien ou le code d'une demande (EmailLoginAuthenticator) ou par le lien de
 * la console (login_link de Symfony) : la page où revenir, que la demande ou le lien porte (ReturnPath, Lou,
 * 2026-12-12), ou la page refusée avant la connexion, que le pare-feu garde dans la session, ou l'accueil. La date de
 * dernière connexion, elle, vaut pour tous les modes de connexion (LastLoginListener).
 *
 * La première connexion d'un compte inscrit par le formulaire confirme son adresse. Elle ne prévient plus les
 * gestionnaires (Lou, 2026-11-12 ; l'ancien BDOH les prévenait à chaque inscription) : un compte sert aux demandes
 * d'accès, qui les préviennent, aux favoris et à l'administration.
 */
class BdohAuthenticationHandler implements AuthenticationSuccessHandlerInterface
{
    public function __construct(
        private RouterInterface $router,
        private EntityManagerInterface $em,
        private ObservatoireManagerInterface $observatoireManager
    ) {
    }

    public function onAuthenticationSuccess(Request $request, TokenInterface $token): ?Response
    {
        $this->confirm($token->getUser());

        return new RedirectResponse($this->target($request, $request->request->get(ReturnPath::PARAMETER)));
    }

    public function confirm(mixed $user): void
    {
        if ($user instanceof Utilisateur && Utilisateur::AWAITING_CONFIRMATION === $user->getConfirmationToken()) {
            $user->setConfirmationToken(null);
            $this->em->flush();
        }
    }

    /**
     * La page où revenir : celle qu'on demande, à défaut la page refusée avant la connexion, à défaut l'accueil.
     */
    public function target(Request $request, mixed $wanted): string
    {
        $session = $request->getSession();
        $refused = $session->get('_security.secured_area.target_path');
        $session->remove('_security.secured_area.target_path');

        return ReturnPath::clean($wanted)
            ?? ReturnPath::fromUrl($refused, $request->getHost())
            ?? $this->router->generate(AccountRoutes::name('home', $this->observatoireManager->getCurrent()));
    }
}
