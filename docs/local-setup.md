# Local setup (macOS)

The whole stack runs in Docker, using Colima as the VM:

| Service | Image | Host port |
|---|---|---|
| `web` | `php:5.6-apache` + gd/mysql/mysqli/mbstring (`docker/web/Dockerfile`) | http://localhost:8080 |
| `db`  | `mariadb:10.6`, `sql_mode=''`, utf8 | `localhost:3306` (root / root) |

Why Docker: the code needs PHP 5.6 (it uses `mysql_*` and `ereg`), and
Homebrew only ships PHP 8. The data is a MySQL 5.5 dump, and MariaDB has
native arm64 images.

## 1. Install host dependencies

```sh
brew bundle            # colima, docker, docker-compose (see Brewfile)
```

For `docker compose` (with a space) to find the Homebrew plugin, add this to
`~/.docker/config.json`:

```json
{ "cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins"] }
```

## 2. Start Colima

```sh
colima start --cpu 2 --memory 4 --vm-type vz
docker info >/dev/null && echo "docker is up"
```

Colima doesn't auto-start after a reboot. Run `colima start` again, or use
`brew services start colima`.

## 3. Configure DB credentials

```sh
cp www/secret/db_user.php.sample www/secret/db_user.php
```

Edit `www/secret/db_user.php`:

```php
$DB_HOST = "db";            // the compose service name, not localhost
$DB_USER = "root";
$DB_PASS = "root";
$DB_NAME = "hartapoliticii";
```

## 4. Start the stack

```sh
docker compose up -d --build
docker compose ps                       # db should be "healthy"
docker compose exec web php -v          # PHP 5.6.x
```

## 5. Load data

**Real dump (preferred):** copy or symlink it into `db/dumps/`, which is
gitignored, then:

```sh
ln -s /path/to/hartapoliticii_pistruiatul.sql db/dumps/
bin/db-import db/dumps/hartapoliticii_pistruiatul.sql   # .sql.gz works too
```

The prod dump (~750 MB, Percona 5.7, utf8mb4) takes about 2.5 minutes to load
and creates 86 tables.

**Mock data (fallback):**

```sh
bin/db-import db/hartapoliticii_mock_data.sql
```

`bin/db-import` also rewrites WordPress `siteurl`/`home` to
`http://localhost:8080`. The dumps have them set to the old dev/prod hosts.

## 6. Open the site

http://localhost:8080

Use `localhost`, not `127.0.0.1`. The code checks `SERVER_NAME == 'localhost'`.

## Day to day

```sh
docker compose logs -f web      # PHP errors and Apache access log
bin/db-shell                    # MariaDB prompt
docker compose down             # stop containers (DB data is kept in a volume)
docker compose down -v          # stop and wipe the DB volume
colima stop
```

`www/` is bind-mounted, so edits show up on reload. Only rebuild
(`--build`) after changing `docker/web/`.

## Troubleshooting

- **"Could not connect"**: `www/secret/db_user.php` is missing, or
  `$DB_HOST` isn't `db`.
- **Smarty "`$cache_dir 'cache'` does not exist"**: `www/cache/` (tracked via
  `.gitkeep`) must exist and be writable. Run `mkdir -p www/cache && chmod 777 www/cache`.
- **Smarty "unable to write" errors**: `www/templates_c/` must be writable
  from the container. Run `chmod 777 www/templates_c`.
- **Import fails on `0000-00-00` dates**: the db container isn't running
  with `--sql-mode=` (check `docker-compose.yml`).
- **Blog/login redirects to zen.dev or the prod domain**: re-run the
  `wp_options` update from `bin/db-import`.
- **"Table … doesn't exist"**: expected with the mock dump for 2012+ pages.
  Use a real dump.
- **Port 8080 or 3306 already in use**: change the left side of `ports:` in
  `docker-compose.yml`.

## Known issues

- People photos (`www/images/people*/`) aren't in the repo, so person pages
  show the placeholder face. `tools/generate_people_thumbs.sh` mirrors them
  to and from the prod FTP host.
- `docker compose up --build` notes that buildx is missing and falls back to
  the legacy builder. This is harmless. `brew install docker-buildx` silences it.

## Legacy

`Vagrantfile` / `vagrant-provision.sh` are the original 2012 setup
(Ubuntu 10.04, php5). They're kept for reference but no longer maintained.
