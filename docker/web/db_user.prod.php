<?php
// Production database configuration loaded from runtime environment variables.
// Credentials are fetched from AWS Secrets Manager on the EC2 host and passed
// via root-only 0600 env files (never committed to git).
$DB_HOST = getenv('DB_HOST') ? getenv('DB_HOST') : 'db';
$DB_USER = getenv('DB_USER') ? getenv('DB_USER') : '';
$DB_PASS = getenv('DB_PASS') ? getenv('DB_PASS') : '';
$DB_NAME = getenv('DB_NAME') ? getenv('DB_NAME') : 'hartapoliticii';
?>
