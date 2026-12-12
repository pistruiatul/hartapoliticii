# AGENTS.md: Harta Politicii

Harta Politicii ("the politics map", hartapoliticii.ro) is a public database of Romanian politicians: their parliamentary activity, votes, party history, election results, news mentions and wealth declarations. The site UI and most identifiers are in **Romanian**.

The code is a legacy LAMP app, last actively developed 2012–2016.

## Hard constraints

- **PHP 5.6 only.** The app uses the `mysql_*` extension everywhere (100+ files), plus `ereg`/`split`. All of these were removed in PHP 7. Don't use PHP 7+ syntax (`??`, scalar type hints, return types, `[]` destructuring, etc.), and don't "modernize" DB calls piecemeal.
- **The host must be `localhost`.** `www/wp-config.php` and `www/hp-index.php` branch on `$_SERVER['SERVER_NAME'] == 'localhost'`. URLs are built from `HTTP_HOST` (`www/hp-includes/url_functions.php`). The site must live at the web root.
- **Don't edit vendored code** unless that's the explicit task: WordPress 3.2.1 (`www/wp-*.php`, `www/wp-admin/`, `www/wp-includes/`), Smarty 2.6.26 (`www/smarty/`) and ClickHeat (`www/clickheat/`).
- **The DB is MySQL 5.5-era**: mostly MyISAM, `utf8`, zero dates. It needs a permissive `sql_mode`.
- **Never commit secrets or real data.** `www/secret/` (DB credentials) and `db/dumps/` are gitignored.
- **All infrastructure changes must be infra-as-code (CDK), never by hand.** Any AWS resource or configuration change (CloudFront, WAF, Route 53, EC2, S3, ECR, IAM, Secrets Manager, CloudWatch Logs, Budgets) must be made in `infra/` and deployed via `cdk deploy`—never edited manually in the AWS Console or mutated ad-hoc with AWS CLI commands.

## Running locally

Everything runs in Docker via Colima: PHP 5.6 + Apache, and MariaDB 10.6. See **[docs/local-setup.md](docs/local-setup.md)**. The short version:

```sh
brew bundle && colima start
cp www/secret/db_user.php.sample www/secret/db_user.php   # set DB_HOST=db, DB_PASS=root
docker compose up -d --build
bin/db-import db/dumps/<dump>.sql
open http://localhost:8080
```

`www/` is bind-mounted, so PHP edits show up on reload—except for Smarty-cached pages (`$t->caching = 1`, e.g., `home_summary.php` and `mod_news_expanded.tpl`), which require clearing the local Smarty cache (`rm -f www/cache/* www/templates_c/*`) after editing templates or DB data. When adding or modifying scrapers, `inspect` and `--dry-run` do not write to MariaDB; to verify new sources live at `http://localhost:8080` (and `?cid=14&sid=2`), run `docker compose --profile crawler up -d --build --wait ingest-api`, run the `crawler` container without `--dry-run`, and clear the local Smarty cache. There is no build step and no PHP test suite (Python tests live under `ingest_api/tests/` and `scrapers/tests/`).

## Request flow

1. `www/index.php` loads `www/secret/db_user.php`, then either:
   - hands off to WordPress (the blog: `?cid=16`, `?p=`, `?feed=`),
   - serves RSS (`?cid=50..100` → `pages/rss/`), or
   - loads `wp-config.php` (for the logged-in user) and then `hp-index.php`.
2. `www/hp-index.php` includes `_top.php` (opens the `mysql_connect` link), `functions.php` and `functions_election_stats.php`, renders the header, and then routes on `$_GET['cid']` with a `switch`. For example: `1000` home, `9` person (or `?name=`), `11/12` cdep/senat 2008, `21/22` 2012, `24/25/27` 2016, `23` electoral college, `17` party, `'search'`.
3. Pages mix inline PHP/SQL with Smarty templates (`new Smarty()` → `www/templates/*.tpl`, compiled into `www/templates_c/`).

## Directory map

