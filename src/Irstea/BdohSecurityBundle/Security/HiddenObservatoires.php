<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohSecurityBundle\Security;

use Doctrine\ORM\EntityManagerInterface;
use Irstea\BdohBundle\Manager\ObservatoireManagerInterface;
use Irstea\BdohDataBundle\Entity\Observatoire;
use Irstea\BdohSecurityBundle\Entity\Role;
use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Symfony\Bundle\SecurityBundle\Security;
use Symfony\Component\DependencyInjection\Attribute\Autowire;
use Symfony\Component\EventDispatcher\EventSubscriberInterface;
use Symfony\Component\HttpKernel\Event\RequestEvent;
use Symfony\Component\HttpKernel\KernelEvents;
use Symfony\Component\Security\Core\Exception\AccessDeniedException;

/**
 * Les observatoires masqués à tous sauf à leurs membres (HIDDEN_OBSERVATORIES, la liste de leurs slugs, séparés par
 * des virgules) : OTHU, jusqu'au vote de son comité de gestion du 20 janvier 2027 (Lou, 2026-12-12). Un réglage
 * plutôt qu'une colonne : la mesure est provisoire, et se lève d'une ligne du .env, sans toucher la base.
 *
 * Les membres d'un observatoire : les comptes qui ont un rôle sur lui, sur l'un de ses sites ou sur l'une de ses
 * chroniques, et les administrateurs. Pour les autres, il n'est dans aucune liste du portail (allObservatoires, la
 * carte), et ses pages demandent de se connecter, puis répondent 403 : le refus passe par le pare-feu, qui garde la
 * page demandée et y revient après la connexion. Les pages de connexion et d'inscription de l'observatoire restent
 * ouvertes, sans quoi la connexion qu'elles demandent tournerait en rond.
 */
class HiddenObservatoires implements EventSubscriberInterface
{
    /** Les pages du compte d'un observatoire (AccountRoutes), ouvertes à tous */
    private const OPEN_ROUTES = [
        'bdoh_security_login',
        'bdoh_security_login_send',
        'bdoh_security_login_check',
        'bdoh_security_logout',
        'bdoh_security_utilisateur_new',
    ];

    /** @var string[] */
    private array $slugs;

    /** @var array<int, bool> par identifiant d'observatoire, le temps d'une requête */
    private array $members = [];

    /** @var array<string, bool> par slug, le temps d'une requête */
    private array $hiddenSlugs = [];

    public function __construct(
        #[Autowire('%env(HIDDEN_OBSERVATORIES)%')] string $hidden,
        private Security $security,
        private EntityManagerInterface $em,
        private ObservatoireManagerInterface $observatoireManager
    ) {
        $this->slugs = array_values(array_filter(array_map(
            fn (string $slug) => strtoupper(trim($slug)),
            explode(',', $hidden)
        )));
    }

    public static function getSubscribedEvents(): array
    {
        // Après le pare-feu (8), qui connaît alors le compte, et après le contexte de l'observatoire (10)
        return [KernelEvents::REQUEST => ['denyHidden', 7]];
    }

    public function denyHidden(RequestEvent $event): void
    {
        $observatoire = $this->observatoireManager->getCurrent();
        if (!$event->isMainRequest() || $observatoire === null
            || in_array($event->getRequest()->attributes->get('_route'), self::OPEN_ROUTES, true)
            || $this->canSee($observatoire)) {
            return;
        }

        throw new AccessDeniedException('Observatoire masqué');
    }

    public function isHidden(?Observatoire $observatoire): bool
    {
        return $observatoire !== null && in_array(strtoupper((string) $observatoire->getSlug()), $this->slugs, true);
    }

    public function canSee(Observatoire $observatoire): bool
    {
        return !$this->isHidden($observatoire) || $this->isMember($observatoire);
    }

    /**
     * Les observatoires que voit le compte connecté, ou le visiteur.
     *
     * @param iterable<Observatoire> $observatoires
     *
     * @return Observatoire[]
     */
    public function visible(iterable $observatoires): array
    {
        $visible = [];
        foreach ($observatoires as $observatoire) {
            if ($this->canSee($observatoire)) {
                $visible[] = $observatoire;
            }
        }

        return $visible;
    }

    /**
     * Si un slug désigne un observatoire que le compte connecté, ou le visiteur, ne voit pas : pour les listes faites
     * en SQL, comme la carte du portail.
     */
    public function hidesSlug(string $slug): bool
    {
        $slug = strtoupper($slug);
        if (!in_array($slug, $this->slugs, true)) {
            return false;
        }

        return $this->hiddenSlugs[$slug] ??= ($observatoire = $this->em->getRepository(Observatoire::class)->findOneBy(['slug' => $slug])) !== null
            && !$this->isMember($observatoire);
    }

    private function isMember(Observatoire $observatoire): bool
    {
        $user = $this->security->getUser();
        if (!$user instanceof Utilisateur) {
            return false;
        }

        return $this->members[$observatoire->getId()] ??= $user->isGestionnaireDesObservatoires()
            || $user->securedHasRoleObservatoire([Role::GESTIONNAIRE, Role::UTILISATEUR], $observatoire)
            || $user->securedHasRoleSite([Role::GESTIONNAIRE, Role::CONTRIBUTEUR], $observatoire->getSites())
            // Une requête plutôt que la collection, qui chargerait chaque chronique du compte et sa station
            || $this->em->createQuery(
                'SELECT rc.id FROM Irstea\BdohSecurityBundle\Entity\RoleChronique rc
                   JOIN rc.chronique c JOIN c.station st JOIN st.sites si
                  WHERE rc.utilisateur = :user AND si.observatoire = :observatoire'
            )->setParameter('user', $user)->setParameter('observatoire', $observatoire)
                ->setMaxResults(1)->getOneOrNullResult() !== null;
    }
}
