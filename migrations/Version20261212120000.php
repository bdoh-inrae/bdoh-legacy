<?php

declare(strict_types=1);

namespace DoctrineMigrations;

use Doctrine\DBAL\Schema\Schema;
use Doctrine\Migrations\AbstractMigration;

/**
 * Deux retours des essais de décembre, sur Draix (ROADMAP.md, « Avant la réouverture », 3) :
 *
 * - Son adresse. Le nom d'un observatoire refaisait son slug, si bien que toutes ses pages changeaient d'adresse à
 *   chaque renommage, comme dans l'ancien, et que les liens venus d'ailleurs cassaient (DOI, fiches Theia, favoris).
 *   Le slug se fixe désormais à la création (Observatoire::setNom). Sa gestionnaire a renommé Draix « Draix-Bleone »
 *   sur la VM avant la correction : ses pages sont passées à /DRAIX-BLEONE/, et /DRAIX/ répond 404. Il retrouve DRAIX,
 *   son nom gardé. Ailleurs, rien à faire.
 * - Le logo d'INRAE deux fois parmi ses partenaires. Version20261123220000 a donné à ETNA, une unité d'INRAE, le logo
 *   d'INRAE, à côté d'INRAE lui-même. Il est retiré, s'il est encore celui qu'elle a posé ; le fichier reste en place,
 *   comme tout fichier déposé.
 *
 * Chaque changement s'inscrit dans `content_review_log`, la trace de la relecture (Version20261119120000), et le retour
 * arrière ne défait que ce qui n'a pas changé depuis.
 */
final class Version20261212120000 extends AbstractMigration
{
    private const LOG = 'content_review_log';
    private const ETNA_LOGO = 'uploads/DRAIX_ETNA-logo.png';

    public function getDescription(): string
    {
        return 'Rend à Draix son adresse, et retire le logo d\'INRAE posé sur ETNA';
    }

    public function up(Schema $schema): void
    {
        $this->addSql("WITH u AS (UPDATE observatoire SET slug = 'DRAIX'
                                   WHERE slug = 'DRAIX-BLEONE' AND NOT EXISTS (SELECT 1 FROM observatoire WHERE slug = 'DRAIX')
                                   RETURNING id)
                       INSERT INTO " . self::LOG . " (table_name, row_id, column_name, old_value, new_value)
                       SELECT 'observatoire', id, 'slug', 'DRAIX-BLEONE', 'DRAIX' FROM u");
        $this->addSql("WITH u AS (UPDATE partenaire SET pathlogo = NULL WHERE nom = 'ETNA' AND pathlogo = :logo RETURNING id)
                       INSERT INTO " . self::LOG . " (table_name, row_id, column_name, old_value, new_value)
                       SELECT 'partenaire', id, 'pathlogo', :logo, NULL FROM u", ['logo' => self::ETNA_LOGO]);
    }

    public function down(Schema $schema): void
    {
        $this->addSql("UPDATE observatoire o SET slug = 'DRAIX-BLEONE' FROM " . self::LOG . " l
                        WHERE l.table_name = 'observatoire' AND l.column_name = 'slug' AND l.new_value = 'DRAIX'
                          AND l.row_id = o.id AND o.slug = 'DRAIX'");
        $this->addSql("DELETE FROM " . self::LOG . " WHERE table_name = 'observatoire' AND column_name = 'slug' AND new_value = 'DRAIX'");
        $this->addSql("UPDATE partenaire p SET pathlogo = l.old_value FROM " . self::LOG . " l
                        WHERE l.table_name = 'partenaire' AND l.column_name = 'pathlogo' AND l.old_value = :logo
                          AND l.new_value IS NULL AND l.row_id = p.id AND p.pathlogo IS NULL", ['logo' => self::ETNA_LOGO]);
        $this->addSql("DELETE FROM " . self::LOG . " WHERE table_name = 'partenaire' AND column_name = 'pathlogo'
                        AND old_value = :logo AND new_value IS NULL", ['logo' => self::ETNA_LOGO]);
    }
}
