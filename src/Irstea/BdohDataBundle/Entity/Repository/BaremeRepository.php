<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohDataBundle\Entity\Repository;

/**
 * Class BaremeRepository.
 */
use Doctrine\DBAL\Types\Type;
use Doctrine\ORM\QueryBuilder;
use Irstea\BdohDataBundle\Doctrine\DBAL\Types\BaremeType;

class BaremeRepository extends EntityRepository
{
    /**
     * Selects only entities linked to the current 'observatoire' for the list in Sonata Admin.
     *
     * @param mixed      $alias
     * @param mixed|null $indexBy
     *
     * @return \Doctrine\ORM\QueryBuilder
     */
    public function createQueryBuilder(string $alias = 'b', ?string $indexBy = null): QueryBuilder
    {
        return parent::createQueryBuilder($alias, $indexBy)
            ->where($alias . '.observatoire = :observatoire')
            ->setParameter('observatoire', $this->getCurrentObservatoire());
    }

    /**
     * @return \Doctrine\ORM\QueryBuilder
     */
    public function createOrderedQueryBuilder()
    {
        return parent::createQueryBuilder('b')->orderBy('b.dateCreation', 'DESC');
    }

    /**
     * @return array
     */
    public function findAll(): array
    {
        return $this->createOrderedQueryBuilder()->getQuery()->getResult();
    }

    /**
     * @param bool $includeTechnical
     *
     * @return array
     */
    public function securedFindAll($includeTechnical = true)
    {
        $where = 'b.observatoire = :observatoire';
        if ($includeTechnical) {
            $where .= ' OR b.observatoire IS NULL';
        }

        return $this->createOrderedQueryBuilder()
            ->andWhere($where)
            ->setParameter('observatoire', $this->getCurrentObservatoire())
            ->getQuery()->getResult();
    }

    /**
     * Les barèmes de l'observatoire courant qui portent ce nom, du plus ancien au plus récent : leur date d'import,
     * leurs unités, leur nombre de points, et s'ils sont la copie exacte des valeurs données (mêmes unités, mêmes
     * valeurs, comparées en nombres par PostgreSQL ; le commentaire ne compte pas). Les valeurs s'écrivent comme
     * BaremeType les écrirait en base (dev/differences.md, « Barèmes du même nom »).
     *
     * @param array $valeurs Les lignes du barème, comme Bareme::setValeurs les reçoit
     *
     * @return array<array{datecreation: string, entree: ?string, sortie: ?string, points: int, copie: bool}>
     */
    public function findSameName(string $nom, int $uniteEntreeId, int $uniteSortieId, array $valeurs): array
    {
        $connection = $this->getEntityManager()->getConnection();

        return $connection->fetchAllAssociative(
            'SELECT b.datecreation, ue.libelle AS entree, us.libelle AS sortie, array_length(b.valeurs, 1) AS points,
                    coalesce(b.uniteentree_id = :entree AND b.unitesortie_id = :sortie
                             AND b.valeurs = CAST(:valeurs AS double precision[]), false) AS copie
               FROM bareme b
               LEFT JOIN unite ue ON ue.id = b.uniteentree_id
               LEFT JOIN unite us ON us.id = b.unitesortie_id
              WHERE b.observatoire_id = :observatoire AND b.nom = :nom
              ORDER BY b.datecreation, b.id',
            [
                'observatoire' => $this->getCurrentObservatoire()->getId(),
                'nom'          => $nom,
                'entree'       => $uniteEntreeId,
                'sortie'       => $uniteSortieId,
                'valeurs'      => Type::getType(BaremeType::BAREME)->convertToDatabaseValue($valeurs, $connection->getDatabasePlatform()),
            ]
        );
    }

    /**
     * Returns all 'scales' entities that use the given unit.
     *
     * @param \Irstea\BdohDataBundle\Entity\Unite $unite
     *
     * @return array
     */
    public function findByUnite($unite)
    {
        return parent::createQueryBuilder('b')
            ->leftJoin('b.uniteEntree', 'ue')
            ->leftJoin('b.uniteSortie', 'us')
            ->where('ue = :unite or us = :unite')
            ->setParameter('unite', $unite)
            ->getQuery()
            ->getResult();
    }
}
