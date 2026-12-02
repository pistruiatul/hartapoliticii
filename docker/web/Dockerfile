# PHP 5.6 + Apache. The codebase needs PHP 5: it uses the mysql_* extension
# and ereg/split (both removed in PHP 7), and it ships WordPress 3.2.1 and
# Smarty 2.6.
FROM php:5.6-apache

# php:5.6 is based on Debian stretch, whose apt repos moved to archive.debian.org.
RUN sed -i -e 's|deb.debian.org|archive.debian.org|g' \
           -e 's|security.debian.org|archive.debian.org|g' \
           -e '/stretch-updates/d' /etc/apt/sources.list \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --no-install-recommends --allow-unauthenticated \
      libpng-dev libjpeg-dev libfreetype6-dev \
 && docker-php-ext-configure gd --with-png-dir=/usr --with-jpeg-dir=/usr --with-freetype-dir=/usr \
 && docker-php-ext-install -j"$(nproc)" gd mysql mysqli mbstring \
 && rm -rf /var/lib/apt/lists/*

COPY php.ini /usr/local/etc/php/conf.d/hartapoliticii.ini

# The app checks $_SERVER['SERVER_NAME'] == 'localhost' in several places.
RUN echo "ServerName localhost" > /etc/apache2/conf-available/servername.conf \
 && a2enconf servername \
 && a2enmod rewrite
