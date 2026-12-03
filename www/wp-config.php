<?php
/**
 * The base configurations of the WordPress.
 *
 * This file has the following configurations: MySQL settings, Table Prefix,
 * Secret Keys, WordPress Language, and ABSPATH. You can find more information by
 * visiting {@link http://codex.wordpress.org/Editing_wp-config.php Editing
 * wp-config.php} Codex page. You can get the MySQL settings from your web host.
 *
 * This file is used by the wp-config.php creation script during the
 * installation. You don't have to use the web site, you can just copy this file
 * to "wp-config.php" and fill in the values.
 *
 * @package WordPress
 */

/** WordPress absolute path to the Wordpress directory. */
if ( !defined('ABSPATH') )
	define('ABSPATH', dirname(__FILE__) . '/');

require_once(ABSPATH . '/secret/db_user.php');

// Trust TLS termination from Caddy/CloudFront reverse proxy.
if (!empty($_SERVER['HTTP_X_FORWARDED_PROTO']) && $_SERVER['HTTP_X_FORWARDED_PROTO'] === 'https') {
	$_SERVER['HTTPS'] = 'on';
}

if (getenv('WP_HOME')) {
	define('WP_HOME', getenv('WP_HOME'));
}
if (getenv('WP_SITEURL')) {
	define('WP_SITEURL', getenv('WP_SITEURL'));
}
if (getenv('HP_READ_ONLY')) {
	define('DISABLE_WP_CRON', true);
}

// ** MySQL settings - You can get this info from your web host ** //
/** The name of the database for WordPress */

if ($_SERVER['SERVER_NAME'] == 'localhost' ||
    $_SERVER['SERVER_NAME'] == 'zen.dev') {
  define('DB_NAME', $DB_NAME);
	/** MySQL database username */
  define('DB_USER', $DB_USER);
  /** MySQL database password */
  define('DB_PASSWORD', $DB_PASS);
  /** MySQL hostname */
  define('DB_HOST', $DB_HOST);

} else {
  define('DB_NAME', $DB_NAME);

  /** MySQL database username */
  define('DB_USER', $DB_USER);
  /** MySQL database password */
  define('DB_PASSWORD', $DB_PASS);
  /** MySQL hostname */
  define('DB_HOST', $DB_HOST);
}

/** Database Charset to use in creating database tables. */
define('DB_CHARSET', 'utf8');

/** The Database Collate type. Don't change this if in doubt. */
define('DB_COLLATE', '');

/**#@+
 * Authentication Unique Keys.
 *
 * Change these to different unique phrases!
 * You can generate these using the {@link http://api.wordpress.org/secret-key/1.1/ WordPress.org secret-key service}
 *
 * @since 2.6.0
 */
define('AUTH_KEY', getenv('WP_AUTH_KEY') ? getenv('WP_AUTH_KEY') : 'put your unique phrase here');
define('SECURE_AUTH_KEY', getenv('WP_SECURE_AUTH_KEY') ? getenv('WP_SECURE_AUTH_KEY') : 'put your unique phrase here');
define('LOGGED_IN_KEY', getenv('WP_LOGGED_IN_KEY') ? getenv('WP_LOGGED_IN_KEY') : 'put your unique phrase here');
define('NONCE_KEY', getenv('WP_NONCE_KEY') ? getenv('WP_NONCE_KEY') : 'put your unique phrase here');
define('AUTH_SALT', getenv('WP_AUTH_SALT') ? getenv('WP_AUTH_SALT') : 'put your unique phrase here');
define('SECURE_AUTH_SALT', getenv('WP_SECURE_AUTH_SALT') ? getenv('WP_SECURE_AUTH_SALT') : 'put your unique phrase here');
define('LOGGED_IN_SALT', getenv('WP_LOGGED_IN_SALT') ? getenv('WP_LOGGED_IN_SALT') : 'put your unique phrase here');
define('NONCE_SALT', getenv('WP_NONCE_SALT') ? getenv('WP_NONCE_SALT') : 'put your unique phrase here');
/**#@-*/

/**
 * WordPress Database Table prefix.
 *
 * You can have multiple installations in one database if you give each a unique
 * prefix. Only numbers, letters, and underscores please!
 */
$table_prefix  = 'wp_';

/**
 * WordPress Localized Language, defaults to English.
 *
 * Change this to localize WordPress.  A corresponding MO file for the chosen
 * language must be installed to wp-content/languages. For example, install
 * de.mo to wp-content/languages and set WPLANG to 'de' to enable German
 * language support.
 */
define ('WPLANG', '');

/* That's all, stop editing! Happy blogging. */

/** Sets up WordPress vars and included files. */
require_once(ABSPATH . 'wp-settings.php');

?>
