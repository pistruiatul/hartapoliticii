# Scraper & Ingest API Architecture

This document provides the high-level mental model, security boundaries, data contracts, and operational guidance for maintaining and extending Harta Politicii's automated scrapers. It is written as durable context for both human developers and LLM coding agents, not as a line-by-line code walkthrough.

## Architectural Mental Model

Harta Politicii serves a legacy PHP 5.6 read-only public web application (`www/`) backed by MariaDB 10.6 (see [aws-deployment.md](aws-deployment.md)). To keep the public web surface strictly read-only while allowing scrapers and the database schema to evolve independently, data ingestion is split into **two decoupled Python 3.12 services** separated by a versioned HTTP+JSON contract:

```text
Upstream Sources (RSS / HTML)
       │
       ▼
┌──────────────────────────────────────────────────────────┐
│  scrapers/  (ECR: hartapoliticii-crawler)                │
│  • Networks: edge (internet egress) + app_internal       │
│  • ZERO MariaDB drivers, ZERO SQL, ZERO DB credentials   │
│  • Fetches, caches raw HTML on disk, extracts entities,  │
│    and talks ONLY to INGEST_API_URL via Bearer token     │
└──────────────────────────┬───────────────────────────────┘
                           │ HTTP+JSON (/v1/*) over app_internal
                           ▼
┌──────────────────────────────────────────────────────────┐
│  ingest_api/  (ECR: hartapoliticii-ingest-api)           │
│  • Networks: app_internal ONLY (zero public ports,       │
│    zero internet egress)                                 │
│  • Sole owner of MariaDB schema, SQL, deduplication,     │
│    and in-memory politician name resolution              │
│  • Runs as an on-demand sidecar during daily runs        │
│    (0 MB idle RAM between runs)                          │
└──────────────────────────┬───────────────────────────────┘
                           │ pymysql (hp_crawler RW)
                           ▼
                    MariaDB 10.6 (db)
                           │
         ┌─────────────────┴─────────────────┐
         ▼                                   ▼
   web (PHP 5.6,                       post-crawler.sh
   hp_web SELECT-only,                 (runs only when new rows > 0:
   read_only: true)                     Smarty flush + CloudFront /*)
```

### Why This Split Matters

- **Schema isolation:** All MariaDB table names, column widths, Unix-second timestamp conversions, `utf8mb3` emoji sanitization, and deduplication rules live exclusively inside `ingest_api/app/repository/`. If the database schema is refactored or migrated from MariaDB to PostgreSQL, only `ingest_api/` changes; `scrapers/` does not move a line.
- **Independent scraper development:** `scrapers/` depends only on `requests`, `beautifulsoup4`, `lxml`, `python-dateutil`, and `pillow`. Scrapers can be developed, tested offline with mocked HTTP, moved to another repository, or relocated to AWS Lambda / GitHub Actions later without touching PHP or SQL.
- **Defense in depth:** The public PHP 5.6 `web` container never gets write endpoints or RW credentials (`hp_web` is `SELECT`-only). Even the internet-facing `crawler` container holds zero database credentials — a compromised parser can only call narrow, Pydantic-validated `/v1/*` endpoints.

## Ingest API Contract (`/v1/*`)

`ingest_api/` is a FastAPI service whose live machine-readable schema is always available at `/openapi.json` when running locally (`http://127.0.0.1:8000/openapi.json`). All endpoints except `/v1/health` require `Authorization: Bearer <INGEST_API_TOKEN>` (validated in constant time; fails closed with `503` if unset). Every write endpoint is **idempotent** so retries and overlapping runs never create duplicate rows.

