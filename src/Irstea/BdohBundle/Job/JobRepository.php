<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohBundle\Job;

use Doctrine\DBAL\ArrayParameterType;
use Doctrine\ORM\EntityRepository;

/**
 * Les requêtes de JMS JobQueue dont BDOH se sert, sur les mêmes tables.
 */
class JobRepository extends EntityRepository
{
    /**
     * La tâche ouverte (en attente ou en cours) de cette commande pour cette entité, s'il y en a une.
     *
     * @throws \Doctrine\ORM\NonUniqueResultException s'il y en a plusieurs, comme JMS
     */
    public function findOpenJobForRelatedEntity($command, $relatedEntity)
    {
        return $this->findJobForRelatedEntity($command, $relatedEntity, [Job::STATE_RUNNING, Job::STATE_PENDING, Job::STATE_NEW]);
    }

    public function findJobForRelatedEntity($command, $relatedEntity, array $states = [])
    {
        $em = $this->getEntityManager();
        $metadata = $em->getClassMetadata(get_class($relatedEntity));
        $id = $metadata->getIdentifierValues($relatedEntity);
        asort($id);

        $sql = 'SELECT j.id FROM jms_jobs j INNER JOIN jms_job_related_entities r ON r.job_id = j.id
                 WHERE r.related_class = :class AND r.related_id = :id AND j.command = :command';
        $params = ['class' => $metadata->getName(), 'id' => json_encode($id), 'command' => $command];
        $types = [];
        if ($states) {
            $sql .= ' AND j.state IN (:states)';
            $params['states'] = $states;
            $types['states'] = ArrayParameterType::STRING;
        }
        $ids = $em->getConnection()->fetchFirstColumn($sql, $params, $types);
        if (\count($ids) > 1) {
            throw new \Doctrine\ORM\NonUniqueResultException();
        }

        return $ids ? $this->find($ids[0]) : null;
    }

    /**
     * Les exports d'une entité liée, un compte (ExportController::historyAction), du plus récent au plus ancien.
     *
     * @return Job[]
     */
    public function findExportsOf(object $relatedEntity, int $limit): array
    {
        [$class, $id] = $this->relatedKey($relatedEntity);
        $ids = $this->getEntityManager()->getConnection()->fetchFirstColumn(
            "SELECT j.id FROM jms_jobs j INNER JOIN jms_job_related_entities r ON r.job_id = j.id
              WHERE r.related_class = :class AND r.related_id = :id AND j.command LIKE 'bdoh:export:%'
              ORDER BY j.id DESC LIMIT " . max(1, $limit),
            ['class' => $class, 'id' => $id]
        );

        return array_values(array_filter(array_map(fn ($jobId) => $this->find($jobId), $ids)));
    }

    /**
     * Si une tâche a cette entité liée.
     */
    public function isRelatedTo(Job $job, object $relatedEntity): bool
    {
        [$class, $id] = $this->relatedKey($relatedEntity);

        return (bool) $this->getEntityManager()->getConnection()->fetchOne(
            'SELECT count(*) FROM jms_job_related_entities WHERE job_id = :job AND related_class = :class AND related_id = :id',
            ['job' => $job->getId(), 'class' => $class, 'id' => $id]
        );
    }

    /**
     * Lie une entité à une tâche déjà écrite, si elle ne l'est pas : un export sans compte qui rejoint un compte.
     */
    public function relate(Job $job, object $relatedEntity): void
    {
        [$class, $id] = $this->relatedKey($relatedEntity);
        $this->getEntityManager()->getConnection()->executeStatement(
            'INSERT INTO jms_job_related_entities (job_id, related_class, related_id) VALUES (:job, :class, :id)
             ON CONFLICT DO NOTHING',
            ['job' => $job->getId(), 'class' => $class, 'id' => $id]
        );
    }

    /**
     * La classe et l'identifiant d'une entité tels que les écrit JobRelatedEntities::save.
     *
     * @return array{0: string, 1: string}
     */
    private function relatedKey(object $entity): array
    {
        $metadata = $this->getEntityManager()->getClassMetadata(get_class($entity));
        $id = $metadata->getIdentifierValues($entity);
        asort($id);

        return [$metadata->getName(), json_encode($id)];
    }

    /**
     * Les tâches d'une file qui n'ont pas encore commencé.
     */
    public function countWaiting(string $queue): int
    {
        return (int) $this->getEntityManager()->getConnection()->fetchOne(
            'SELECT count(*) FROM jms_jobs WHERE queue = :queue AND state IN (:new, :pending)',
            ['queue' => $queue, 'new' => Job::STATE_NEW, 'pending' => Job::STATE_PENDING]
        );
    }

    /**
     * La prochaine tâche à lancer : en attente, sans exécuteur, à son heure, hors des files
     * occupées ; par priorité, puis dans l'ordre d'arrivée.
     */
    public function findStartableJob(array $excludedQueues)
    {
        $builder = $this->createQueryBuilder('j')
            ->where('j.state = :state')
            ->andWhere('j.workerName IS NULL')
            ->andWhere('j.executeAfter < :now')
            ->orderBy('j.priority', 'ASC')
            ->addOrderBy('j.id', 'ASC')
            ->setMaxResults(1)
            ->setParameter('state', Job::STATE_PENDING)
            ->setParameter('now', new \DateTime(), 'datetime');
        if ($excludedQueues) {
            $builder->andWhere('j.queue NOT IN (:queues)')->setParameter('queues', $excludedQueues);
        }

        return $builder->getQuery()->getOneOrNullResult();
    }
}
