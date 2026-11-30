<?php

declare(strict_types=1);

namespace DoctrineMigrations;

use Doctrine\DBAL\Schema\Schema;
use Doctrine\Migrations\AbstractMigration;

/**
 * Les barèmes techniques en double depuis la fusion d'OTHU (dev/differences.md, « Fusion d'OTHU dans BDOH ») : la
 * fusion a repris les trois barèmes sans observatoire d'OTHU (identite, lacune, manuel) sous de nouveaux identifiants,
 * au lieu de les rapprocher de ceux de la production, et la page des transformations les proposait deux fois (retour du
 * pré-essai, 30 novembre). merge.sql les rapproche désormais par leur nom ; cette migration corrige une base déjà
 * fusionnée, celle de la VM. Ailleurs, elle ne trouve rien à faire.
 *
 * Un barème technique n'a ni observatoire ni unités, et les fonctions de calcul le reconnaissent à son nom
 * (bdoh_transformed_mesures) : deux barèmes techniques de même nom sont interchangeables. Les valeurs des copies d'OTHU
 * suivent l'ancienne numérotation de ses qualités, qu'aucun calcul ne lit. Chaque copie (un barème technique dont un
 * plus ancien porte le nom) cède sa place au plus ancien : ce qui la cite (les barèmes d'une transformation,
 * l'historique) passe à lui, puis elle est retirée. Aucun calcul ne change.
 *
 * La table technical_scale_copies garde les copies entières, et ce qui les citait, pour le retour arrière ; elle se
 * supprime une fois la bascule éprouvée, comme station_point_rebuilt. La correspondance de la fusion (fusion_othu.id_map),
 * que le rôle de l'application ne lit pas sur la VM, garde les anciens identifiants : le retour arrière de la fusion
 * (unmerge.sql) retire par plages d'identifiants, et n'en a pas besoin.
 */
final class Version20261130120000 extends AbstractMigration
{
    public function getDescription(): string
    {
        return 'Retire les barèmes techniques en double laissés par la fusion d\'OTHU';
    }

    public function up(Schema $schema): void
    {
        $this->addSql("CREATE TABLE technical_scale_copies AS
            SELECT b.*, kept.id AS kept_id,
                   ARRAY(SELECT x.id FROM baremejeubareme x WHERE x.bareme_id = b.id ORDER BY x.id) AS baremejeubareme_ids,
                   ARRAY(SELECT h.id FROM historique h WHERE h.bareme_id = b.id ORDER BY h.id) AS historique_ids
              FROM bareme b
              JOIN LATERAL (SELECT min(o.id) AS id FROM bareme o
                             WHERE o.nom = b.nom AND o.id < b.id AND o.observatoire_id IS NULL
                               AND o.uniteentree_id IS NULL AND o.unitesortie_id IS NULL) kept ON kept.id IS NOT NULL
             WHERE b.observatoire_id IS NULL AND b.uniteentree_id IS NULL AND b.unitesortie_id IS NULL");
        $this->addSql('UPDATE baremejeubareme x SET bareme_id = c.kept_id FROM technical_scale_copies c WHERE x.bareme_id = c.id');
        $this->addSql('UPDATE historique h SET bareme_id = c.kept_id FROM technical_scale_copies c WHERE h.bareme_id = c.id');
        $this->addSql('DELETE FROM bareme WHERE id IN (SELECT id FROM technical_scale_copies)');
    }

    public function down(Schema $schema): void
    {
        $this->addSql('INSERT INTO bareme (id, nom, commentaire, uniteentree_id, observatoire_id, valeurs, datecreation, unitesortie_id)
            SELECT id, nom, commentaire, uniteentree_id, observatoire_id, valeurs, datecreation, unitesortie_id
              FROM technical_scale_copies');
        $this->addSql('UPDATE baremejeubareme x SET bareme_id = c.id FROM technical_scale_copies c WHERE x.id = ANY (c.baremejeubareme_ids)');
        $this->addSql('UPDATE historique h SET bareme_id = c.id FROM technical_scale_copies c WHERE h.id = ANY (c.historique_ids)');
        $this->addSql('DROP TABLE technical_scale_copies');
    }
}