| Endpoint | Responsibility | Legacy DB Tables Owned |
|---|---|---|
| `GET /v1/health` | Liveness check (`SELECT 1`) and count of indexed politicians. | `people` (read-only count) |
| `POST /v1/people/resolve` | Batch-resolves candidate names in a single call using an in-memory index loaded at startup. Returns `{matches, ambiguous, unmatched}`. | `people` (read-only) |
| `POST /v1/news/articles` | Idempotent batch upsert of news articles, clean full article text, politician mentions, and appositive press qualifiers. | `news_articles`, `news_article_texts`, `news_people`, `news_qualifiers` |
| `GET /v1/news/sentiment/pending` | Returns recent articles with stored text and unclassified (or stale-rubric) politician mentions. | `news_articles`, `news_article_texts`, `news_people`, `news_people_sentiment`, `people` |
| `POST /v1/news/sentiment` | Idempotent batch upsert of per-politician favorability labels, confidence scores, and class probabilities. | `news_people_sentiment` |
| `GET /v1/declarations/cursor` | Returns highest already-ingested stenogram session ID for a URL prefix (kept available for any future parliamentary speech source). | `people_declarations` |
| `POST /v1/declarations` | Idempotent batch upsert of parliamentary speeches. | `people_declarations` |
| `POST /v1/parliament/members` | Idempotent upsert of parliamentary rosters & 2024–2028 attendance/vote stats (from `281.ro` open data): matches or creates `people` (updating the live in-memory index immediately), resolves/creates `parties`, upserts `people_facts`, and registers `cdep/2024` / `senat/2024` in `people_history`. | `people`, `parties`, `people_facts`, `people_history` |
| `POST /v1/cabinet/members` | Idempotent upsert of current Romanian Government cabinet members, linking matched politicians and ensuring `gov/ro` history exists. | `govro_people`, `people_history` |

### Critical Domain & Schema Invariants (Do Not Break)

- **Legacy `utf8` (`utf8mb3`) columns:** MariaDB tables use 3-byte `utf8`. `ingest_api/app/text.py` strips 4-byte astral Unicode characters (emojis) before writes so modern news headlines never fail inserts.
- **Romanian diacritics parity:** Both legacy cedilla (`ş`/`ţ`) and modern comma-below (`ș`/`ț`) forms plus Central European characters (`á`, `é`, `ó`, `ő`, `ü`, `ű`) must normalize identically to ASCII.
- **Exact-token person resolution for automated scraping:** Legacy PHP `people_lib.php` allowed fuzzy edit distance `<= 1` because humans manually resolved ambiguities during election imports. Automated news NER must **not** fuzzy-match surnames (e.g., `"Florin Barbu"` would falsely match `"Eugen - Florin Barzu"`). `ingest_api` requires exact canonical match or exact token subset/superset match (`distance == 0`) with at least 2 tokens, and drops ambiguous multi-person matches rather than guessing.
- **Newspaper source codes:** `www/pages/revista_presei/by_source.php` queries fixed `news_articles.source` strings (`mediafax`, `hotnews`, `gandul`, `ziarul financiar`, `adevarul`, `digi24`, `Știrile ProTV`, `libertatea`, `romania libera`, `evz`) and `news.php` excludes `source = 'ugc'`. Keep `db_source` values aligned with those strings so per-newspaper widgets populate automatically (sources without a `www/images/logo_news_*.jpg` asset render their text title cleanly).
- **Cabinet title conventions:** `www/mods/gov_ro_compact.php` and `gov_ro_expanded.php` look up `title = 'Prim-ministru'`, `title LIKE 'viceprim%'`, and strip the case-sensitive prefix `'Ministrul '`. `gov_cabinet` normalizes scraped lowercase titles to match these expectations, and `CabinetRepository` keys updates by `(name, title)` so returning ministers create a new term instead of stretching an old 2009–2012 term.
- **Party alias safety (`USR` vs `PUSR`):** In the legacy 2008 `parties` table, `id = 26` named `USR` is the ethnic minority organization *Uniunea Sârbilor din România* (`minoritati = 1`), whereas modern *Uniunea Salvați România* is `PUSR` (`id = 57`, `minoritati = 0`). `ParliamentRepository` explicitly maps `USR` → `PUSR` and matches `minoritati = 0` for political parties.
- **Never insert unknown `what` keys into `people_history`:** `www/person.php` dynamically `include()`s `www/mods/<what>_compact.php` for every row in `people_history`. Store modern parliament metadata in `people_facts` (`281/*`) unless a corresponding PHP module exists.
- **`people` roster freshness & `281.ro` name normalization:** `parliament_281` runs **first** in every daily `--all` job, syncing 2020 and 2024 Romanian deputies and senators from `281.ro` (CC-BY 4.0) into `people` and updating the live `PeopleIndex` immediately so news scrapers running seconds later match modern MPs. Because `281.ro` mirrors `cdep.ro` (`Surname GivenName(s)`) for `deputies` and `senat.ro` (`GivenName(s) Surname`) for `senators`, `scrapers/scrapers/parliament_281/scraper.py` flips deputy names into `GivenName(s) Surname` order and capitalizes letters after hyphens, and `ParliamentRepository` heals matching reversed/hyphen-lowercase rows in-place. News NER still intentionally never auto-creates `people` rows (recording unmatched press names in `news_qualifiers` instead).

