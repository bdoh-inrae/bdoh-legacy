<?php

declare(strict_types=1);

namespace DoctrineMigrations;

use Doctrine\DBAL\Schema\Schema;
use Doctrine\Migrations\AbstractMigration;

/**
 * L'ordre des partenaires sur l'accueil d'un observatoire, choisi par ses gestionnaires (Lou, 13 décembre 2026 ;
 * dev/differences.md, « L'ordre des partenaires ») : un rang par partenaire, modifiable dans la liste de
 * l'administration. Une colonne de plus, vide : tant qu'aucun rang n'est donné, l'accueil ne change pas. Le retour
 * arrière la retire, avec les rangs donnés depuis.
 */
final class Version20261213200000 extends AbstractMigration
{
    public function getDescription(): string
    {
        return "Le rang d'affichage d'un partenaire sur l'accueil de son observatoire";
    }

    public function up(Schema $schema): void
    {
        $this->addSql('ALTER TABLE partenaire ADD COLUMN display_order INTEGER');
        $this->addSql("COMMENT ON COLUMN partenaire.display_order IS 'Rang du partenaire sur l''accueil de son observatoire, choisi par ses gestionnaires ; sans rang, après les autres'");
    }

    public function down(Schema $schema): void
    {
        $this->addSql('ALTER TABLE partenaire DROP COLUMN display_order');
    }
}
