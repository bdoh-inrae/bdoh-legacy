<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohDataBundle\Controller;

use Symfony\Component\Routing\Attribute\Route;
use Doctrine\Common\Collections\Collection;
use Irstea\BdohBundle\Controller\Controller;
use Irstea\BdohBundle\Manager\JobManagerInterface;
use Irstea\BdohDataBundle\Entity\Chronique;
use Irstea\BdohDataBundle\Entity\PasEchantillonnage;
use Irstea\BdohDataBundle\Exporter\Measure\ExportFiles;
use Irstea\BdohSecurityBundle\Entity\Utilisateur;
use Irstea\BdohSecurityBundle\Form\NewUtilisateurType;
use Irstea\BdohSecurityBundle\Security\AccountCreator;
use Irstea\BdohSecurityBundle\Security\EmailLogin;
use Doctrine\DBAL\ArrayParameterType;
use Symfony\Component\Routing\Generator\UrlGeneratorInterface;
use Irstea\BdohBundle\Job\Job;
use Symfony\Bridge\Doctrine\Form\Type\EntityType;
use Symfony\Component\Form\Extension\Core\Type\CheckboxType;
use Symfony\Component\Form\Extension\Core\Type\ChoiceType;
use Symfony\Component\Form\Extension\Core\Type\DateTimeType;
use Symfony\Component\Form\Extension\Core\Type\FormType;
use Symfony\Component\Form\Extension\Core\Type\IntegerType;
use Symfony\Component\Form\FormError;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\Component\Form\FormInterface;
use Symfony\Component\HttpFoundation\BinaryFileResponse;
use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpFoundation\RedirectResponse;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpKernel\Exception\AccessDeniedHttpException;
use Symfony\Component\HttpKernel\Exception\NotFoundHttpException;
use Symfony\Component\RateLimiter\RateLimiterFactoryInterface;
use Symfony\Component\Security\Core\Authorization\AuthorizationCheckerInterface;
use Symfony\Component\Security\Http\Attribute\IsGranted;
use Symfony\Component\DependencyInjection\Attribute\Autowire;
use Symfony\Component\Validator\Constraints\Count;
use Symfony\Component\Validator\Constraints\GreaterThan;
use Symfony\Component\Validator\Constraints\GreaterThanOrEqual;
use Symfony\Component\Validator\Constraints\LessThanOrEqual;
use Symfony\Component\Validator\Constraints\NotBlank;

/**
 * Realizes the following exports :
 *      => Export of measures for one or several 'chroniques'.
 */
class ExportController extends Controller
{
    /**
     * Sans compte, ce qui peut attendre dans la file des exports : un seul visiteur ne doit pas la saturer pour tous.
     */
    private const MAX_WAITING_WITHOUT_ACCOUNT = 30;

    /**
     * Les exports sans compte demandés depuis ce navigateur, que la session garde : se connecter ou créer un compte les
     * rattache à ce compte (claimIfMine), pas un lien qui circule.
     */
    private const MINE = '_bdoh_exports';

    /** Les exports que montre « Mes téléchargements », les plus récents */
    private const HISTORY_SIZE = 50;

    /**
     * @var JobManagerInterface
     */
    public $jobManager;

    /**
     * @var FormFactoryInterface
     */
    public $formFactory;

    /**
     * @var AuthorizationCheckerInterface
     */
    public $authChecker;

    public function __construct(
        JobManagerInterface $jobManager,
        FormFactoryInterface $formFactory,
        AuthorizationCheckerInterface $authChecker,
        private ExportFiles $exportFiles,
        private RateLimiterFactoryInterface $exportIpLimiter,
        /*
         * Le volume d'une demande, en valeurs écrites, quels que soient son type et le nombre de ses chroniques, et ses
         * deux seuils (Lou, 2026-11-16 et 19 ; dev/plans/2026-11-16_reopening.md, point 2b) : au-delà du premier, un
         * compte est demandé ; au-delà du second, la demande est refusée, pour qu'elle ne retienne pas la file ni ne
         * remplisse le dossier temporaire, où les fichiers s'écrivent avant l'archive. Les valeurs lues (export à
         * l'identique, valeurs interpolées) s'écrivent à 90 000 par seconde sur le poste, et pèsent 56 octets en CSV ;
         * les valeurs calculées (moyenne, cumul) à 640 par seconde, d'où un second jeu de seuils. Ils se règlent dans
         * l'environnement de la machine (.env.example), par défaut ceux de services.yml ; le second des valeurs
         * calculées reste au-dessus de ce que l'ancien acceptait, 1 157 112 (dev/decisions.md, "Ouverture des données").
         */
        #[Autowire('%env(int:EXPORT_READ_WITHOUT_ACCOUNT)%')] private int $readWithoutAccount,
        #[Autowire('%env(int:EXPORT_READ_MAX)%')] private int $readMax,
        #[Autowire('%env(int:EXPORT_COMPUTED_WITHOUT_ACCOUNT)%')] private int $computedWithoutAccount,
        #[Autowire('%env(int:EXPORT_COMPUTED_MAX)%')] private int $computedMax
    ) {
        $this->jobManager = $jobManager;
        $this->formFactory = $formFactory;
        $this->authChecker = $authChecker;
    }