## Active vs. Archived Scrapers

### Active Revived Sources (`scrapers/`)

| CLI Source | Upstream | Strategy | Notes |
|---|---|---|---|
| `parliament_281` | `https://281.ro/api/{deputies,senators}/{2020,2024}.json` | Open-data static JSON (CC-BY 4.0) | Runs first in default daily `--all`; keeps `people`, `parties`, and `people_facts` (`party`, `281/*`) current with 2020–2028 MPs. |
| `hotnews` | `https://hotnews.ro/c/actualitate/politic/feed` | RSS + cached HTML (`div.article-single-content`, `og:image`) | In default daily `--all` run. |
| `mediafax` | `https://www.mediafax.ro/politic/feed` | RSS `content:encoded` + `<enclosure>` (HTML fallback) | Zero extra HTML requests when RSS body/image present. |
| `gandul` | `https://www.gandul.ro/politica/feed` | RSS `content:encoded` + `<enclosure>` (HTML fallback) | Replaces defunct NewsKeeper feed; maps to `gandul`. |
| `zf` | `https://www.zf.ro/rss/politica/` | RSS + cached HTML (`div.text-content`, `og:image`) | Maps to `db_source = "ziarul financiar"`. |
| `adevarul` | `https://adevarul.ro/rss/politica` | RSS + cached HTML (`main`, `og:image`) | Maps to `adevarul`. |
| `digi24` | `https://www.digi24.ro/rss/stiri/actualitate/politica` | RSS + cached HTML (`div.entry`, stripping `div.swiper-widget-article` carousel & editor byline) | Maps to `digi24`; in default scheduled `--all` run. |
| `stirileprotv` | `https://rss.stirileprotv.ro/` | Multi-category RSS filtered to `Știri Politice` / `/stiri/politic/` + JSON-LD `NewsArticle.articleBody` (`div.article-text` fallback) | Maps to `db_source = "Știrile ProTV"`; in default scheduled `--all` run. |
| `libertatea` | `https://www.libertatea.ro/feed` + `/politica` | Hybrid RSS (`Politică`, full `content:encoded`) + HTML listing (`div.RroStoryContent`, `article:published_time`) | Opt-in (`--source libertatea`, `enabled_in_daily=False`); Ringier's Cloudflare edge returns HTTP `429`/CAPTCHA to AWS `eu-central-1` IPs, works reliably from residential IPs. |
| `gov_cabinet` | `https://gov.ro/ro/guvernul/cabinetul-de-ministri` | Static HTML (`div.ministriiDescriere`) | Opt-in (`--source gov_cabinet`); `gov.ro` drops TCP connections from AWS `eu-central-1` IP ranges, works from residential IPs. |
| `thumbs` | Local `/data/images/people/` | Pillow 10+ `ImageOps.fit` (`22x30`, `100x100`) | Run on demand via `python -m scrapers thumbs`. |

### Retired / Abandoned Legacy Scrapers (Do Not Revive Without New Product Scope)

Legacy code in `python/src/` and `java/` is kept untouched for historical reference until explicitly archived, but future agents should understand why these pipelines were intentionally **not** revived:

- **`newskeeper.ro` (`json_parse_newskeeper.py`):** Domain is dead (NXDOMAIN); replaced by direct RSS feeds for Gândul, ZF, and Adevărul.
- **`romanialibera.ro` and `evz.ro`:** Return `403`/`404` on RSS endpoints (WAF/anti-bot protected); skipped rather than introducing headless browsers or anti-bot workarounds.
- **`news_queue` and `community_rescore_links`:** Obsolete because the production site is strictly read-only with no user logins or link submissions.
- **`youtube_crawler` (`gdata`):** YouTube Data API v2 was shut down in 2015.
- **`cdep.ro` direct scraping (`cdep_steno`, `cdep_crawler`, `cdep_comisii`):** Legacy `/pls/steno/` endpoints now return `404` and `cdep.ro` blocks non-EU traffic; replaced by `parliament_281` consuming `281.ro` open data (CC-BY 4.0).
- **`senat_crawler` and Java `VotesImporter` (`java/`):** Hardcoded to the 2008–2012 legislature (`cdep_2008_*`, `senat_2008_*`). The PHP frontend has no vote tables or pages for 2012, 2016, 2020, or 2024 legislatures, so reviving roll-call vote scraping requires new frontend UI + schema work first.
- **2007–2016 one-off election/NGO importers (`bec2012`, `alegeriparlamentare2016`, `romaniacurata`, `alegeri_tv`, Java 2004–2009 classes):** Frozen historical election snapshots already in MariaDB.