| Path | What |
|---|---|
| `www/hp-index.php` | Main router (`cid` switch) and page chrome |
| `www/person.php`, `www/party.php` | Person and party pages |
| `www/pages/<section>/` | Section pages (one dir per election/legislature: `cdep_2008`, `senat_2016`, `elections_2016`, `home_page`, `misc`, …) |
| `www/mods/` | Per-person "modules" shown on a person's page, e.g. `cdep_2008_compact.php` / `_expanded.php` |
| `www/hp-includes/` | Core libraries: `person_class.php`, `people_lib.php`, `party_class.php`, `news.php`, `declarations.php`, `user_utils.php`, … |
| `www/templates/` | Smarty 2 templates |
| `www/api/`, `www/hooks/` | AJAX endpoints called from site JS (`hooks/README`: internal, no stability promise) |
| `www/hp-admin/` | Moderation/admin pages |
| `www/hp-scripts/` | One-off data import scripts (BEC results, candidates) and their JSON/CSV inputs |
| `www/wp-content/themes/pistruiatul/` | Custom WordPress theme for the blog |
| `db/` | Mock dump (`hartapoliticii_mock_data.sql`, 2012), electoral college GeoJSON, polling station CSVs |
| `tools/` | Shell wrappers for crawlers and prod sync scripts (these refer to old prod hosts) |
| `java/`, `python/` | Legacy offline crawlers/parsers (2004–2016). Superseded by `ingest_api/` + `scrapers/` |
| `ingest_api/` | Internal Python 3 FastAPI service isolating MariaDB ingestion & person resolution (`/v1/*`) |
| `scrapers/` | Standalone Python 3 news/parliament/cabinet scrapers talking exclusively to `ingest_api/` (zero DB deps) |
| `infra/` | AWS CDK v2 TypeScript stacks (sole source of truth for all AWS infrastructure) |
| `Vagrantfile`, `vagrant-provision.sh` | **Legacy** Ubuntu 10.04 VM setup, superseded by Docker |

## Data

- Use a real production dump when you have one: put it in `db/dumps/` (gitignored) and load it with `bin/db-import`.
- `db/hartapoliticii_mock_data.sql` is from 2012 and lacks ~25 tables that newer pages query (`results_2012`, `results_2016`, `sectii_vot`, `senators`, `votes`, …). Pages for 2012+ elections will error with it.
- People photos (`www/images/people*/`) aren't in the repo. The DB `image` facts point at them, and `Person::getImageUrl()` falls back to a placeholder when the file is missing.
- `bin/db-shell` opens a MariaDB prompt (`-e "..."` and piped stdin like `cat fix.sql | bin/db-shell` both work).
- `people_facts` preserves historical `party` rows from 2008–2016 alongside current `281/legislature = '2024'` rows. When querying a politician's current party, pick the latest `party` fact per person (`ORDER BY time_ms DESC, id DESC`), not an unfiltered `WHERE attribute = 'party'` join.
- In `parties`, `id = 26` (`USR`) is the 2008 ethnic minority *Uniunea Sârbilor din România* (`minoritati = 1`); modern *Uniunea Salvați România* is `id = 57` (`PUSR`, `minoritati = 0`).
- `www/person.php` dynamically `include()`s `www/mods/<what>_compact.php` for every row in `people_history`. Never insert a new `people_history.what` value unless a matching PHP module exists; store new metadata in `people_facts` instead.
- MariaDB tables use legacy 3-byte `utf8` (`utf8mb3`), so 4-byte Unicode characters (emojis from modern headlines/APIs) must be stripped before inserts (`ingest_api/app/text.py:sanitize_utf8mb3`).
- `ingest_api/` and `scrapers/` target **Python 3.12** inside Docker; run their `pytest` suites via Docker (or `uv --python 3.12`) rather than assuming host `python3` has compatible wheels.
- Per-politician news sentiment is classified via TypeSafe AI **JEV** (`POST /v1/systemone`, `jev-latest`) from clean article text stored internally in `news_article_texts` and persisted to `news_people_sentiment` (UI gated at `confidence >= 0.65`). See **[docs/sentiment-analysis.md](docs/sentiment-analysis.md)** for the domain rubric, calibration workflow, and UI/cache gotchas.

## Conventions

- Match the surrounding style: 2-space indent, procedural PHP, `mysql_query` with `mysql_real_escape_string` for escaping.
- Much of the existing code interpolates `$_GET` straight into SQL. Don't copy that pattern into new code. Escape or cast inputs.
- Fixed desktop layout width is **`1160px`** across `www/header.php`, `www/templates/common_top_menu.tpl`, `www/templates/common_footer.tpl`, `www/person.php`, `www/party.php`, and subpage templates (`www/templates/*.tpl`). Shared templates like `news_list_wide.tpl` are reused by both the wide homepage and narrower person/election modules, so keep homepage-specific styling scoped under `.home_news_section`.
- Keep user-facing text in Romanian. Comments and docs are in English.
- Markdown files are not hard-wrapped: each paragraph or list item is a single line, however long. Let the editor soft-wrap. Line breaks only separate blocks (paragraphs, list items, headings, table rows, code).

## More docs

See [docs/](docs/README.md) — in particular [docs/scrapers.md](docs/scrapers.md), [docs/sentiment-analysis.md](docs/sentiment-analysis.md), [docs/votes-and-attendance.md](docs/votes-and-attendance.md), and [docs/aws-deployment.md](docs/aws-deployment.md).