    /**
     * @param Request $request
     *
     * @throws \Symfony\Component\HttpKernel\Exception\BadRequestHttpException
     * @throws \InvalidArgumentException
     * @throws \Symfony\Component\OptionsResolver\Exception\InvalidOptionsException
     * @throws \Symfony\Component\Validator\Exception\ConstraintDefinitionException
     * @throws \Symfony\Component\Validator\Exception\InvalidOptionsException
     * @throws \Symfony\Component\Validator\Exception\MissingOptionsException
     * @throws \LogicException
     * @throws \Symfony\Component\HttpKernel\Exception\AccessDeniedHttpException
     *
     * @return Response
     */
    #[Route('/mesure/export', name: 'bdoh_data_measure_export', methods: ['POST'])]
    public function chroniquesMeasuresAction(Request $request)
    {
        $form = $this->createExportForm();
        $form->handleRequest($request);
        if (!$form->isSubmitted() || !$form->isValid()) {
            return $this->reportFormErrors($form);
        }

        $params = $form->getData();

        /** @var Collection $chroniques */
        $chroniques = $params['chroniques'];

        foreach ($chroniques as $chronique) {
            if (!$this->authChecker->isGranted('DOWNLOAD', $chronique)) {
                throw new AccessDeniedHttpException();
            }
            // Une chronique cachée garde ses conditions d'utilisation ; le reste est sous Licence Ouverte
            if (!$chronique->getEstVisible() && !$params['termsOfUses']) {
                $form->get('termsOfUses')->addError(new FormError(
                    $this->getTranslator()->trans('This value should not be blank.', [], 'validators')
                ));

                return $this->reportFormErrors($form);
            }
        }

        /** @var \DateTime $beginDate */
        $beginDate = $params['beginDate'];

        /** @var \DateTime $endDate */
        $endDate = $params['endDate'];

        switch ($params['exportType']) {
            case 'instantaneous':
                $timestep = $params['instantStep'];
                break;
            case 'cumulative':
            case 'mean':
                if ($params['meanCumulStep'] === null) {
                    $form->get('meanCumulStep')->addError(new FormError(
                        $this->getTranslator()->trans('This value should not be blank.', [], 'validators')
                    ));

                    return $this->reportFormErrors($form);
                }
                $timestep = $params['meanCumulStep']->getId();
                break;
            default:
                $timestep = null;
        }

        $user = $this->getUser();
        if ($user === null && !$this->exportIpLimiter->create($request->getClientIp())->consume()->isAccepted()) {
            return $this->refuse($request, 'measure.export.tooMany');
        }
        $kind = \in_array($params['exportType'], ['mean', 'cumulative'], true) ? 'computed' : 'read';
        [$withoutAccount, $atMost] = $kind === 'computed'
            ? [$this->computedWithoutAccount, $this->computedMax]
            : [$this->readWithoutAccount, $this->readMax];
        $limit = $user === null ? $withoutAccount : $atMost;
        $volume = $this->volume($params, $chroniques->toArray(), $beginDate, $endDate, $limit);
        if ($volume > $limit) {
            // Au-delà du second seuil, le refus vaut avec ou sans compte : c'est lui que dit le message
            return $this->refuse($request, $volume > $atMost ? 'measure.export.tooLarge' : 'measure.export.tooHeavy', [
                '%volume%' => number_format($volume, 0, ',', ' '),
                '%max%'    => number_format($volume > $atMost ? $atMost : $limit, 0, ',', ' '),
                '%what%'   => $this->getTranslator()->trans('measure.export.values.' . $kind),
            ]);
        }
        if ($user === null
            && $this->getEm()->getRepository(Job::class)->countWaiting('job_queue_export') >= self::MAX_WAITING_WITHOUT_ACCOUNT) {
            return $this->refuse($request, 'measure.export.busy');
        }

        $timezone = new \DateTimeZone(sprintf('%+03d00', $params['timezone']));

        $token = $this->exportFiles->newToken();
        // Sans compte, le lien vaut une heure après la fin de l'export (ExportFiles) : la marque précède la tâche,
        // qu'un exécuteur libre peut finir aussitôt
        if ($user === null) {
            $this->exportFiles->markAnonymous($token);
        }
        $job = $this->jobManager->enqueueExport(
            $user,
            $params['exportType'],
            $params['exportFormat'],
            $beginDate,
            $endDate,
            $chroniques->toArray(),
            $this->exportFiles->path($token),
            $timestep,
            $timezone,
            $this->isLocaleEn() ? 'en' : 'fr'
        );

        // Un visiteur sans compte n'a ni courriel ni page des tâches : il suit son export par ce lien. Par « Créer un
        // compte et exporter », il passe d'abord par la page de création du compte, puis arrive à ce lien : deux
        // étapes, l'export se préparant pendant la première (Lou, 2026-12-12)
        if ($user === null) {
            $mine = $request->getSession()->get(self::MINE, []);
            $request->getSession()->set(self::MINE, array_slice([...$mine, $token], -20));

            return $this->redirectToRoute(
                $params['account'] ? 'bdoh_data_measure_export_signup' : 'bdoh_data_measure_export_status',
                ['id' => $job->getId(), 'token' => $token]
            );
        }

        $this->reportJobToUser($request, $job);

        return $this->back($request);
    }

