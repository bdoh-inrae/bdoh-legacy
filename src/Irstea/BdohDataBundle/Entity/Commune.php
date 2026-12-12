<?php
// SPDX-FileCopyrightText: The BDOH authors
// SPDX-License-Identifier: AGPL-3.0-or-later

namespace Irstea\BdohDataBundle\Entity;

use Symfony\Bridge\Doctrine\Validator\Constraints\UniqueEntity;

/**
 * Class Commune.
 */
#[UniqueEntity(fields: ['codePostal', 'codeInsee'], errorPath: 'codeInsee')]
class Commune
{
    /**
     * @var int
     */
    protected $id;

    /**
     * @var string
     */
    protected $nom;

    /**
     * @var string
     */
    protected $codePostal;

    /**
     * @var string
     */
    protected $codeInsee;

    /**
     * Get id.
     *
     * @return int
     */
    public function getId()
    {
        return $this->id;
    }

    /**
     * Set nom.
     *
     * @param string $nom
     */
    public function setNom($nom)
    {
        $this->nom = $nom;
    }

    /**
     * Get nom.
     *
     * @return string
     */
    public function getNom()
    {
        return $this->nom;
    }

    /**
     * Set codePostal.
     *
     * @param string $codePostal
     */
    public function setCodePostal($codePostal)
    {
        $this->codePostal = $codePostal;
    }

    /**
     * Get codePostal.
     *
     * @return string
     */
    public function getCodePostal()
    {
        return $this->codePostal;
    }

    /**
     * Set codeInsee.
     *
     * @param string $codeInsee
     */
    public function setCodeInsee($codeInsee)
    {
        $this->codeInsee = $codeInsee;
    }

    /**
     * Get codeInsee.
     *
     * @return string
     */
    public function getCodeInsee()
    {
        return $this->codeInsee;
    }

    /**
     * To String.
     *
     * @return string
     */
    public function __toString()
    {
        $ts = $this->getNom() ?? '';
        $cp = $this->getCodePostal();
        if ($cp) {
            $ts .= ' (' . $cp . ')';
        }

        return $ts;
    }

    /**
     * Get the 'departement' number of a 'commune' from its 'codePostal'.
     *
     * @return string
     */
    public function getDepartement()
    {
        return $this->codePostal ? substr($this->codePostal, 0, 2) : '';
    }
}
