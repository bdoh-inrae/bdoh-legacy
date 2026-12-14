<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Security;

/**
 * La page où revenir après la connexion ou l'inscription (Lou, 2026-12-12 : une connexion qui perd sa page décourage
 * de créer un compte). Les liens « Se connecter » et « Créer un compte » la portent (_target_path, BdohExtension::
 * accountPath), la page de connexion la passe au lien du courriel, qui la garde jusqu'au bouton qui connecte, même
 * ouvert dans un autre navigateur, et BdohAuthenticationHandler y renvoie.
 *
 * Seule une adresse de BDOH est reprise : un chemin qui commence par une seule barre, sans hôte, ni barre inverse, ni
 * caractère de contrôle, pour qu'un lien fabriqué ne mène pas ailleurs après la connexion. Pas les pages du compte
 * elles-mêmes, qui y ramèneraient en boucle.
 */
final class ReturnPath
{
    public const PARAMETER = '_target_path';

    private const ACCOUNT_PAGES = '#^(/[A-Z0-9_-]+)?/(login|login_check|login/(code|link|wait)|logout|user/new)$#';

    /**
     * @param bool $accountPages accepter aussi les pages du compte : la page d'où vient un code refusé, qu'on y renvoie
     *                           (EmailLoginAuthenticator), et non une page où revenir une fois connecté
     */
    public static function clean(mixed $path, bool $accountPages = false): ?string
    {
        if (!is_string($path) || $path === '' || strlen($path) > 2000
            || $path[0] !== '/' || str_starts_with($path, '//')
            || str_contains($path, '\\') || preg_match('/[\x00-\x1f\x7f]/', $path)) {
            return null;
        }
        $page = strtok($path, '?#');
        if ($page === false || (!$accountPages && preg_match(self::ACCOUNT_PAGES, $page))) {
            return null;
        }

        return $path;
    }

    /**
     * Le chemin d'une adresse complète du même site (celle que le pare-feu garde d'une page refusée), nettoyé.
     */
    public static function fromUrl(mixed $url, string $host): ?string
    {
        if (!is_string($url) || ($parts = parse_url($url)) === false || ($parts['host'] ?? $host) !== $host) {
            return null;
        }

        return self::clean(($parts['path'] ?? '/') . (isset($parts['query']) ? '?' . $parts['query'] : ''));
    }

    /**
     * Un lien de connexion qui ramène à la page.
     */
    public static function appendTo(string $url, ?string $path): string
    {
        if ($path === null) {
            return $url;
        }

        return $url . (str_contains($url, '?') ? '&' : '?') . http_build_query([self::PARAMETER => $path]);
    }
}