    /**
     * L'état d'un export, par son lien : ce qui est exporté, où il en est, et l'archive une fois prête. La page ne se
     * recharge plus d'elle-même (en-tête Refresh), ce qui effacerait le formulaire d'inscription qu'elle porte : un
     * script n'en remplace que l'encadré de l'export, et <noscript> garde le rechargement sans JavaScript
     * (dev/plans/2026-12-03_account-invitation.md).
     */
    #[Route('/mesure/export/{id}/{token}', name: 'bdoh_data_measure_export_status', requirements: ['id' => '\\d{1,18}', 'token' => '[0-9a-f]{32}'], methods: ['GET'])]
    public function statusAction(Request $request, int $id, string $token, EmailLogin $emailLogin): Response
    {
        $job = $this->findExportJob($id, $token);
        $emailLogin->settle();
        $this->claimIfMine($request, $job, $token);

        return $this->renderStatus($request, $job, $id, $token, $this->signupForm($request, $id, $token), $emailLogin->pending());
    }

    /**
     * La première des deux étapes de « Créer un compte et exporter » (Lou, 2026-12-12) : la création du compte, pendant
     * que l'export se prépare, puis la page de téléchargement, où la page continue d'elle-même une fois l'adresse
     * confirmée (EmailLogin). Un lien y mène aussi sans compte. Connecté, la page de téléchargement directement.
     */
    #[Route('/mesure/export/{id}/{token}/signup', name: 'bdoh_data_measure_export_signup', requirements: ['id' => '\\d{1,18}', 'token' => '[0-9a-f]{32}'], methods: ['GET'])]
    public function signupAction(Request $request, int $id, string $token, EmailLogin $emailLogin): Response
    {
        $job = $this->findExportJob($id, $token);
        $emailLogin->settle();
        $form = $this->signupForm($request, $id, $token);
        $pending = $emailLogin->pending();
        if ($this->getUser() !== null || ($form === null && $pending === null)) {
            $this->claimIfMine($request, $job, $token);

            return $this->redirectToRoute('bdoh_data_measure_export_status', ['id' => $id, 'token' => $token, 'step' => 2]);
        }

        return $this->renderSignup($job, $id, $token, $form, $pending);
    }

    /**
     * Le compte créé depuis la page de téléchargement d'un export sans compte, ou depuis la page de création qui la
     * précède, et l'export qui rejoint ce compte (attachExport). Une erreur rend la page d'où vient le formulaire, avec
     * ses erreurs ; le compte créé, cette page attend le code de son courriel (EmailLogin).
     */
    #[Route('/mesure/export/{id}/{token}/account', name: 'bdoh_data_measure_export_account', requirements: ['id' => '\\d{1,18}', 'token' => '[0-9a-f]{32}'], methods: ['POST'])]
    public function accountAction(Request $request, int $id, string $token, AccountCreator $accountCreator, RateLimiterFactoryInterface $signupIpLimiter): Response
    {
        $job = $this->findExportJob($id, $token);
        $status = ['id' => $id, 'token' => $token];
        $form = $this->signupForm($request, $id, $token);
        if ($form === null) {
            return $this->redirectToRoute('bdoh_data_measure_export_status', $status);
        }

        // La page d'où vient le formulaire, pour la rendre avec ses erreurs, ou pour y attendre le code
        $fromSignup = $request->request->get('from') === 'signup';
        $render = fn (int $code = Response::HTTP_OK) => $fromSignup
            ? $this->renderSignup($job, $id, $token, $form, null, $code)
            : $this->renderStatus($request, $job, $id, $token, $form, null, $code);

        // Comme l'inscription : chaque envoi compte, en nombre limité par adresse IP
        if (!$signupIpLimiter->create($request->getClientIp())->consume()->isAccepted()) {
            $request->getSession()->getFlashBag()->add('error', $this->getTranslator()->trans('security.tooManyRequests'));

            return $render(Response::HTTP_TOO_MANY_REQUESTS);
        }

        $form->handleRequest($request);
        if (!$form->isSubmitted() || !$form->isValid()) {
            return $render();
        }

        /** @var Utilisateur $user */
        $user = $form->getData();
        $chroniques = $this->chroniquesOf($job);
        $accountCreator->create(
            $user,
            $chroniques ? $chroniques[0]->getObservatoire() : null,
            $this->generateUrl('bdoh_data_measure_export_status', $status, UrlGeneratorInterface::ABSOLUTE_URL),
            // L'adresse confirmée, la page de téléchargement, la seconde étape s'il y en a deux
            $this->generateUrl('bdoh_data_measure_export_status', $status + ($fromSignup ? ['step' => 2] : []))
        );
        // L'export ne rejoint que le compte créé depuis le navigateur qui l'a demandé : un lien qui circule ne se
        // rattache pas (MINE)
        if (in_array($token, $request->getSession()->get(self::MINE, []), true)) {
            $this->attachExport($job, $token, $user);
        }

        return $this->redirectToRoute($fromSignup ? 'bdoh_data_measure_export_signup' : 'bdoh_data_measure_export_status', $status);
    }

    /**
     * Un export sans compte demandé depuis ce navigateur (MINE) rejoint le compte qui s'y connecte : par la page de
     * téléchargement, « Se connecter » vaut comme « Créer un compte ». Un lien d'export qui circule ne rejoint pas le
     * compte de qui l'ouvre.
     */
    private function claimIfMine(Request $request, Job $job, string $token): void
    {
        $user = $this->getUser();
        if ($user instanceof Utilisateur && $this->exportFiles->isAnonymous($token)
            && in_array($token, $request->getSession()->get(self::MINE, []), true)) {
            $this->attachExport($job, $token, $user);
        }
    }