## Modular News Pipeline (`scrapers/scrapers/news/`)

News sources are defined declaratively in `scrapers/scrapers/news/sources.py` via `NewsSourceConfig` (`models.py`) and executed by a single shared pipeline (`pipeline.py`):

- **Discovery (`discovery.py`):** Supports dedicated RSS feeds, multi-category RSS feeds filtered by normalized `<category>` or URL prefixes *before* slicing `max_items`, HTML section listings (`listing_url` + CSS selectors + URL regex), and hybrid RSS+HTML merging (RSS metadata & `content:encoded` win on URL overlap).
- **Extraction (`html_extract.py`):** Supports structured JSON-LD `NewsArticle` (`articleBody`, `datePublished`, `image`) as well as CSS `body_selectors` with per-source `exclude_selectors` (for embedded related-article carousels, ads, or AI summary boxes) and `strip_tail_patterns` (for trailing bylines/prompts).
- **Resilience (`pipeline.py` & `http_cache.py`):** Supports per-source `delay_seconds`, `min_rss_body_chars` teaser fallback, a consecutive `403`/`429` circuit breaker per source, and `enabled_in_daily` gating in `NEWS_SOURCES`.
- **Fast local debugging:** Run `python -m scrapers inspect --source <name> --limit 3` (no DB or Ingest API required; pass `--resolve` to also test name resolution against local `ingest-api`) to preview extracted titles, timestamps, body lengths, and NER candidates.

## Guide for LLM Agents: Adding or Fixing a Scraper

1. **Probe the upstream both locally and from EC2 (`eu-central-1`):** Verify HTTP status, encoding, RSS tags (`content:encoded`, `<enclosure>`), and article HTML selectors before editing code. Romanian government domains exhibit asymmetric reachability (`cdep.ro` blocks non-EU traffic, while `gov.ro` works from residential IPs but drops TCP from AWS `eu-central-1`), so always verify reachability from the EC2 host via SSM (`curl -sS -o /dev/null -w '%{http_code}\n' --max-time 10 <url>`) before adding a source to `DEFAULT_DAILY_SOURCES`. Respect anti-bot walls — if a site gates RSS/HTML behind a CAPTCHA or hard `403` challenge, skip it rather than attempting to bypass protections.
2. **Never add SQL or DB drivers to `scrapers/`:** If a new scraper needs a new persistence capability, design and add a clean, idempotent `/v1/*` endpoint in `ingest_api/` first, with its SQL isolated inside `ingest_api/app/repository/`.
3. **Preserve the two-stage cached pipeline:** Always cache raw fetched article HTML under `SCRAPER_CACHE_DIR` (never inside `/workspace`, which is mounted read-only in production) and write parsed JSONL/JSON snapshots before calling the Ingest API. Keep per-host delays and bounded retries (`CachedHttpClient`).
4. **Add offline fixture tests:** Save a minimal anonymized/trimmed HTML or RSS fixture under `scrapers/tests/fixtures/` and test parsing, NER cutoff (`"Citește și"`), caching, and API payload shape with `responses` (zero live network or DB required).
5. **Verify locally before deploying:** Test with `--dry-run`, run twice against local MariaDB to confirm zero duplicate inserts on the second pass, and audit the top matched politicians in `news_people` to verify no false-positive name collisions were introduced.

## Local Development Workflow

Both services are wired into root [docker-compose.yml](../docker-compose.yml) under the `crawler` profile so normal web development (`docker compose up -d`) stays fast and lightweight:

```sh
# 1. Start MariaDB (if not already running) and the local Ingest API on 127.0.0.1:8000
docker compose up -d db web
docker compose --profile crawler up -d --build --wait ingest-api

# 2. Inspect live API health & OpenAPI schema
curl http://127.0.0.1:8000/v1/health

# 3. Run scrapers in dry-run or live mode inside Docker
docker compose --profile crawler run --rm crawler run --all --dry-run --json-summary
docker compose --profile crawler run --rm crawler run --all --json-summary

# 4. Or develop scrapers completely standalone against the local API (no Docker/DB needed for scrapers/)
INGEST_API_URL=http://127.0.0.1:8000 INGEST_API_TOKEN=local-dev-token \
  SCRAPER_CACHE_DIR=.cache/scrapers python -m scrapers run --source hotnews --dry-run

# 5. Clear local Smarty cache before verifying fresh news/mentions at http://localhost:8080
rm -f www/cache/* www/templates_c/*

# 6. Run unit tests (target Python 3.12 for prod parity; host python3 may be newer or lack wheels)
uv run --python 3.12 --project ingest_api --with pytest --with httpx pytest ingest_api/tests
uv run --python 3.12 --project scrapers --with pytest --with responses pytest scrapers/tests
```

