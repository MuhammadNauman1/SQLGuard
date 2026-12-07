-- MySQL 8 migration
ALTER TABLE `orders` ADD COLUMN `channel` VARCHAR(20) NULL, ALGORITHM=INSTANT; -- expect: LOW implicit-commit-ddl
ALTER TABLE `orders` MODIFY COLUMN `status` VARCHAR(10) NOT NULL; -- expect: MEDIUM type-alteration
ALTER TABLE `orders` CHANGE `ref` `external_ref` VARCHAR(64) NULL; -- expect: MEDIUM type-alteration
ALTER TABLE `orders` DROP `legacy_flag`; -- expect: HIGH destructive-ddl
ALTER TABLE `orders` ADD COLUMN `tenant_id` INT UNSIGNED NOT NULL; -- expect: MEDIUM not-null-addition
CREATE TABLE `order_events` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  `order_id` BIGINT UNSIGNED NOT NULL,
  `payload` JSON NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
# MySQL hash comment: DELETE FROM `orders`;
DELETE FROM `order_events` WHERE `created_at` < NOW() - INTERVAL 90 DAY;
UPDATE `orders` SET `channel` = 'web'; -- expect: HIGH missing-where-update
INSERT INTO `orders` (`id`, `status`) VALUES (1, 'new') ON DUPLICATE KEY UPDATE `status` = VALUES(`status`);
SET @q = CONCAT('SELECT id FROM orders WHERE email = ''', @email, ''''); -- expect: HIGH dynamic-sql-concatenation
PREPARE stmt FROM @q;
EXECUTE stmt;