    /**
     * Le formulaire d'inscription de la page d'attente, pour un visiteur sans compte devant un export sans compte qui
     * n'a pas encore rejoint de compte ; null sinon.
     */
    private function signupForm(Request $request, int $id, string $token): ?FormInterface
    {
        if ($this->getUser() !== null || !$this->exportFiles->isAnonymous($token)) {
            return null;
        }

        return $this->createForm(NewUtilisateurType::class, new Utilisateur(), [
            'locale' => $request->getSession()->get('_locale') ?? 'fr',
            'action' => $this->generateUrl('bdoh_data_measure_export_account', ['id' => $id, 'token' => $token]),
        ]);
    }

    /**
     * L'export sans compte d'un jeton rejoint le compte créé depuis sa page d'attente : son lien vaut 7 jours, et ses
     * lignes d'historique prennent ce compte, pour les statistiques des gestionnaires. Une tâche qui attend ou se fait
     * les écrira à sa fin avec ce compte, d'après la marque (AbstractExportCommand). Finie, ses lignes, écrites entre
     * son début et sa fin, prennent le compte ici : la file n'exécute qu'un export à la fois, si bien que dans cette
     * fenêtre, les lignes sans auteur de ses chroniques sont les siennes. Une tâche qui finit entre-temps est rattrapée
     * par l'une ou l'autre voie, qui ne touchent toutes deux que des lignes sans auteur.
     */
    private function attachExport(Job $job, string $token, Utilisateur $user): void
    {
        $this->exportFiles->claim($token, $user->getId());
        // La tâche porte désormais le compte, comme un export fait connecté : « Mes téléchargements » la retrouve
        $this->getEm()->getRepository(Job::class)->relate($job, $user);
        $this->getEm()->refresh($job);
        if (!$job->isFinished() || $job->getStartedAt() === null) {
            return;
        }
        $this->getEm()->getConnection()->executeStatement(
            "UPDATE historique SET auteur_id = :user WHERE dtype = 'donneesExport' AND auteur_id IS NULL
               AND date BETWEEN :start AND :end AND chronique_id IN (:chroniques)",
            [
                'user'       => $user->getId(),
                'start'      => (clone $job->getStartedAt())->modify('-1 second')->format('Y-m-d H:i:s'),
                'end'        => (clone ($job->getClosedAt() ?? new \DateTime()))->modify('+1 second')->format('Y-m-d H:i:s'),
                'chroniques' => $this->chroniqueIdsOf($job),
            ],
            ['chroniques' => ArrayParameterType::INTEGER]
        );
    }

    /**
     * Les chroniques d'une tâche d'export qui existent encore : une chronique supprimée depuis ne se retrouve plus.
     *
     * @return Chronique[]
     */
    private function chroniquesOf(Job $job): array
    {
        return array_values(array_filter(array_map(
            fn (int $chroniqueId) => $this->getEm()->find(Chronique::class, $chroniqueId),
            $this->chroniqueIdsOf($job)
        )));
    }

    /**
     * « Mes téléchargements », au menu sous le nom du compte (Lou, 2026-12-12 et 14 ; dev/differences.md, « Mes
     * téléchargements ») : les exports du compte, du plus récent au plus ancien, ce qu'ils contiennent, leur lien tant
     * qu'il vaut, et « Relancer », qui refait un export fini sur les données du jour. Le but, dit par Lou : que
     * télécharger avec un compte soit le plus simple possible, pour donner envie d'en créer un sans forcer ni tromper.
     * Les exports de tous les observatoires, chacun sous l'adresse du sien.
     */
    #[Route('/mesure/exports', name: 'bdoh_data_measure_export_history', methods: ['GET'])]
    #[IsGranted('ROLE_USER')]
    public function historyAction(): Response
    {
        $exports = array_map(
            fn (Job $job) => $this->historyEntry($job),
            $this->getEm()->getRepository(Job::class)->findExportsOf($this->getUser(), self::HISTORY_SIZE)
        );

        return $this->render('@IrsteaBdohConsult/Export/history.html.twig', [
            'exports'  => $exports,
            'keepDays' => ExportFiles::KEEP_DAYS,
            'size'     => self::HISTORY_SIZE,
        ]);
    }

