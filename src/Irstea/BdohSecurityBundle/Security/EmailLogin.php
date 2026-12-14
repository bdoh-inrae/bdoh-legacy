<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Security;

use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Symfony\Component\DependencyInjection\Attribute\Autowire;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Session\FlashBagAwareSessionInterface;
use Symfony\Contracts\Translation\TranslatorInterface;

/**
 * Une demande de connexion par courriel, gardée dans la session du navigateur qui l'a faite (Lou, 2026-12-13 ;
 * dev/plans/2026-12-14_export-path.md). Le courriel porte un lien et un code : le lien ne connecte que dans ce
 * navigateur, et ailleurs on tape le code dans la page de départ, comme le fait Okta
 * (https://developer.okta.com/docs/guides/email-magic-links-overview/main/). Ni le lien ni le code ne valent pour une
 * autre session : quiconque saisit l'adresse d'un autre ne connecte que son propre navigateur, et seulement s'il a le
 * code.
 *
 * La session garde le compte, l'adresse où le courriel est parti, les empreintes du lien et du code (HMAC du secret de
 * l'application), l'heure de fin et les essais. Pour une adresse changée (email), l'adresse est la nouvelle, que le
 * compte ne prend qu'une fois le lien ouvert ou le code tapé (EmailLoginAuthenticator) : une faute de frappe ne ferme
 * plus le compte (Lou, 2026-12-14). Une nouvelle demande remplace la précédente : seul le dernier code vaut. Pour une adresse sans compte, la
 * demande existe aussi, sans compte : la page attend un code qui n'arrivera pas, et ne dit pas que l'adresse n'a pas de
 * compte.
 */
class EmailLogin
{
    /** Le lien et le code valent 10 minutes (Lou, 2026-12-13 : « 10 minutes au plus »). */
    public const LIFETIME = 600;

    /** Les essais de code d'une demande : de quoi se tromper d'un chiffre, pas de deviner parmi un million. */
    public const TRIES = 5;

    private const KEY = '_bdoh_email_login';

    public function __construct(
        private RequestStack $requestStack,
        private TranslatorInterface $translator,
        #[Autowire('%kernel.secret%')]
        private string $secret
    ) {
    }

    /**
     * Ouvre une demande et rend le jeton du lien et le code, à mettre dans le courriel.
     *
     * @param ?Utilisateur $user   null pour une adresse sans compte, à qui rien ne part
     * @param string       $kind   login, signup (un compte qui vient d'être créé), email (une adresse changée)
     * @param ?string      $target la page où revenir une fois connecté (ReturnPath)
     *
     * @return array{0: string, 1: string}
     */
    public function start(?Utilisateur $user, string $email, string $kind, ?string $target): array
    {
        $token = bin2hex(random_bytes(32));
        $code = sprintf('%06d', random_int(0, 999999));
        $this->session()->set(self::KEY, [
            'user'    => $user?->getId(),
            'email'   => $email,
            'kind'    => $kind,
            'target'  => $target,
            'link'    => $this->digest('link', $token),
            'code'    => $this->digest('code', $code),
            'expires' => time() + self::LIFETIME,
            'tries'   => 0,
        ]);

        return [$token, $code];
    }

    /**
     * La demande en cours, si elle n'a pas expiré : son adresse, sa sorte, sa page, son heure de fin, les essais restants.
     *
     * @return ?array{email: string, kind: string, target: ?string, expires: int, triesLeft: int}
     */
    public function pending(): ?array
    {
        $entry = $this->entry();
        if ($entry === null || $entry['expires'] < time()) {
            return null;
        }

        return [
            'email'     => $entry['email'],
            'kind'      => $entry['kind'],
            'target'    => $entry['target'],
            'expires'   => $entry['expires'],
            'triesLeft' => max(0, self::TRIES - $entry['tries']),
        ];
    }

    /**
     * Pour une page qui attend un code (la connexion, la création du compte d'un export, la page de téléchargement) :
     * une demande échue le dit, puis s'oublie ; « Changer d'adresse » (?again=1) l'oublie.
     */
    public function settle(): void
    {
        $entry = $this->entry();
        if ($entry !== null && $entry['expires'] < time()) {
            $this->forget();
            $this->session()->getFlashBag()->add('error', $this->translator->trans('security.login_code.expired'));
        } elseif ($this->requestStack->getCurrentRequest()?->query->getBoolean('again')) {
            $this->forget();
        }
    }

    /**
     * Le compte de la demande en cours, pour borner les essais de code par compte (EmailLoginAuthenticator) ; null sans
     * demande, ou pour une adresse sans compte.
     */
    public function pendingUser(): ?int
    {
        return $this->entry()['user'] ?? null;
    }

    /**
     * Le lien ouvert dans ce navigateur : le compte, la page où revenir, la sorte de la demande et son adresse, et la
     * demande close ; null sinon.
     *
     * @return ?array{user: int, target: ?string, kind: string, email: string}
     */
    public function checkLink(string $token): ?array
    {
        $entry = $this->entry();
        if ($entry === null || $entry['user'] === null || $entry['expires'] < time() || $entry['tries'] >= self::TRIES
            || !hash_equals($entry['link'], $this->digest('link', $token))) {
            return null;
        }
        $this->forget();

        return self::found($entry);
    }

    /**
     * Un code tapé dans la page de départ : comme checkLink, la demande close ; sinon la raison du refus, none (aucune
     * demande dans ce navigateur), expired, exhausted (plus d'essai) ou wrong. Chaque essai compte.
     *
     * @return array{user: int, target: ?string, kind: string, email: string}|string
     */
    public function checkCode(string $code): array|string
    {
        $entry = $this->entry();
        if ($entry === null) {
            return 'none';
        }
        if ($entry['expires'] < time()) {
            return 'expired';
        }
        if ($entry['tries'] >= self::TRIES) {
            return 'exhausted';
        }
        $entry['tries']++;
        $this->session()->set(self::KEY, $entry);
        $code = preg_replace('/\D/', '', $code) ?? '';
        if ($entry['user'] === null || !hash_equals($entry['code'], $this->digest('code', $code))) {
            return $entry['tries'] >= self::TRIES ? 'exhausted' : 'wrong';
        }
        $this->forget();

        return self::found($entry);
    }

    public function forget(): void
    {
        $this->session()->remove(self::KEY);
    }

    /**
     * Le code tel que l'écrit le courriel : deux groupes de trois chiffres, plus faciles à lire et à recopier.
     */
    public static function display(string $code): string
    {
        return substr($code, 0, 3) . "\u{a0}" . substr($code, 3);
    }

    /** @return array{user: int, target: ?string, kind: string, email: string} */
    private static function found(array $entry): array
    {
        return ['user' => $entry['user'], 'target' => $entry['target'], 'kind' => $entry['kind'], 'email' => $entry['email']];
    }

    private function entry(): ?array
    {
        $entry = $this->session()->get(self::KEY);

        return is_array($entry) ? $entry : null;
    }

    private function digest(string $what, string $value): string
    {
        return hash_hmac('sha256', $what . ':' . $value, $this->secret);
    }

    private function session(): FlashBagAwareSessionInterface
    {
        return $this->requestStack->getSession();
    }
}
