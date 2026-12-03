<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohDataBundle\Exporter\Measure;

use Symfony\Component\DependencyInjection\Attribute\Autowire;

/**
 * Les archives d'export, servies par un lien sous un jeton impossible à deviner : KEEP_DAYS jours avec un compte,
 * KEEP_ANONYMOUS_SECONDS sans, à compter de l'écriture de l'archive, c'est-à-dire de la fin de l'export. Le jeton
 * se lit dans les arguments de la tâche qui écrit l'archive : aucune table de plus (CLAUDE.md, structure de la base
 * gardée).
 *
 * Un export sans compte porte une marque à côté de son archive, <jeton>.anon, posée à la demande. S'il rejoint le
 * compte créé depuis sa page d'attente, elle laisse la place à <jeton>.owner, qui porte l'identifiant de ce compte :
 * la tâche la lit à sa fin si elle se faisait encore (dev/plans/2026-12-03_account-invitation.md). Des marques plutôt
 * qu'un autre nom d'archive : le chemin passé à la tâche (--write-to) ne change jamais, même pendant qu'elle écrit.
 */
class ExportFiles
{
    public const KEEP_DAYS = 7;

    // Sans compte, une heure après la fin de l'export (Lou, 2026-12-03) : un argument pour le compte, et moins
    // d'archives sur le disque
    public const KEEP_ANONYMOUS_SECONDS = 3600;

    private const MARK = '.anon';

    private const OWNER = '.owner';

    public function __construct(
        #[Autowire('%kernel.project_dir%/var/exports')] private string $directory,
        #[Autowire('%env(int:EXPORTS_MAX_BYTES)%')] private int $maxBytes
    ) {
    }

    public function newToken(): string
    {
        return bin2hex(random_bytes(16));
    }

    public function path(string $token): string
    {
        return $this->directory . '/' . $token . '.zip';
    }

    /**
     * Marque l'export d'un jeton comme fait sans compte, avant que la tâche ne soit mise en file.
     */
    public function markAnonymous(string $token): void
    {
        $this->ensureDirectory();
        if (!touch($this->mark($token))) {
            throw new \RuntimeException('Impossible de marquer ' . $this->path($token));
        }
    }

    /**
     * L'export sans compte d'un jeton rejoint un compte : son lien vaut désormais KEEP_DAYS jours, et la tâche, si elle
     * se fait encore, lit le compte à sa fin.
     */
    public function claim(string $token, int $userId): void
    {
        $this->ensureDirectory();
        if (file_put_contents($this->directory . '/' . $token . self::OWNER, (string) $userId) === false) {
            throw new \RuntimeException('Impossible de noter le compte de ' . $this->path($token));
        }
        @unlink($this->mark($token));
    }

    /**
     * Le compte qu'un export sans compte a rejoint, ou null.
     */
    public function ownerOf(string $token): ?int
    {
        $owner = $this->directory . '/' . $token . self::OWNER;

        return is_file($owner) ? (int) file_get_contents($owner) : null;
    }

    public function isAnonymous(string $token): bool
    {
        return is_file($this->mark($token));
    }

    /**
     * Le moment, en secondes depuis l'époque Unix, où le lien de l'archive cesse de valoir ; null sans archive.
     */
    public function expiresAt(string $token): ?int
    {
        $path = $this->path($token);
        clearstatcache(true, $path);

        return is_file($path) ? filemtime($path) + $this->keep($token) : null;
    }

    /**
     * L'archive existe et n'a pas fait son temps, que le prochain export l'ait retirée ou non.
     */
    public function isAvailable(string $token): bool
    {
        $expiresAt = $this->expiresAt($token);

        return $expiresAt !== null && $expiresAt >= time();
    }

    /**
     * Crée le dossier s'il manque et retire les archives qui ont fait leur temps, avec leur marque, et les fichiers
     * d'une écriture coupée (<jeton>.zip.XXXXXX). Une marque seule, d'un export qui a échoué, part au bout de
     * KEEP_DAYS jours. Au-delà de la place permise, les plus anciennes archives partent, même avant leur terme : la
     * page de suivi dit alors que le lien a expiré. Appelé par chaque export : sans export, rien n'arrive sur le
     * disque.
     */
    public function prepare(): void
    {
        $this->ensureDirectory();
        $files = [];
        foreach (glob($this->directory . '/*.zip*') ?: [] as $file) {
            $token = strstr(basename($file), '.zip', true);
            if (filemtime($file) < time() - $this->keep($token)) {
                @unlink($file);
                if (str_ends_with($file, '.zip')) {
                    @unlink($this->mark($token));
                    @unlink($this->directory . '/' . $token . self::OWNER);
                }
            } else {
                $files[$file] = filemtime($file);
            }
        }
        foreach (array_merge(glob($this->directory . '/*' . self::MARK) ?: [], glob($this->directory . '/*' . self::OWNER) ?: []) as $mark) {
            if (filemtime($mark) < time() - self::KEEP_DAYS * 86400) {
                @unlink($mark);
            }
        }

        asort($files);
        $total = array_sum(array_map('filesize', array_keys($files)));
        foreach (array_keys($files) as $file) {
            if ($total <= $this->maxBytes) {
                break;
            }
            $total -= filesize($file);
            @unlink($file);
        }
    }

    private function keep(string $token): int
    {
        return $this->isAnonymous($token) ? self::KEEP_ANONYMOUS_SECONDS : self::KEEP_DAYS * 86400;
    }

    private function mark(string $token): string
    {
        return $this->directory . '/' . $token . self::MARK;
    }

    private function ensureDirectory(): void
    {
        if (!is_dir($this->directory) && !mkdir($this->directory, 0775, true) && !is_dir($this->directory)) {
            throw new \RuntimeException('Impossible de créer ' . $this->directory);
        }
    }
}