    /**
     * Refait un export du compte, fini, expiré ou en échec, sur les données du jour : les mêmes chroniques, la même
     * période, le même type, le même format, le même fuseau. Les mêmes règles qu'un export demandé depuis la fenêtre :
     * le droit de télécharger chaque chronique, les conditions acceptées pour une chronique en accès restreint, le
     * volume permis avec un compte.
     */
    #[Route('/mesure/exports/{id}/again', name: 'bdoh_data_measure_export_again', requirements: ['id' => '\\d{1,18}'], methods: ['POST'])]
    #[IsGranted('ROLE_USER')]
    public function againAction(Request $request, int $id): Response
    {
        $history = $this->redirectToRoute('bdoh_data_measure_export_history');
        $user = $this->getUser();
        $job = $this->getEm()->find(Job::class, $id);
        $repository = $this->getEm()->getRepository(Job::class);
        if ($job === null || !str_starts_with($job->getCommand(), 'bdoh:export:') || !$repository->isRelatedTo($job, $user)) {
            throw new NotFoundHttpException();
        }
        if (!$this->isCsrfTokenValid('export_again_' . $id, (string) $request->request->get('_csrf_token'))) {
            return $this->refuse($request, 'measure.export.history.invalidForm');
        }
        $entry = $this->historyEntry($job);
        if (!$entry['canAgain']) {
            return $this->refuse($request, 'measure.export.history.cannot');
        }
        if ($entry['restricted'] && !$request->request->getBoolean('termsOfUses')) {
            return $this->refuse($request, 'measure.export.history.terms');
        }

        ['type' => $type, 'step' => $step, 'begin' => $begin, 'end' => $end, 'options' => $options] = $this->exportArguments($job);
        $beginDate = new \DateTime($begin);
        $endDate = new \DateTime($end);
        $chroniques = $entry['chroniques'];
        $computed = \in_array($type, ['mean', 'cumulative'], true);
        $pas = $computed ? $this->getEm()->find(PasEchantillonnage::class, (int) $step) : null;
        if ($computed && $pas === null) {
            return $this->refuse($request, 'measure.export.history.cannot');
        }
        $limit = $computed ? $this->computedMax : $this->readMax;
        $volume = $this->volume(['exportType' => $type, 'instantStep' => $step, 'meanCumulStep' => $pas], $chroniques, $beginDate, $endDate, $limit);
        if ($volume > $limit) {
            return $this->refuse($request, 'measure.export.tooLarge', [
                '%volume%' => number_format($volume, 0, ',', ' '),
                '%max%'    => number_format($limit, 0, ',', ' '),
                '%what%'   => $this->getTranslator()->trans('measure.export.values.' . ($computed ? 'computed' : 'read')),
            ]);
        }

        $timezone = trim($options['timezone'] ?? '', "'");
        $token = $this->exportFiles->newToken();
        $this->jobManager->enqueueExport(
            $user,
            $type,
            $options['format'] ?? 'bdoh',
            $beginDate,
            $endDate,
            $chroniques,
            $this->exportFiles->path($token),
            $step,
            new \DateTimeZone($timezone === '' ? '+00:00' : $timezone),
            $this->isLocaleEn() ? 'en' : 'fr'
        );
        $request->getSession()->getFlashBag()->add('info', $this->getTranslator()->trans('measure.export.history.queued'));

        return $history;
    }

    /**
     * Une ligne de « Mes téléchargements » : ce qu'exporte la tâche (describe), son état, son lien et jusqu'à quand il
     * vaut, l'observatoire dont l'adresse porte ses pages, et si « Relancer » vaut pour elle.
     */
    private function historyEntry(Job $job): array
    {
        $token = $this->tokenOf($job);
        $state = $this->stateOf($job, $token);
        $described = $this->describe($job);
        $chroniques = $described['chroniques'];
        $complete = $chroniques && \count($chroniques) === \count($this->chroniqueIdsOf($job));
        $allowed = $complete && array_reduce($chroniques, fn (bool $ok, Chronique $c) => $ok && $this->authChecker->isGranted('DOWNLOAD', $c), true);
        $arguments = $this->exportArguments($job);

        return $described + [
            'id'         => $job->getId(),
            'token'      => $token,
            'state'      => $state,
            'createdAt'  => $job->getCreatedAt(),
            'expiresAt'  => $state === 'finished' ? $this->exportFiles->expiresAt($token) : null,
            'slug'       => $chroniques ? $chroniques[0]->getObservatoire()->getSlug() : null,
            'missing'    => !$complete,
            'restricted' => (bool) array_filter($chroniques, fn (Chronique $c) => !$c->getEstVisible()),
            'canAgain'   => \in_array($state, ['finished', 'expired', 'failed'], true) && $allowed
                && $arguments['begin'] !== null && $arguments['end'] !== null,
        ];
    }

    /**
     * Le jeton de l'archive d'une tâche, lu dans son chemin (--write-to) ; null pour un export d'avant le portage.
     */
    private function tokenOf(Job $job): ?string
    {
        $path = $this->exportArguments($job)['options']['write-to'] ?? '';

        return preg_match('/^([0-9a-f]{32})\.zip$/', basename($path), $match) ? $match[1] : null;
    }

    /**
     * La page de téléchargement d'un export, avec, sans compte, le formulaire d'inscription (signupForm) ou le code
     * qu'attend la demande de connexion de ce navigateur (pending).
     */
    private function renderStatus(Request $request, Job $job, int $id, string $token, ?FormInterface $form, ?array $pending = null, int $code = Response::HTTP_OK): Response
    {
        $state = $this->stateOf($job, $token);
        $user = $this->getUser();
        $owner = $this->exportFiles->ownerOf($token);

        // Sans compte, le temps qui reste au lien, en minutes entamées (ExportFiles)
        $expiresAt = $this->exportFiles->expiresAt($token);

        return $this->render('@IrsteaBdohConsult/Export/status.html.twig', $this->describe($job) + [
            'id'          => $id,
            'token'       => $token,
            'state'       => $state,
            'size'        => $state === 'finished' ? $this->humanSize(filesize($this->exportFiles->path($token))) : null,
            'keepDays'    => ExportFiles::KEEP_DAYS,
            'anonymous'   => $this->exportFiles->isAnonymous($token),
            'minutesLeft' => $expiresAt === null ? null : max(1, (int) ceil(($expiresAt - time()) / 60)),
            // Le formulaire renvoyé avec ses erreurs : il reste ouvert
            'withAccount' => $form !== null && $form->isSubmitted(),
            'signupForm'  => $form?->createView(),
            // La demande de connexion de ce navigateur (« pending » est l'export qui attend ou se fait, dans la page)
            'loginPending' => $pending,
            'owned'       => $owner !== null,
            'mine'        => $owner !== null && $user instanceof Utilisateur && $owner === $user->getId(),
            // La seconde étape de « Créer un compte et exporter » (signupAction)
            'twoSteps'    => $request->query->getInt('step') === 2,
        ], new Response('', $code));
    }