## AWS Deployment & Operations

The scraper stack runs on the **existing `eu-central-1` EC2 `t3a.small`** host alongside MariaDB and PHP 5.6, keeping incremental AWS spend to roughly **$0.05/month** (two small private ECR repositories; zero extra EC2, NAT Gateway, RDS, or Secrets Manager fees).

### Build & Deploy Pattern (Matches `hartapoliticii-web`)

1. **Infrastructure (CDK):** `HartaPoliticiiStorageStack` provisions `hartapoliticii-ingest-api` and `hartapoliticii-crawler` ECR repositories (`maxImageCount: 5`), and `HartaPoliticiiEdgeStack` attaches `CrawlerEcrPullPolicy` to the EC2 instance role (avoiding `ComputeStack` EC2 restarts). `run-crawlers.sh` derives both image URIs from `ECR_REPO_URI` in `/etc/hartapoliticii/host.env`.
2. **Build and push immutable `linux/amd64` images** (both Dockerfiles install third-party dependencies in a separate cached layer before copying Python source so iterative cross-arch rebuilds stay fast):
   ```sh
   docker buildx build --platform linux/amd64 -t <ingest-api-ecr-uri>:latest --push ./ingest_api
   docker buildx build --platform linux/amd64 -t <crawler-ecr-uri>:latest --push ./scrapers
   ```
3. **Runtime secrets:** `infra/scripts/fetch-secrets.sh` generates `/data/ingest-api-token.env` (`0600`) once on the encrypted `/data` EBS volume (same zero-cost pattern as `/data/wp-salts.env`), writes `hp_crawler` + `INGEST_API_TOKEN` to `/run/hartapoliticii/ingest-api.env`, and writes `INGEST_API_URL`, `INGEST_API_TOKEN`, plus the optional `TYPESAFE_API_KEY` (fetched from SSM Parameter Store `/hartapoliticii/typesafe-api-key`) to `/run/hartapoliticii/crawler.env`.
4. **12-hour scheduling & locking:** `hartapoliticii-crawler.timer` runs `/opt/hartapoliticii/infra/scripts/run-crawlers.sh` every 12 hours at `05:00` and `17:00 UTC` (+ up to 10m jitter, well clear of the `03:15 UTC` backup timer and `02:17`/`14:17 UTC` cert renewals):
   - Acquires `flock -w 1800 /run/hartapoliticii/db-job.lock` so writes never collide with MyISAM-locking `mysqldump` backups.
   - Pulls the latest `ingest-api` and `crawler` ECR images.
   - Starts `ingest-api` (`mem_limit: 128m`) on `app_internal` only, runs `crawler` (`mem_limit: 256m`) sequentially, and stops/removes `ingest-api` in an `EXIT` trap so steady-state idle RAM overhead is **0 MB**.
   - Prunes `/data/crawler-cache` files older than 14 days.
   - Runs `/opt/hartapoliticii/infra/scripts/post-crawler.sh` (Smarty cache flush + 1 CloudFront `/*` invalidation + S3 photo sync) **only when `total_inserted > 0`**, staying well inside CloudFront's 1,000 free invalidations/month.

### Troubleshooting via SSM

Connect to the EC2 host via SSM Session Manager (`aws ssm start-session --region eu-central-1 --target <InstanceId>`):

- **Check timer & recent run logs:** `systemctl list-timers hartapoliticii-*` and `journalctl -u hartapoliticii-crawler -n 100 --no-pager`.
- **Manual dry-run on prod:** `sudo /opt/hartapoliticii/infra/scripts/run-crawlers.sh run --all --dry-run --json-summary`.
- **Test an individual source on prod:** `sudo /opt/hartapoliticii/infra/scripts/run-crawlers.sh run --source parliament_281 --dry-run --json-summary`.
- **Check `t3a.small` memory/disk headroom:** `free -h && df -h /data /data/crawler-cache`.
