-- Post-import production hardening script for Harta Politicii.
-- Run once after importing a production dump into MariaDB:
--   docker compose -f /opt/hartapoliticii/docker/compose.prod.yml exec -T \
--     -e MYSQL_PWD="$DB_ROOT_PASS" db mysql -u root hartapoliticii < /opt/hartapoliticii/infra/scripts/scrub-prod-db.sql

-- 1. Point WordPress URLs to HTTPS canonical domain and disable comments/registration/plugins.
UPDATE wp_options SET option_value = 'https://hartapoliticii.ro' WHERE option_name IN ('siteurl', 'home');
UPDATE wp_options SET option_value = '0' WHERE option_name = 'users_can_register';
UPDATE wp_options SET option_value = 'closed' WHERE option_name IN ('default_comment_status', 'default_ping_status');
UPDATE wp_options SET option_value = 'a:0:{}' WHERE option_name = 'active_plugins';
UPDATE wp_posts SET comment_status = 'closed', ping_status = 'closed';

-- 2. Scrub user PII and password hashes so even SELECT-only SQLi cannot leak credentials/emails.
UPDATE wp_users
SET user_pass = CONCAT('DISABLED_', MD5(CONCAT(ID, RAND()))),
    user_email = CONCAT('user', ID, '@redacted.invalid'),
    user_activation_key = '';

UPDATE wp_comments
SET comment_author_email = '',
    comment_author_IP = '0.0.0.0';

-- 3. Remove legacy third-party API keys or tokens stored in wp_options.
DELETE FROM wp_options
WHERE option_name LIKE '%api_key%'
   OR option_name LIKE '%secret%'
   OR option_name LIKE '%social_connect%'
   OR option_name LIKE 'wordpress_api_key';

-- 4. Clear historical visitor IPs and moderation queues.
TRUNCATE TABLE log_searches;
TRUNCATE TABLE moderation_queue;