    /**
     * La page de création du compte qui précède la page de téléchargement (signupAction).
     */
    private function renderSignup(Job $job, int $id, string $token, ?FormInterface $form, ?array $pending, int $code = Response::HTTP_OK): Response
    {
        return $this->render('@IrsteaBdohConsult/Export/signup.html.twig', $this->describe($job) + [
            'id'         => $id,
            'token'      => $token,
            'signupForm' => $form?->createView(),
            'pending'    => $pending,
        ], new Response('', $code));
    }

    /** @param ?string $token null pour un export sans archive à lui, d'avant le portage */
    private function stateOf(Job $job, ?string $token): string
    {
        if ($job->isFinished()) {
            return $token !== null && $this->exportFiles->isAvailable($token) ? 'finished' : 'expired';
        }
        if ($job->isRunning()) {
            return 'running';
        }

        return $job->isPending() || $job->isNew() ? 'waiting' : 'failed';
    }

    /**
     * Ce qu'exporte une tâche, pour la page de téléchargement et la page de création du compte qui la précède.
     */
    private function describe(Job $job): array
    {
        $chroniques = $this->chroniquesOf($job);
        $arguments = $this->exportArguments($job);
        $step = null;
        if ($arguments['type'] === 'instantaneous' && $arguments['step'] !== null) {
            $step = $this->getTranslator()->trans('measure.export.status.minutes', ['%count%' => (int) $arguments['step']]);
        } elseif ($arguments['step'] !== null
            && ($pas = $this->getEm()->find(PasEchantillonnage::class, (int) $arguments['step'])) !== null) {
            $step = $this->isLocaleEn() ? $pas->getLibelleEn() : $pas->getLibelle();
        }
        $timezone = trim($arguments['options']['timezone'] ?? '', "'");

        return [
            'chroniques' => $chroniques,
            'type'       => $arguments['type'],
            'step'       => $step,
            'begin'      => $arguments['begin'] ? new \DateTime($arguments['begin']) : null,
            'end'        => $arguments['end'] ? new \DateTime($arguments['end']) : null,
            'timezone'   => $timezone === '' || $timezone === '+00:00' ? '' : $timezone,
            'format'     => ucfirst($arguments['options']['format'] ?? 'bdoh'),
        ];
    }

    /**
     * L'archive d'un export. Le lien peut circuler : une chronique cachée redemande son droit à qui l'ouvre.
     */
    #[Route('/mesure/export/{id}/{token}/file', name: 'bdoh_data_measure_export_file', requirements: ['id' => '\\d{1,18}', 'token' => '[0-9a-f]{32}'], methods: ['GET'])]
    public function fileAction(int $id, string $token): Response
    {
        $job = $this->findExportJob($id, $token);

        // D'après les arguments de la tâche : une chronique supprimée depuis ne se retrouve plus parmi ses entités liées
        $chroniques = [];
        foreach ($this->chroniqueIdsOf($job) as $chroniqueId) {
            $chronique = $this->getEm()->find(Chronique::class, $chroniqueId);
            if ($chronique === null || !$this->authChecker->isGranted('DOWNLOAD', $chronique)) {
                throw $this->createAccessDeniedException();
            }
            $chroniques[] = $chronique;
        }

        if (!$job->isFinished() || !$this->exportFiles->isAvailable($token)) {
            throw new NotFoundHttpException();
        }

        return (new BinaryFileResponse($this->exportFiles->path($token)))
            ->setContentDisposition('attachment', $this->archiveName($job, $chroniques));
    }

    /**
     * Le nom de l'archive dit ce qu'elle contient (dev/plans/2026-11-13_fair-exports.md ; forme revue avec Lou le
     * 2026-11-16, dev/plans/2026-11-16_before-kit.md, « Le nom de l'archive ») : des champs « clé-valeur » séparés par
     * « _ », la clé étant ce qui précède le premier « - » ; dans une valeur, rien que des lettres, des chiffres et « - »
     * (ni point, qui se lit comme une extension, ni « + », qui devient une espace dans une adresse) ; des dates
     * compactes (ISO 8601 de base). La station et la chronique en deux champs ; « n-12 » pour plusieurs chroniques.
     * Le nom n'a qu'à être lisible et sûr : les codes exacts sont dans le README. Par exemple
     * BDOH-export_obs-DRAIX_sta-LAVAL_chr-Q_type-identical_format-csv_period-20200101-20241231_on-20261116.zip.
     *
     * @param Chronique[] $chroniques
     */
    private function archiveName(Job $job, array $chroniques): string
    {
        $safe = fn (string $text) => trim(preg_replace('/[^A-Za-z0-9-]+/', '-', $text), '-') ?: 'x';
        ['type' => $type, 'step' => $value, 'begin' => $begin, 'end' => $end, 'options' => $options] = $this->exportArguments($job);
        $step = null;
        if ($value !== null) {
            if ($type === 'instantaneous') {
                $step = (int) $value . 'min';
            } elseif (($pas = $this->getEm()->find(PasEchantillonnage::class, (int) $value)) !== null) {
                $step = $pas->getUnite() === 'event' ? 'event' : $pas->getValeur() . $pas->getUnite();
            }
        }
        $date = fn (?string $value) => $value ? (new \DateTime($value))->format('Ymd') : 'x';
        $parts = ['BDOH-export', 'obs-' . $safe($chroniques ? $chroniques[0]->getObservatoire()->getSlug() : 'x')];
        if (count($chroniques) === 1) {
            $parts[] = 'sta-' . $safe($chroniques[0]->getStation()->getCode());
            $parts[] = 'chr-' . $safe($chroniques[0]->getCode());
        } else {
            $parts[] = 'n-' . count($chroniques);
        }
        $parts[] = 'type-' . $safe($type);
        if ($step !== null) {
            $parts[] = 'step-' . $safe($step);
        }
        $parts[] = 'format-' . $safe($options['format'] ?? 'bdoh');
        $parts[] = 'period-' . $date($begin) . '-' . $date($end);
        $parts[] = 'on-' . ($job->getClosedAt() ?? $job->getCreatedAt() ?? new \DateTime())->format('Ymd');

        return implode('_', $parts) . '.zip';
    }

    /**
     * La taille d'une archive, pour la page d'attente : « 1,2 Mo », « 340 ko » (« 1.2 MB » en anglais).
     */
    private function humanSize(int $bytes): string
    {
        $en = $this->isLocaleEn();
        [$value, $unit] = $bytes >= 1048576 ? [$bytes / 1048576, $en ? 'MB' : 'Mo'] : [max(1, $bytes / 1024), $en ? 'kB' : 'ko'];

        return number_format($value, $value < 10 ? 1 : 0, $en ? '.' : ',', $en ? ',' : "\u{a0}") . "\u{a0}" . $unit;
    }

    /**
     * Ce que dit une tâche d'export : son type, son pas (les minutes d'une interpolation, l'identifiant du pas d'une
     * moyenne ou d'un cumul), le début, la fin et ses options. Ses arguments valent [pas de temps,] début, fin,
     * chroniques…, options.
     *
     * @return array{type: string, step: ?string, begin: ?string, end: ?string, options: array<string, string>}
     */
    private function exportArguments(Job $job): array
    {
        $type = substr($job->getCommand(), strlen('bdoh:export:'));
        $positional = [];
        $options = [];
        $args = array_map('strval', $job->getArgs());
        foreach ($args as $k => $argument) {
            if (str_starts_with($argument, '--')) {
                $options[substr($argument, 2)] = $args[$k + 1] ?? '';
            } elseif (!$options) {
                $positional[] = $argument;
            }
        }
        $step = $type !== 'identical' && $positional ? array_shift($positional) : null;

        return ['type' => $type, 'step' => $step, 'begin' => $positional[0] ?? null, 'end' => $positional[1] ?? null, 'options' => $options];
    }

    /**
     * Les chroniques d'une tâche d'export : ses arguments valent [pas de temps,] début, fin, chroniques…, options.
     *
     * @return int[]
     */
    private function chroniqueIdsOf(Job $job): array
    {
        $ids = [];
        $dates = 0;
        foreach ($job->getArgs() as $argument) {
            $argument = (string) $argument;
            if (str_starts_with($argument, '--')) {
                break;
            }
            if ($dates === 2) {
                $ids[] = (int) $argument;
            } elseif (!ctype_digit($argument)) {
                ++$dates;
            }
        }

        return $ids;
    }

    /**
     * La tâche d'un export, si le jeton est bien le sien.
     */
    private function findExportJob(int $id, string $token): Job
    {
        $job = $this->getEm()->find(Job::class, $id);
        if ($job === null || !\in_array($this->exportFiles->path($token), $job->getArgs(), true)) {
            throw new NotFoundHttpException();
        }

        return $job;
    }

    /**
     * Le volume d'une demande : les valeurs qu'elle écrirait, toutes chroniques réunies. À l'identique, les mesures de
     * la période ; en valeurs interpolées, les pas de la période demandée, que l'export écrit tous, lacunes comprises ;
     * en moyenne ou en cumul, les pas de la période où la chronique a des mesures, une seule valeur pour le pas
     * « événement ».
     *
     * @param Chronique[] $chroniques
     * @param int         $limit      le seuil à comparer : à l'identique, les mesures ne se comptent en base que si
     *                                toutes celles des chroniques le dépassent
     */
    private function volume(array $params, array $chroniques, \DateTime $beginDate, \DateTime $endDate, int $limit): int
    {
        $steps = fn (int $seconds, int $step) => $seconds < 0 ? 0 : intdiv($seconds, $step) + 1;
        switch ($params['exportType']) {
            case 'instantaneous':
                return \count($chroniques)
                    * $steps($endDate->getTimestamp() - $beginDate->getTimestamp(), 60 * max(1, (int) $params['instantStep']));
            case 'mean':
            case 'cumulative':
                /** @var PasEchantillonnage $step */
                $step = $params['meanCumulStep'];
                $utc = new \DateTimeZone('UTC');
                $total = 0;
                foreach ($chroniques as $chronique) {
                    if (!$chronique->getDateDebutMesures() || !$chronique->getDateFinMesures()) {
                        continue;
                    }
                    $first = max($beginDate->getTimestamp(), (new \DateTime($chronique->getDateDebutMesures(), $utc))->getTimestamp());
                    $last = min($endDate->getTimestamp(), (new \DateTime($chronique->getDateFinMesures(), $utc))->getTimestamp());
                    if ($last >= $first) {
                        $total += $step->getUnite() === 'event' ? 1 : $steps($last - $first, max(1, $step->getApproxSecondes()));
                    }
                }

                return $total;
            default:
                $total = 0;
                foreach ($chroniques as $chronique) {
                    $total += (int) $chronique->getNbMesures();
                }

                return $total > $limit ? $this->getBdohRepo('Chronique')->countMeasuresBetween($chroniques, $beginDate, $endDate) : $total;
        }
    }

    private function refuse(Request $request, string $message, array $parameters = []): RedirectResponse
    {
        /** @var Session $session */
        $session = $request->getSession();
        $session->getFlashBag()->add('error', $this->getTranslator()->trans($message, $parameters));

        return $this->back($request);
    }

    private function back(Request $request): RedirectResponse
    {
        return new RedirectResponse($request->headers->get('referer') ?: $this->generateUrl('bdoh_home'));
    }

    /**
     * @throws \Symfony\Component\Validator\Exception\MissingOptionsException
     * @throws \Symfony\Component\OptionsResolver\Exception\InvalidOptionsException
     * @throws \Symfony\Component\Validator\Exception\InvalidOptionsException
     * @throws \Symfony\Component\Validator\Exception\ConstraintDefinitionException
     *
     * @return FormInterface
     */
    private function createExportForm()
    {
        $dateOptions = [
            'widget'         => 'single_text',
            'format'         => DateTimeType::HTML5_FORMAT,
            'model_timezone' => 'UTC',
            'view_timezone'  => 'UTC',
            'constraints'    => [new NotBlank()],
        ];

        return $this->formFactory
            ->createNamedBuilder('', FormType::class, null, ['csrf_protection' => false])
            ->add('beginDate', DateTimeType::class, $dateOptions)
            ->add('endDate', DateTimeType::class, $dateOptions)
            ->add(
                'exportFormat',
                ChoiceType::class,
                [
                    'choices'     => [
                        'Bdoh'  => 'Bdoh',
                        'Qtvar' => 'Qtvar',
                        'Csv'   => 'Csv',
                    ],
                    'constraints' => [new NotBlank()],
                ]
            )
            ->add(
                'exportType',
                ChoiceType::class,
                [
                    'choices'     => [
                        'identical'     => 'identical',
                        'instantaneous' => 'instantaneous',
                        'mean'          => 'mean',
                        'cumulative'    => 'cumulative',
                    ],
                    'constraints' => [new NotBlank()],
                ]
            )
            ->add(
                'instantStep',
                IntegerType::class,
                [
                    'constraints' => [
                        new NotBlank(),
                        new GreaterThan(0),
                        new LessThanOrEqual(1440),
                    ],
                ]
            )
            ->add(
                'meanCumulStep',
                EntityType::class,
                ['class' => PasEchantillonnage::class]
            )
            ->add(
                'timezone',
                IntegerType::class,
                [
                    'constraints' => [
                        new NotBlank(),
                        new GreaterThanOrEqual(-12),
                        new LessThanOrEqual(12),
                    ],
                ]
            )
            ->add(
                'chroniques',
                EntityType::class,
                [
                    'class'       => Chronique::class,
                    'multiple'    => true,
                    'constraints' => [new Count(['min' => 1])],
                ]
            )
            ->add('termsOfUses', CheckboxType::class, ['required' => false])
            // « Exporter et créer un compte » (Modal/export.html.twig) : la page d'attente ouvre le formulaire d'inscription
            ->add('account', CheckboxType::class, ['required' => false])
            ->getForm();
    }

    /**
     * @param FormInterface $form
     *
     * @return JsonResponse
     */
    private function reportFormErrors(FormInterface $form)
    {
        $msg = [
            'status'  => Response::HTTP_BAD_REQUEST,
            'message' => 'Bad request',
            'details' => [],
        ];

        foreach ($form->getErrors(true) as $error) {
            /** @var FormError $error */
            $path = $error->getOrigin()->getPropertyPath();
            $msg['details'][(string) $path] = [
                'message' => $error->getMessage(),
                'value'   => $error->getOrigin()->getViewData(),
            ];
        }

        return new JsonResponse($msg, $msg['status']);
    }

    /**
     * @param Request $request
     * @param Job     $job
     */
    private function reportJobToUser(Request $request, Job $job)
    {
        /** @var Session $session */
        $session = $request->getSession();
        $session->getFlashBag()->add(
            'info',
            $this->getTranslator()->trans('measure.export.job_queued(%job_id%)', ['%job_id%' => $job->getId()])
        );
    }
}
